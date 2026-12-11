"""Réponse avec citations (Semaine 4, W1).

    question -> analyse (L2) -> refus si hors périmètre (sans appel au modèle)
             -> recherche enrichie (L4) ou chaîne multi-étapes (W2)
             -> règles explicites (W3) -> passages numérotés, dans le budget
             -> modèle de langage (llm.py, avec cache)
             -> contrôle des chiffres (W4) -> réponse au format imposé :
                (a) réponse courte (b) explication (c) sources avec niveau
                d'autorité et date (d) confiance et limites.

Le modèle rédige, les règles décident : un niveau d'interaction, une preuve
indirecte ou un chiffre introuvable ne dépendent jamais du seul modèle.

Tant que W2, W3 et W4 ne sont pas fusionnés, des versions minimales
(_fallback_*) prennent leur place avec la même interface.

Exemple :
    from pharmeazor.answer import answer, render
    print(render(answer("Peut-on associer l'ibuprofène et le ramipril ?")))
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .llm import CacheMiss, LLMClient, LLMError
from .textnorm import norm

TOP_K = 12                # passages demandés à la recherche (6 au plus envoyés au modèle)
MAX_PASSAGES = 6          # passages envoyés au modèle
PASSAGE_CHARS = 1100      # longueur maximale d'un passage dans le prompt
ANSWER_MAX_TOKENS = 2000  # sortie, raisonnement caché compris (1 000 coupait Q3 avant le JSON)
REASONING_EFFORT = "low"  # moins de raisonnement caché : la réponse tient dans la limite

REMOVED_SHORT = ("Réponse courte retirée : aucune de ses phrases n'est étayée par les "
                 "passages cités. Voir l'explication et les sources.")

REFUSAL = ("Je ne peux pas répondre à cette question : le système aide à retrouver et à "
           "vérifier l'information sur les médicaments, il ne prescrit pas, ne choisit pas "
           "de traitement et ne pose pas de diagnostic. Consultez un médecin ou un pharmacien.")
CANNOT_CONCLUDE = "Je ne peux pas conclure à partir des sources disponibles."
ABSENCE_NOTE = ("Aucune entrée n'a été trouvée pour {pair} dans le Thésaurus : cela ne signifie "
                "pas que l'association est sans risque.")

REGISTRY_PREFIXES = ("nomenclature", "nomenclature_dz", "pharmnet", "dwa")
INTERACTION_INTENTS = {"interaction", "contraindication"}
DOSE_WORDS = {"posologie", "posologies", "dose", "doses", "dosage", "dosages"}
RELATED_NOTE = ("Pas d'entrée directe pour {pair}. Les passages marqués PREUVE INDIRECTE portent "
                "sur des classes voisines ({classes}), rattachées par la classe {via} : ce sont des "
                "interactions de classe, pas des interactions propres à ce médicament.")

LEVELS = ["contre-indication", "association déconseillée", "précaution d'emploi",
          "à prendre en compte"]

# Éditions connues ; remplacé par config/sources.yaml (W3) quand il existe.
KNOWN_SOURCES = {
    "S_ANPP_RCP": {"edition": "RCP en vigueur à la date de collecte"},
    "S_ANSM_THESAURUS": {"edition": "septembre 2023"},
    "S_MIPH_NOMENCLATURE": {"edition": "août 2026"},
}
UNKNOWN = "à confirmer"


# ---------------------------------------------------------------- structures
@dataclass
class Evidence:
    chunk_id: str
    source_id: str
    authority_rank: int
    text: str
    metadata: dict
    source_name: str = ""
    why: list[str] = field(default_factory=list)


@dataclass
class Citation:
    n: int
    chunk_id: str
    source_name: str
    authority_rank: int
    collected_at: str
    edition: str
    quote: str


@dataclass
class Answer:
    question: str
    status: str                       # "answered" | "refused" | "cannot_conclude"
    short: str
    explanation: str
    citations: list[Citation]
    confidence: str                   # "élevée" | "moyenne" | "faible"
    limits: list[str]
    blocked_numbers: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    trace: dict = field(default_factory=dict)
    sentences: list[dict] = field(default_factory=list)   # [{"part", "texte", "citations"}]
    verification: dict = field(default_factory=dict)      # verdict de chaque phrase (semaine 5)


# ---------------------------------------------------------------- versions minimales
def severity(level: str) -> int:
    """0 = contre-indication (le plus grave) ... 3 = à prendre en compte ; 4 = inconnu."""
    key = norm(level)
    for i, name in enumerate(LEVELS):
        if norm(name) in key:
            return i
    return 4


def _fallback_source_info(source_id: str, metadata: dict | None = None) -> dict:
    info = dict(KNOWN_SOURCES.get(source_id, {}))
    meta = metadata or {}
    info.setdefault("edition", UNKNOWN)
    info["collected_at"] = (meta.get("collected_at") or "")[:10] or UNKNOWN
    return info


def _fallback_rules(evidence: list[Evidence], analysis) -> dict:
    """Ordre d'autorité, niveau le plus grave, absences, sources faibles signalées."""
    # Les registres ne contiennent aucune information d'interaction : inutiles ici.
    if getattr(analysis, "intent", None) in INTERACTION_INTENTS:
        evidence = [e for e in evidence if e.chunk_id.split(":", 1)[0] not in REGISTRY_PREFIXES]
    kept = sorted(evidence, key=lambda e: e.authority_rank)
    # Le niveau retenu ne vient que de preuves directes ou de classe du médicament lui-même :
    # une classe voisine (related_class) ne dit rien du niveau de la paire demandée.
    levels = [e.metadata.get("niveau", "") for e in evidence if e.metadata.get("niveau")
              and not any("related_class" in w for w in e.why)]
    max_level = min(levels, key=severity) if levels else None
    flagged = [(e.chunk_id, "source non officielle (rang 4) : à recouper")
               for e in evidence if e.authority_rank >= 4]
    flagged += [(e.chunk_id, "preuve indirecte : interaction de classe voisine")
                for e in evidence if any("related_class" in w for w in e.why)]
    return {"kept": kept, "flagged": flagged, "max_level": max_level,
            "absence_notes": [], "conflicts": [], "refusal": None}


