"""W2 : contrat unifié de trace pour l'interface web et l'audit.

Transforme ``Answer`` (et son ``Answer.trace``) en un dictionnaire normalisé
contenant la route empruntée, les passages sélectionnés, les relations du
graphe, les étapes de chaîne, les règles/drapeaux, les conflits, les chiffres
bloqués, la vérification phrase par phrase, les appels d'outils et les stats LLM.

Le module contient aussi les petits utilitaires d'affichage purs (liens de
citation, dédoublonnage des limites, groupes de drapeaux) utilisés par
``app/streamlit_app.py`` et testés sans Streamlit.

Exemple :
    from pharmeazor.answer import answer
    from pharmeazor.trace import build_trace

    ans = answer("Peut-on associer l'ibuprofène et le ramipril ?", ...)
    trace = build_trace(ans, llm=llm, retriever=retriever)
"""
from __future__ import annotations

import html
import re
import unicodedata
from typing import Any

# Groupe de citations : [4], [1, 5], [1; 5], [1-3], [1–3].
# « [chiffre bloqué] » ne contient pas de chiffre : il n'est jamais lié.
_CITATION_RE = re.compile(r"\[(\d+(?:\s*[,;]\s*\d+)*(?:\s*[-–]\s*\d+)?)\]")
_CITATION_TOKEN_RE = re.compile(r"\d+\s*[-–]\s*\d+|\d+")
_CITATION_RANGE_RE = re.compile(r"^(\d+)\s*[-–]\s*(\d+)$")
_BLOCKED_RE = "[chiffre bloqué]"

FLAG_GROUPS = (
    "Preuves indirectes",
    "Sources faibles ou forme topique",
    "Phrases retirées",
    "Chiffres bloqués",
    "Autres contrôles",
)


def _as_dict(obj: Any) -> dict:
    if isinstance(obj, dict):
        return obj
    return {k: getattr(obj, k) for k in dir(obj)
            if not k.startswith("_") and not callable(getattr(obj, k))}


# ------------------------------------------------------------------ citations
def citation_numbers(text: str) -> list[int]:
    """Renvoie tous les numéros cités dans ``text``, bornes de plage comprises."""
    numbers: list[int] = []
    for match in _CITATION_RE.finditer(text or ""):
        for token in _CITATION_TOKEN_RE.finditer(match.group(1)):
            raw = token.group(0)
            span = _CITATION_RANGE_RE.match(raw)
            if span:
                start, end = sorted((int(span.group(1)), int(span.group(2))))
                numbers.extend(range(start, end + 1))
            else:
                numbers.append(int(raw))
    return sorted(set(numbers))


def _citation_link(num: int, valid_nums: set[int]) -> str:
    if num not in valid_nums:
        return str(num)
    return (
        f'<a href="#source-{num}" style="text-decoration:none;font-weight:600;">'
        f"{num}</a>"
    )


def linkify_citations(text: str, valid_nums: set[int]) -> str:
    """Échappe ``text`` et transforme chaque numéro cité en lien ``#source-n``.

    Les groupes ``[1, 5]`` et ``[1-3]`` gardent leur ponctuation ; chaque
    numéro valide devient un lien. ``[chiffre bloqué]`` reste visible est mis
    en évidence. Les numéros absents de ``citations`` restent en texte brut.
    """
    escaped = html.escape(text or "")

    def _repl(match: re.Match[str]) -> str:
        rendered: list[str] = []
        for token in _CITATION_TOKEN_RE.finditer(match.group(1)):
            raw = token.group(0)
            span = _CITATION_RANGE_RE.match(raw)
            if span:
                start, end = sorted((int(span.group(1)), int(span.group(2))))
                numbers = range(start, end + 1)
            else:
                numbers = (int(raw),)
            rendered.extend(_citation_link(num, valid_nums) for num in numbers)
        return f"[{', '.join(rendered)}]"

    rendered = _CITATION_RE.sub(_repl, escaped)
    rendered = rendered.replace(
        html.escape(_BLOCKED_RE),
        f'<strong style="color:#b00020;">{html.escape(_BLOCKED_RE)}</strong>',
    )
    return rendered.replace("\n", "<br>")