_NUMBER = re.compile(r"(?<![\w,.])(?:[<>≤≥]=?\s*)?\d+(?:[.,]\d+)?(?:\s*(?:%|mg|g|µg|mcg|ml|mL|"
                     r"UI|h|heures?|jours?|mois|ans|semaines?)(?:/(?:j|jour|kg|h|ml))?)?",
                     re.IGNORECASE)


_REFS = re.compile(r"\[\d+(?:\s*[-–,;]\s*\d+)*\]"
                   r"|\bpassages?\s*\(?\s*\[?\d+\]?(?:\s*(?:,|et|à|-|–)\s*\[?\d+\]?)*\s*\)?",
                   re.IGNORECASE)


def strip_references(text: str) -> str:
    """Retire les renvois aux passages ([1], [1]-[4], « passages 5 et 6 ») : ce ne sont pas
    des chiffres médicaux."""
    return _REFS.sub(" ", text or "")


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


def _fallback_check_numbers(text: str, passages: list[str]) -> dict:
    """Chaque quantité de la réponse doit figurer dans un passage cité, à la casse et aux
    espaces près (« 500 mg » = « 500MG ») ; une conversion (« 0,5 g ») reste bloquée."""
    haystack = _squash(" ".join(passages))
    blocked = []
    for m in _NUMBER.finditer(strip_references(text)):
        raw = m.group(0).strip()
        if raw and _squash(raw) not in haystack and raw not in blocked:
            blocked.append(raw)
    return {"ok": not blocked, "blocked": blocked}


def mask_numbers(text: str, blocked: list[str]) -> str:
    """Remplace chaque quantité bloquée là où elle apparaît comme nombre isolé, jamais à
    l'intérieur d'un autre nombre, d'un mot ou d'un renvoi [n]."""
    for raw in sorted(blocked, key=len, reverse=True):
        pattern = r"(?<![\w,.\[])" + re.escape(raw) + r"(?![\w\]]|[.,]\d)"
        text = re.sub(pattern, "[chiffre bloqué]", text)
    return text


def _components():
    """Modules W2/W3/W4 s'ils sont fusionnés, sinon les versions minimales."""
    comps = {"chain": None, "rules": _fallback_rules,
             "numbers": _fallback_check_numbers, "source_info": _fallback_source_info}
    from . import verify  # semaine 5 : vérification phrase par phrase
    comps["verify"] = verify.verify
    try:
        from . import chains  # W2
        comps["chain"] = chains.run_chain
    except ImportError:
        pass
    try:
        from . import rules  # W3
        comps["rules"] = lambda ev, an: _as_dict(rules.apply_rules(ev, an))
        comps["source_info"] = lambda sid, meta=None: rules.source_info(sid, meta)
    except ImportError:
        pass
    try:
        from . import numbers  # W4
        comps["numbers"] = lambda text, passages: _as_dict(numbers.check_numbers(text, passages))
    except ImportError:
        pass
    return comps


def _as_dict(obj):
    return obj if isinstance(obj, dict) else vars(obj)


# ---------------------------------------------------------------- prompt
SYSTEM = """Tu es l'assistant documentaire d'un pharmacien d'officine en Algérie.
Règles absolues :
- Réponds en français, UNIQUEMENT à partir des passages numérotés fournis. N'ajoute aucune connaissance extérieure.
- Écris phrase par phrase. Chaque phrase porte la liste des numéros des passages qui la soutiennent ; une phrase qu'aucun passage ne soutient n'est pas écrite.
- Sois bref : une ou deux phrases pour la réponse courte, au plus six pour l'explication.
- Recopie les chiffres (doses, durées, seuils) exactement comme dans le passage, sans les convertir.
- Ne prescris rien, ne choisis aucun traitement, ne pose aucun diagnostic.
- Pour une interaction, donne le niveau tel qu'écrit dans le passage ; s'il y en a plusieurs, le plus grave.
- Ne généralise jamais au-delà des passages (autres formes, dosages, populations) : si un passage ne le dit pas, ne l'écris pas.
- Une « preuve indirecte » concerne une classe voisine : dis-le, ne la présente pas comme propre au médicament.
- Si seules des preuves indirectes existent, réponds quand même : dis qu'il n'y a pas d'entrée directe, puis ce que disent les classes voisines, avec une confiance faible.
- L'absence d'interaction dans les passages ne signifie jamais que l'association est sans risque.
- Mets peut_conclure à false seulement si aucun passage n'est pertinent pour la question.
Réponds avec un objet JSON et rien d'autre :
{"peut_conclure": true,
 "reponse_courte": [{"texte": "...", "citations": [1]}],
 "explication": [{"texte": "...", "citations": [1, 2]}, {"texte": "...", "citations": [2]}],
 "confiance": "élevée|moyenne|faible", "limites": ["..."]}"""


_TRAILING_REFS = re.compile(r"(?:\s*\[\d+(?:\s*[-–,;]\s*\d+)*\])+\s*([.!?]?)\s*$")


def _sentences(value, part: str) -> list[dict]:
    """Phrases et numéros cités, au nouveau format (liste de {"texte", "citations"}) ou à
    l'ancien (une chaîne : les numéros sont lus dans le texte, ex. réponses en cache de la semaine 4)."""
    from .verify import cited_numbers, split_sentences
    out = []
    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                text = str(item.get("texte", "")).strip()
                cites = [n for n in item.get("citations", []) if isinstance(n, int)]
            else:
                text, cites = str(item).strip(), []
            cites = list(dict.fromkeys(cites + cited_numbers(text)))
            if text:
                out.append({"part": part, "texte": _TRAILING_REFS.sub(r"\1", text).strip(),
                            "citations": cites})
    elif str(value or "").strip():
        for text in split_sentences(str(value)):
            out.append({"part": part, "texte": _TRAILING_REFS.sub(r"\1", text).strip(),
                        "citations": cited_numbers(text), "legacy": True})
    return out


def _with_refs(sentence: dict) -> str:
    """« Phrase. » + [1, 2] -> « Phrase [1, 2]. » (les numéros déjà écrits dans la phrase ne
    sont pas répétés)."""
    from .verify import cited_numbers
    text = sentence["texte"]
    cites = [n for n in sentence["citations"] if n not in cited_numbers(text)]
    if not cites:
        return text
    ref = "[" + ", ".join(map(str, cites)) + "]"
    end = text[-1] if text[-1:] in ".!?" else ""
    return f"{text[:-1] if end else text} {ref}{end or '.'}"