# ------------------------------------------------------------------ passages
def _normalize_passages(ans: Any, raw_trace: dict, by_id: dict,
                        why_map: dict[str, list[str | None]] | None = None) -> list[dict]:
    why_map = why_map or {}
    cit_by_id = {c.chunk_id: c for c in getattr(ans, "citations", [])}
    cit_num = {c.chunk_id: c.n for c in getattr(ans, "citations", [])}
    passages: list[dict] = []
    for idx, item in enumerate(raw_trace.get("passages", []), start=1):
        if isinstance(item, dict):
            cid = item.get("chunk_id", "")
            rec = by_id.get(cid, {})
            cit = cit_by_id.get(cid)
            why = list(item.get("why", [])) or list(why_map.get(cid, []))
            passages.append({
                "n": item.get("n") or cit_num.get(cid, idx),
                "chunk_id": cid,
                "source_id": item.get("source_id") or rec.get("source_id", ""),
                "rank": item.get("rank") or rec.get("authority_rank") or getattr(cit, "authority_rank", None),
                "why": why,
            })
        else:
            cid = str(item)
            rec = by_id.get(cid, {})
            cit = cit_by_id.get(cid)
            passages.append({
                "n": cit_num.get(cid, idx),
                "chunk_id": cid,
                "source_id": rec.get("source_id", getattr(cit, "source_name", "")),
                "rank": rec.get("authority_rank") or getattr(cit, "authority_rank", None),
                "why": list(why_map.get(cid, [])),
            })
    if not passages and getattr(ans, "citations", None):
        for cit in ans.citations:
            rec = by_id.get(cit.chunk_id, {})
            passages.append({
                "n": cit.n,
                "chunk_id": cit.chunk_id,
                "source_id": rec.get("source_id", cit.source_name),
                "rank": cit.authority_rank,
                "why": list(why_map.get(cit.chunk_id, [])),
            })
    return passages


# ------------------------------------------------------------------ chaîne
def _normalize_chain(raw_trace: dict, chain_steps: list | None = None) -> list[dict]:
    steps = chain_steps if chain_steps is not None else raw_trace.get("chain") or []
    out: list[dict] = []
    for step in steps:
        if isinstance(step, str):
            out.append({"name": step, "inputs": {}, "outputs": {}, "evidence_ids": []})
        elif isinstance(step, dict):
            out.append({
                "name": step.get("name", ""),
                "inputs": dict(step.get("inputs", {})),
                "outputs": dict(step.get("outputs", {})),
                "evidence_ids": list(step.get("evidence_ids", [])),
            })
        else:
            d = _as_dict(step)
            out.append({
                "name": d.get("name", ""),
                "inputs": dict(d.get("inputs", {})),
                "outputs": dict(d.get("outputs", {})),
                "evidence_ids": list(d.get("evidence_ids", [])),
            })
    return out


def _step_outputs(steps: list[dict], name: str) -> dict:
    for step in steps:
        if step.get("name") == name:
            return step.get("outputs") or {}
    return {}


def _has_chain_details(steps: list[dict]) -> bool:
    return any(step.get("outputs") or step.get("evidence_ids") for step in steps)


def _recompute_chain(ans: Any, retriever: Any) -> list[dict]:
    """Rejoue la chaîne déterministe quand la trace ne contient que les noms."""
    question = getattr(ans, "question", "") or ""
    if not question or retriever is None:
        return []
    try:
        from .chains import run_chain
        from .query import analyze_query

        analysis = analyze_query(question)
        if getattr(analysis, "out_of_scope", False) or len(analysis.entities) < 2:
            return []
        result = run_chain(question, analysis, retriever, None)
    except Exception:  # la trace ne doit jamais casser l'affichage
        return []
    return [
        {"name": s.name, "inputs": dict(s.inputs), "outputs": dict(s.outputs),
         "evidence_ids": list(s.evidence_ids)}
        for s in result.steps
    ]


# ------------------------------------------------------------------ graphe
def _graph_from_chain(steps: list[dict]) -> dict:
    pairs = _step_outputs(steps, "pairs").get("pairs") or []
    levels = {item.get("pair"): item
              for item in _step_outputs(steps, "levels").get("levels") or []}
    absences = _step_outputs(steps, "absences").get("absences") or []

    direct: list[dict] = []
    class_entries: list[dict] = []
    related: list[dict] = []
    absence: list[dict] = []

    for pair in pairs:
        pair_name = pair.get("pair", "")
        scope = pair.get("scope", "")
        if scope in ("direct", "class"):
            target = direct if scope == "direct" else class_entries
            for entry in pair.get("entries") or []:
                target.append({
                    "pair": pair_name,
                    "label": entry.get("label", ""),
                    "level": entry.get("level", ""),
                    "scope": scope,
                    "chunk_ids": list(entry.get("chunk_ids") or []),
                })
            for entry in pair.get("ignored_entries") or []:
                class_entries.append({
                    "pair": pair_name,
                    "label": entry.get("label", ""),
                    "level": entry.get("level", ""),
                    "scope": "class",
                    "chunk_ids": list(entry.get("chunk_ids") or []),
                })
        elif scope == "related_class":
            level = (levels.get(pair_name) or {}).get("related_class_level", "")
            for entry in pair.get("entries") or []:
                related.append({
                    "pair": pair_name,
                    "via": "",
                    "class": entry.get("label", ""),
                    "level": entry.get("level") or level,
                    "scope": "related_class",
                    "chunk_ids": list(entry.get("chunk_ids") or []),
                })

    for item in absences:
        pair_name = item.get("pair", "")
        related_items = []
        level = (levels.get(pair_name) or {}).get("related_class_level", "")
        for entry in item.get("related_entries") or []:
            rel = {
                "pair": pair_name,
                "via": entry.get("via", ""),
                "class": entry.get("label", ""),
                "level": level,
                "scope": "related_class",
                "chunk_ids": list(entry.get("evidence_ids") or []),
            }
            related.append(rel)
            related_items.append(rel)
        absence.append({
            "pair": pair_name,
            "message": item.get("message", ""),
            "graph_message": item.get("graph_message", ""),
            "missing": list(item.get("missing") or []),
            "no_passage": bool(item.get("no_passage")),
            "related": related_items,
        })

    return {"direct": direct, "class": class_entries,
            "related": related, "absence": absence}


def _normalize_graph(raw_trace: dict, steps: list[dict] | None = None,
                     route: str = "search") -> dict:
    if route == "chain" and steps:
        return _graph_from_chain(steps)
    g = raw_trace.get("graph") or (raw_trace.get("retrieval") or {}).get("graph") or {}
    related = []
    for item in g.get("related", []):
        if isinstance(item, dict):
            related.append({"via": item.get("via", ""), "class": item.get("class", "")})
        else:
            related.append({"via": "", "class": str(item)})
    return {
        "direct": list(g.get("direct", [])),
        "class": list(g.get("class", [])),
        "related": related,
        "absence": list(g.get("absence", [])),
    }


# ------------------------------------------------------------------ règles
def _levels_summary(steps: list[dict]) -> tuple[str | None, str | None]:
    outputs = _step_outputs(steps, "levels")
    return outputs.get("max_level"), outputs.get("related_class_max_level")


def _max_level_from_short(short: str) -> str | None:
    match = re.search(
        r"Niveau retenu\s*\([^)]*\)\s*:\s*([^.\n]+)",
        short or "",
        flags=re.IGNORECASE,
    )
    return match.group(1).strip() if match else None