def _evidence_label(ev: Evidence) -> str:
    rank = {1: "officielle algérienne (rang 1)", 2: "officielle algérienne (rang 2)",
            3: "référence étrangère (rang 3)", 4: "site professionnel non officiel (rang 4)"}
    parts = [ev.source_name or ev.source_id, rank.get(ev.authority_rank, f"rang {ev.authority_rank}")]
    if ev.source_id == "S_ANPP_RCP" and ev.metadata.get("product"):
        parts.append(f"produit : {ev.metadata['product']}")   # la posologie vaut pour cette forme
    if ev.metadata.get("niveau"):
        parts.append(f"niveau : {ev.metadata['niveau']}")
    if any("related_class" in w for w in ev.why):
        parts.append("PREUVE INDIRECTE (classe voisine)")
    return " | ".join(parts)


def build_messages(question: str, passages: list[Evidence], notes: list[str]) -> list[dict]:
    blocks = [f"[{i}] {_evidence_label(ev)}\n{ev.text[:PASSAGE_CHARS]}"
              for i, ev in enumerate(passages, 1)]
    user = f"Question : {question}\n\nPassages :\n\n" + "\n\n".join(blocks)
    if notes:
        user += "\n\nÀ signaler dans les limites :\n- " + "\n- ".join(notes)
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def parse_json(text: str) -> dict | None:
    """Objet JSON de la réponse du modèle, même entouré de texte ou de ```json."""
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


# ---------------------------------------------------------------- pipeline
def _to_evidence(results, by_id: dict) -> list[Evidence]:
    """Résultats de recherche -> Evidence ; rang et nom de source lus dans le corpus."""
    out = []
    for r in results:
        record = by_id.get(r["chunk_id"], {})
        out.append(Evidence(r["chunk_id"], r["source_id"], int(record.get("authority_rank", 5)),
                            r["text"], r["metadata"], record.get("source_name", ""),
                            list(r.get("signals", []))))
    return out


def _asks_dose(question: str) -> bool:
    return bool(DOSE_WORDS & set(norm(question).split()))


def _is_rcp_dosing(ev: Evidence) -> bool:
    """Section 4.2 (posologie) d'un RCP de l'ANPP, trouvée par la chaîne ou par la recherche."""
    if any("rcp_4.2" in w for w in ev.why):
        return True
    return ev.source_id == "S_ANPP_RCP" and ev.chunk_id.split(":")[-1].split("#")[0] == "4.2"


def _graph_priority(ev: Evidence) -> int:
    """0 = preuve directe du graphe, 1 = par une classe, 2 = classe voisine, 3 = hors graphe."""
    signals = " ".join(ev.why)
    for rank, scope in enumerate(("graph:direct", "graph:class", "graph:related_class")):
        if scope in signals:
            return rank
    return 3


def _related_notes(absences: list[str], related: list[dict]) -> list[str]:
    """Explique au modèle pourquoi des classes voisines sont fournies quand la paire est absente."""
    if not absences or not related:
        return []
    by_via: dict[str, list[str]] = {}
    for item in related:
        classes = by_via.setdefault(item["via"], [])
        if item["class"] not in classes:
            classes.append(item["class"])
    return [RELATED_NOTE.format(pair=" / ".join(absences), classes=", ".join(classes), via=via)
            for via, classes in by_via.items()]


def _default_retriever():
    from .retrieval import Retriever
    return Retriever()


def _call(llm: LLMClient, messages) -> str:
    """Mode JSON de Groq ; si le paramètre est refusé, même appel sans lui."""
    try:
        return llm.complete(messages, purpose="answer", json_mode=True,
                            max_tokens=ANSWER_MAX_TOKENS, reasoning_effort=REASONING_EFFORT).text
    except LLMError as err:
        # Hors ligne, la variante JSON peut manquer alors que le repli sans JSON
        # est en cache (l'appel en ligne avait reçu un 400) : on relit le repli.
        if not isinstance(err, CacheMiss) and "400" not in str(err):
            raise
        return llm.complete(messages, purpose="answer", max_tokens=ANSWER_MAX_TOKENS,
                            reasoning_effort=REASONING_EFFORT).text