def _why_map(ans: Any, raw_trace: dict, steps: list[dict]) -> dict[str, list[str]]:
    why: dict[str, list[str]] = {}

    def _add(chunk_id: str, reason: str) -> None:
        if not chunk_id or not reason:
            return
        reasons = why.setdefault(chunk_id, [])
        if reason not in reasons:
            reasons.append(reason)

    # Les raisons déjà portées par une trace de passage sont conservées.
    for item in raw_trace.get("passages", []) or []:
        if isinstance(item, dict) and item.get("chunk_id"):
            for reason in item.get("why", []) or []:
                _add(item["chunk_id"], str(reason))

    for pair in _step_outputs(steps, "pairs").get("pairs") or []:
        scope = pair.get("scope", "")
        for entry in pair.get("entries") or []:
            for chunk_id in entry.get("chunk_ids") or []:
                if scope == "direct":
                    _add(chunk_id, "entrée directe")
                elif scope == "class":
                    _add(chunk_id, "entrée de classe")
                elif scope == "related_class":
                    _add(chunk_id, "preuve indirecte (classe voisine)")
        for entry in pair.get("ignored_entries") or []:
            for chunk_id in entry.get("chunk_ids") or []:
                _add(chunk_id, "entrée de classe (moins spécifique qu'une entrée directe)")

    for entity in _step_outputs(steps, "rcp").get("entities") or []:
        for section, chunks in (entity.get("sections") or {}).items():
            for chunk in chunks or []:
                label = "posologie" if section == "4.2" else "précautions"
                _add(chunk.get("chunk_id", ""), f"RCP {section} ({label})")

    slot = raw_trace.get("rcp_slot")
    if slot:
        _add(slot, "place gardée pour la posologie")

    cit_by_num = {c.n: c.chunk_id for c in getattr(ans, "citations", [])}
    for flag in getattr(ans, "flags", []) or []:
        match = re.match(r"\[(\d+)\]\s*(.+)", str(flag))
        if match:
            chunk_id = cit_by_num.get(int(match.group(1)))
            if chunk_id:
                _add(chunk_id, match.group(2).strip())

    return why


# ------------------------------------------------------------------ conflits
def _normalize_conflicts(raw_trace: dict) -> list[dict]:
    out = []
    for c in raw_trace.get("conflicts", []):
        d = _as_dict(c)
        out.append({
            "id": d.get("id", ""),
            "dci": d.get("dci", ""),
            "product": d.get("product", ""),
            "field": d.get("field", ""),
            "value_kept": d.get("value_kept", d.get("value_a", "")),
            "source_kept": d.get("source_kept", d.get("source_a", "")),
            "date_kept": d.get("date_kept", d.get("date_a", "")),
            "value_other": d.get("value_other", d.get("value_b", "")),
            "source_other": d.get("source_other", d.get("source_b", "")),
            "date_other": d.get("date_other", d.get("date_b", "")),
            "display": d.get("display", ""),
        })
    return out


def _normalize_tools(raw_trace: dict) -> list[dict]:
    out = []
    for t in raw_trace.get("tools", []):
        d = _as_dict(t)
        out.append({
            "name": d.get("name", ""),
            "args": dict(d.get("args", {})),
            "result": d.get("result"),
        })
    return out


def _detect_route(ans: Any, raw_trace: dict, steps: list[dict] | None = None) -> str:
    if raw_trace.get("route") in ("refused", "search", "chain", "tools"):
        return raw_trace["route"]
    if getattr(ans, "status", "") == "refused":
        return "refused"
    if raw_trace.get("tools"):
        return "tools"
    if raw_trace.get("chain") or steps:
        return "chain"
    return "search"


def _llm_counts(raw_trace: dict, llm: Any) -> dict:
    if llm is not None and hasattr(llm, "call_stats"):
        session = llm.call_stats().get("this_session", {})
        return {
            "calls": int(session.get("calls", 0)),
            "cached": int(session.get("cached", 0)),
        }
    llm_info = raw_trace.get("llm") or {}
    return {
        "calls": int(llm_info.get("calls", 0)),
        "cached": int(llm_info.get("cached", 0)),
    }