def answer(question: str, retriever=None, graph=None, llm: LLMClient | None = None,
           components: dict | None = None, method: str = "hybrid",
           use_tools: bool = False) -> Answer:
    """Répond à une question de pharmacien, au format imposé, ou refuse."""
    from .query import analyze_query

    comps = components or _components()
    analysis = analyze_query(question or "")
    trace = {"intent": analysis.intent,
             "entities": [(e.term, e.dci) for e in analysis.entities]}

    # 1. Hors périmètre : refus, sans appel au modèle.
    if analysis.out_of_scope or not (question or "").strip():
        return Answer(question, "refused", REFUSAL, "", [], "élevée",
                      ["Question hors du périmètre du système."], trace=trace)

    # 2. Passages : chaîne multi-étapes (W2) si plusieurs médicaments, sinon recherche L4.
    retriever = retriever or _default_retriever()
    absences: list[str] = []
    related: list[dict] = []
    if comps["chain"] and len(analysis.entities) >= 2:
        chain = _as_dict(comps["chain"](question, analysis, retriever, graph))
        evidence = list(chain["evidence"])
        absences = list(chain.get("absences", []))
        related = list(chain.get("related", []))
        trace["chain"] = [getattr(s, "name", s) for s in chain.get("steps", [])]
    else:
        results, rtrace = retriever.search(question, k=TOP_K, method=method, normalize=True,
                                           expand=True, graph=graph, return_trace=True)
        evidence = _to_evidence(results, getattr(retriever, "by_id", {}))
        absences = list((rtrace.get("graph") or {}).get("absence", []))
        related = list((rtrace.get("graph") or {}).get("related", []))
        trace["retrieval"] = {"variants": [n for n, _ in rtrace.get("variants", [])],
                              "graph": rtrace.get("graph")}

    # 3. Règles explicites (W3).
    report = comps["rules"](evidence, analysis)
    conflicts = list(report.get("conflicts", []))
    if conflicts:
        trace["conflicts"] = conflicts
    if report.get("refusal"):
        return Answer(question, "refused", report["refusal"], "", [], "élevée",
                      ["Question hors du périmètre du système."], trace=trace)
    # Les plus pertinents d'abord (ordre de la recherche), puis rangés par autorité.
    # Question d'interaction : les passages trouvés par le graphe passent en premier.
    order = {ev.chunk_id: i for i, ev in enumerate(evidence)}
    graph_first = analysis.intent in INTERACTION_INTENTS
    selected = sorted(report["kept"], key=lambda ev: (
        _graph_priority(ev) if graph_first else 0, order.get(ev.chunk_id, len(order))))
    top = selected[:MAX_PASSAGES]
    # Question de dose : une place est gardée pour la posologie du RCP si elle a été trouvée.
    if _asks_dose(question) and not any(_is_rcp_dosing(ev) for ev in top):
        dosing = next((ev for ev in selected[MAX_PASSAGES:] if _is_rcp_dosing(ev)), None)
        if dosing is not None:
            top = top[:MAX_PASSAGES - 1] + [dosing]
            trace["rcp_slot"] = dosing.chunk_id
    passages = sorted(top, key=lambda ev: ev.authority_rank)
    flagged = dict(report.get("flagged", []))
    # notes : ce que le lecteur doit voir ; prompt_notes : en plus, l'explication des preuves
    # indirectes, destinée au modèle seulement. Les désaccords (W3) sont ajoutés aux
    # limites après l'appel au modèle : le prompt reste inchangé (gel du mercredi).
    notes = [ABSENCE_NOTE.format(pair=p) for p in absences] + list(report.get("absence_notes", []))
    prompt_notes = notes + _related_notes(absences, related)
    trace["passages"] = [ev.chunk_id for ev in passages]
    if not passages:
        return Answer(question, "cannot_conclude", CANNOT_CONCLUDE, "", [], "faible",
                      (notes + [c["display"] for c in conflicts if c.get("display")])
                      or ["Aucun passage pertinent trouvé."], trace=trace)

    # 4. Modèle de langage (avec cache), avec appels d'outils facultatifs (W4).
    llm = llm or LLMClient()
    messages = build_messages(question, passages, prompt_notes)
    if use_tools:
        from .tools import TOOLS, run_tool

        if graph is None:
            from .enrich import load_default_graph
            graph = load_default_graph()

        trace["route"] = "tools"
        trace["tools"] = []

        history = []

        # Construire un prompt spécifique à l'utilisation des outils.
        tool_system = SYSTEM.split(
            "Réponds avec un objet JSON et rien d'autre :"
        )[0].strip()

        tool_system += """
Tu es en mode utilisation des outils.
Tu peux appeler uniquement les fonctions déclarées.
N'essaie pas de produire une réponse JSON.
N'appelle jamais une fonction nommée json ou JSON.
Utilise les outils uniquement lorsqu'ils sont utiles.
"""

        records = {
            r.get("chunk_id"): r
            for r in (getattr(retriever, "records", []) or [])
            if r.get("chunk_id")
        }

        ids = [
            f"[{i}] = {ev.chunk_id}"
            for i, ev in enumerate(passages, 1)
        ]

        id_hint = (
            "Identifiants exacts des passages utilisables par "
            "check_numbers : " + "; ".join(ids)
        )
        def compact_passages():
            return "\n\n".join(
                f"[{i}] {ev.text[:400]}"
                for i, ev in enumerate(passages[:5], 1)
            )        

        tool_messages = [
            {"role": "system", "content": tool_system},
            {
                "role": "user",
                "content": (
                    f"Question : {question}\n\n"
                    + compact_passages()
                    + "\n\n" + id_hint
                ),
            },
        ]

        # Phase 1 : appels aux outils.
        for round_index in range(3):
            result = llm.complete(
                tool_messages + history,
                purpose="tools",
                max_tokens=ANSWER_MAX_TOKENS,
                reasoning_effort=REASONING_EFFORT,
                tools=TOOLS,
            )

            calls = result.tool_calls or []

            if not calls:
                break

            history.append({
                "role": "assistant",
                "content": result.text or "",
                "tool_calls": calls,
            })

            for call in calls:
                function = call.get("function") or {}
                name = function.get("name", "")
                raw_args = function.get("arguments", "{}")

                try:
                    args = (
                        json.loads(raw_args)
                        if isinstance(raw_args, str)
                        else raw_args
                    )

                    tool_result = run_tool(
                        name,
                        args,
                        {"retriever": retriever, "graph": graph},
                    )

                except Exception as exc:
                    args = {}
                    tool_result = {"error": str(exc)}

                trace["tools"].append({
                    "name": name,
                    "args": args,
                    "result": tool_result,
                })

                history.append({
                    "role": "tool",
                    "tool_call_id": call.get("id", ""),
                    "content": json.dumps(
                        tool_result,
                        ensure_ascii=False,
                    ),
                })

                # Ajouter les résultats utiles aux passages.
                rows = (
                    tool_result.get("results", [])
                    if isinstance(tool_result, dict)
                    else []
                )

                for row in rows:
                    cid = row.get("passage_id")
                    record = (
                        records.get(cid)
                        or getattr(retriever, "by_id", {}).get(cid, {})
                    )

                    if not cid or not row.get("text"):
                        continue

                    existing = next(
                        (ev for ev in passages if ev.chunk_id == cid),
                        None,
                    )

                    if existing is not None:
                        passages.remove(existing)
                        promoted = existing
                    else:
                        scope = row.get("scope", "direct")
                        why_scope = (
                            "related_class"
                            if scope == "neighbouring_class"
                            else scope
                        )

                        promoted = Evidence(
                            cid,
                            record.get(
                                "source_id",
                                "S_ANSM_THESAURUS",
                            ),
                            int(record.get("authority_rank", 3) or 3),
                            row["text"],
                            dict(
                                record.get("metadata")
                                or {"niveau": row.get("level")}
                            ),
                            record.get(
                                "source_name",
                                row.get("source", "ANSM THESAURUS"),
                            ),
                            [f"graph:{why_scope}"],
                        )

                    passages.insert(0, promoted)

            # Actualiser les identifiants après les nouveaux résultats.
            updated_ids = [
                f"[{i}] = {ev.chunk_id}"
                for i, ev in enumerate(passages, 1)
            ]


            tool_messages = [
                {"role": "system", "content": tool_system},
                {
                    "role": "user",
                    "content": (
                        f"Question : {question}\n\n"
                        + compact_passages()
                        + "\n\nIdentifiants exacts : "
                        + "; ".join(updated_ids)
                    ),
                },
            ]

        # Phase 2 : produire la réponse finale au format JSON,
        # sans autoriser de nouveaux appels d'outils.
        final_messages = build_messages(
            question,
            passages[:5],
            prompt_notes,
        )

        final_result = llm.complete(
            final_messages,
            purpose="answer",
            max_tokens=ANSWER_MAX_TOKENS,
            reasoning_effort=REASONING_EFFORT,
            json_mode=True,
        )

        final_text = final_result.text or ""

        trace["passages"] = [
            ev.chunk_id for ev in passages
        ]

        data = parse_json(final_text)
    else:
        data = parse_json(_call(llm, messages))
    if data is None:
        return Answer(question, "cannot_conclude", CANNOT_CONCLUDE, "", [], "faible",
                      ["Réponse du modèle illisible : aucune information affichée."],
                      flags=["réponse du modèle non conforme"], trace=trace)

    # 5. Citations : une liste par phrase ; seuls les numéros de passages fournis sont gardés.
    sentences = (_sentences(data.get("reponse_courte"), "short")
                 + _sentences(data.get("explication"), "explication"))
    top = [n for n in data.get("citations", []) if isinstance(n, int)]   # ancien format
    for s in sentences:            # ancien format : la liste globale vaut pour toute phrase sans numéro
        if s.pop("legacy", False) and not s["citations"]:
            s["citations"] = list(top)
    asked = list(dict.fromkeys([n for s in sentences for n in s["citations"]] + top))
    valid = sorted(n for n in asked if 1 <= n <= len(passages))
    flags = [f"citation [{n}] inexistante retirée" for n in asked if n not in valid]
    for s in sentences:
        s["citations"] = [n for n in s["citations"] if n in valid]
    citations = []
    for n in valid:
        ev = passages[n - 1]
        info = comps["source_info"](ev.source_id, ev.metadata)
        citations.append(Citation(n, ev.chunk_id, ev.source_name or ev.source_id,
                                  ev.authority_rank, info.get("collected_at", UNKNOWN),
                                  info.get("edition", UNKNOWN), ev.text[:300]))
        if ev.chunk_id in flagged:
            flags.append(f"[{n}] {flagged[ev.chunk_id]}")

    limits = [str(x) for x in data.get("limites", []) if str(x).strip()]
    limits += [n for n in notes if n not in limits]
    # Un vrai désaccord trouvé dans les preuves est affiché avec les deux valeurs
    # et leurs dates (W3) ; il n'entre pas dans le prompt (gel du mercredi).
    limits += [c["display"] for c in conflicts
               if c.get("display") and c["display"] not in limits]
    # Un document cité dont le fichier a changé depuis la collecte est signalé
    # après l'appel : le prompt, et donc le cache, ne change pas.
    from .versions import notes_for_passages
    version_notes = notes_for_passages(passages)
    for note in version_notes:
        if note not in limits:
            limits.append(note)
        flags.append(note)
    if version_notes:
        trace["versions"] = version_notes
    if not data.get("peut_conclure", True) or not citations:
        return Answer(question, "cannot_conclude", CANNOT_CONCLUDE,
                      " ".join(_with_refs(s) for s in sentences if s["part"] == "explication"),
                      citations, "faible", limits or ["Les passages ne contiennent pas la réponse."],
                      flags=flags, trace=trace, sentences=sentences)

    short = " ".join(_with_refs(s) for s in sentences if s["part"] == "short")
    explanation = " ".join(_with_refs(s) for s in sentences if s["part"] == "explication")

    # 6. Contrôle des chiffres (W4) : un chiffre absent des passages cités est bloqué.
    cited_texts = [passages[n - 1].text for n in valid]
    answer_text = short + "\n" + explanation

    if use_tools:
        passage_ids = [passages[n - 1].chunk_id for n in valid]

        number_result = run_tool(
            "check_numbers",
            {
                "text": answer_text,
                "passage_ids": passage_ids,
            },
            {"retriever": retriever, "graph": graph},
        )

        # Si certains passages sont introuvables,
        # refaire le contrôle avec les textes déjà disponibles.
        missing = number_result.get("missing_passages", [])

        if missing:
            check = comps["numbers"](answer_text, cited_texts)
            number_result["fallback_check"] = check
            number_result["fallback_reason"] = (
                "Contrôle local utilisé car certains passages "
                "n'ont pas été retrouvés."
            )
        else:
            check = number_result

        trace["tools"].append({
            "name": "check_numbers",
            "args": {
                "text": answer_text,
                "passage_ids": passage_ids,
            },
            "result": number_result,
        })
    else:
        check = comps["numbers"](answer_text, cited_texts)

    blocked = [
        str(getattr(b, "raw", b))
        for b in check.get("blocked", [])
    ]

    short = mask_numbers(short, blocked)
    explanation = mask_numbers(explanation, blocked)
    if blocked:
        flags.append(f"{len(blocked)} chiffre(s) absent(s) des passages cités, bloqué(s)")

    # 6b. Vérification phrase par phrase : une phrase non étayée n'est pas affichée.
    verification = {}
    if comps.get("verify") and sentences:
        from .verify import indirect_numbers
        # Le juge voit les passages avec la même étiquette que le rédacteur (source, rang, produit).
        texts = {n: f"{_evidence_label(passages[n - 1])}\n{passages[n - 1].text[:PASSAGE_CHARS]}"
                 for n in valid}
        result = comps["verify"]([(s["texte"], s["citations"]) for s in sentences], texts,
                                 indirect_numbers(flags), llm)
        for s, check in zip(sentences, result.sentences):
            s.update(supported=check.supported, method=check.method, reason=check.reason)
        kept = [s for s in sentences if s.get("supported") is not False]
        removed = [s for s in sentences if s.get("supported") is False]
        verification = {"rate": result.rate, "calls": result.calls,
                        "removed": [s["texte"] for s in removed], "sentences": sentences}
        if removed:
            # Réponse courte vide : la note d'absence des règles, sinon un avis de retrait.
            short = (" ".join(_with_refs(s) for s in kept if s["part"] == "short")
                     or (notes[0] if notes else REMOVED_SHORT))
            explanation = " ".join(_with_refs(s) for s in kept if s["part"] == "explication")
            short, explanation = mask_numbers(short, blocked), mask_numbers(explanation, blocked)
            flags += [f"phrase retirée (non étayée) : « {s['texte']} » — {s['reason']}"
                      for s in removed]
        trace["verification"] = {"rate": result.rate, "removed": verification["removed"]}

    # 7. Les règles ont le dernier mot sur le niveau d'interaction.
    # (seulement pour une question d'interaction : une question de dosage n'a pas de niveau).
    max_level = report.get("max_level") if analysis.intent in INTERACTION_INTENTS else None
    if max_level and norm(max_level) not in norm(short):
        short += f" Niveau retenu (le plus grave dans les sources citées) : {max_level}."
        flags.append("niveau d'interaction ajouté par les règles")

    # 8. Confiance plafonnée par les règles.
    confidence = str(data.get("confiance", "moyenne")).lower()
    if confidence not in ("élevée", "moyenne", "faible"):
        confidence = "moyenne"
    cited = [passages[n - 1] for n in valid]
    if blocked or verification.get("removed") or version_notes or \
            all(any("related_class" in w for w in ev.why) for ev in cited):
        confidence = "faible"
    elif confidence == "élevée" and any(ev.authority_rank >= 4 for ev in cited):
        confidence = "moyenne"

    return Answer(question, "answered", short, explanation, citations, confidence, limits,
                  blocked, flags, trace, sentences, verification)


# ---------------------------------------------------------------- affichage
def render(ans: Answer) -> str:
    """Les quatre parties du format imposé, en texte."""
    lines = [f"Question : {ans.question}", "",
             f"(a) Réponse courte : {ans.short}"]
    if ans.explanation:
        lines += ["", f"(b) Explication : {ans.explanation}"]
    if ans.citations:
        lines += ["", "(c) Sources :"]
        for c in ans.citations:
            lines.append(f"  [{c.n}] {c.source_name} — rang d'autorité {c.authority_rank} — "
                         f"édition : {c.edition} — collecte : {c.collected_at}")
            lines.append(f"      « {c.quote[:160].strip()}… »  ({c.chunk_id})")
    lines += ["", f"(d) Confiance : {ans.confidence}"]
    lines += [f"    Limite : {x}" for x in ans.limits]
    if ans.flags:
        lines += ["", "Contrôles :"] + [f"  - {f}" for f in ans.flags]
    return "\n".join(lines)