def build_trace(ans: Any, llm: Any = None, retriever: Any = None,
                chain_steps: list | None = None) -> dict:
    """Construit la trace normalisée W2 depuis un objet ``Answer``.

    ``chain_steps`` permet à l'interface de réutiliser les étapes de chaîne
    déjà calculées (et mises en cache). Sans elles, la chaîne déterministe est
    rejouée quand un retriever est fourni.
    """
    raw_trace = dict(getattr(ans, "trace", None) or {})
    by_id = getattr(retriever, "by_id", {}) if retriever is not None else {}

    steps = _normalize_chain(raw_trace, chain_steps)
    route = _detect_route(ans, raw_trace, steps)
    if route == "chain" and not _has_chain_details(steps) and retriever is not None:
        steps = _normalize_chain({"chain": _recompute_chain(ans, retriever)})

    passages = _normalize_passages(
        ans, raw_trace, by_id,
        _why_map(ans, raw_trace, steps),
    )

    rules_raw = raw_trace.get("rules") or {}
    flags = list(rules_raw.get("flags", getattr(ans, "flags", []) or []))
    levels_max, related_max = _levels_summary(steps)
    max_level = (
        levels_max
        or rules_raw.get("max_level")
        or raw_trace.get("max_level")
        or _max_level_from_short(getattr(ans, "short", ""))
    )

    ver_raw = getattr(ans, "verification", None) or raw_trace.get("verification") or {}
    verification = {
        "rate": ver_raw.get("rate"),
        "removed": list(ver_raw.get("removed", [])),
    }

    numbers_raw = raw_trace.get("numbers") or {}
    blocked = list(numbers_raw.get("blocked", getattr(ans, "blocked_numbers", []) or []))

    return {
        "route": route,
        "passages": passages,
        "graph": _normalize_graph(raw_trace, steps, route),
        "chain": steps,
        "rules": {"flags": flags, "max_level": max_level,
                  "related_max_level": related_max},
        "conflicts": _normalize_conflicts(raw_trace),
        "numbers": {"blocked": blocked},
        "verification": verification,
        "tools": _normalize_tools(raw_trace),
        "versions": list(raw_trace.get("versions", []) or []),
        "llm": _llm_counts(raw_trace, llm),
    }


# ------------------------------------------------------------------ affichage
def _limit_key(text: str) -> str:
    key = unicodedata.normalize("NFKD", (text or "").lower())
    key = "".join(char for char in key if not unicodedata.combining(char))
    key = re.sub(r"[^\w\s]", " ", key, flags=re.UNICODE)
    return re.sub(r"\s+", " ", key).strip()


def dedupe_limits(limits: list[str]) -> list[str]:
    """Retire les limites identiques ou quasi identiques pour l'affichage.

    Les doublons sont repérés après minuscules et suppression de la
    ponctuation. Une limite qui rappelle qu'une absence n'est pas « sans
    risque » est toujours conservée.
    """
    groups: dict[str, list[str]] = {}
    order: list[str] = []
    for limit in limits or []:
        key = _limit_key(str(limit))
        if not key:
            continue
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(str(limit))

    out: list[str] = []
    for key in order:
        candidates = groups[key]
        keep = next((x for x in candidates if "sans risque" in x.lower()), candidates[0])
        out.append(keep)
    return out


def group_flags(flags: list[str]) -> dict[str, list[str]]:
    """Répartit les drapeaux dans les cinq familles affichées par l'interface."""
    groups: dict[str, list[str]] = {name: [] for name in FLAG_GROUPS}
    for flag in flags or []:
        text = str(flag)
        low = text.lower()
        if "preuve indirecte" in low:
            groups["Preuves indirectes"].append(text)
        elif ("source non officielle" in low or "rang 4" in low
              or "forme topique" in low):
            groups["Sources faibles ou forme topique"].append(text)
        elif "phrase retirée" in low:
            groups["Phrases retirées"].append(text)
        elif "chiffre" in low and ("bloqu" in low or "absent" in low):
            groups["Chiffres bloqués"].append(text)
        else:
            groups["Autres contrôles"].append(text)
    return groups


def flags_for_citation(flags: list[str], num: int) -> list[str]:
    """Drapeaux qui concernent précisément la source ``[num]``."""
    pattern = re.compile(rf"^\[{num}\]\s*(.+)")
    out = []
    for flag in flags or []:
        match = pattern.match(str(flag))
        if match:
            out.append(match.group(1).strip())
    return out
