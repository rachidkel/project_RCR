"""Interface web Streamlit Pharmeazor (Lot W2).

Lancer depuis la racine du dépôt :
    streamlit run app/streamlit_app.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "src"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from app.demo_questions import DEMO_KEYS, DEMO_QUESTIONS  # noqa: E402
from pharmeazor.answer import answer  # noqa: E402
from pharmeazor.chains import run_chain  # noqa: E402
from pharmeazor.llm import CacheMiss, LLMClient, LLMError  # noqa: E402
from pharmeazor.query import analyze_query  # noqa: E402
from pharmeazor.retrieval import Retriever  # noqa: E402
from pharmeazor.trace import (  # noqa: E402
    build_trace, dedupe_limits, flags_for_citation, group_flags,
    linkify_citations,
)

SCOPE_LABELS = {
    "direct": "entrée directe",
    "class": "entrée de classe",
    "related_class": "preuve indirecte (classe voisine)",
    "absence": "absence d'entrée",
}


@st.cache_resource(show_spinner="Chargement de l'index BM25...")
def _load_retriever(load_dense: bool = False) -> Retriever:
    return Retriever(load_dense=load_dense)


def _enrich_chain_steps(question: str, retriever: Retriever, trace_dict: dict,
                        method: str) -> list[dict]:
    steps = trace_dict.get("chain") or []
    if not steps:
        return []
    has_details = any(
        isinstance(step, dict) and (step.get("outputs") or step.get("evidence_ids"))
        for step in steps
    )
    if has_details:
        return steps

    cache = st.session_state.setdefault("_chain_cache", {})
    key = (question, method)
    if key in cache:
        return cache[key]

    analysis = analyze_query(question)
    if len(analysis.entities) < 2:
        return steps
    res = run_chain(question, analysis, retriever, None)
    enriched = [
        {
            "name": s.name,
            "inputs": dict(s.inputs),
            "outputs": dict(s.outputs),
            "evidence_ids": list(s.evidence_ids),
        }
        for s in res.steps
    ]
    cache[key] = enriched
    return enriched


# ------------------------------------------------------------------ affichage
def _status_badge(status: str) -> str:
    return {
        "answered": "✅ Réponse sourcée",
        "cannot_conclude": "⚠️ Impossible de conclure",
        "refused": "🚫 Hors périmètre (refus)",
    }.get(status, status)


def _render_limits(limits: list[str]) -> None:
    for limit in dedupe_limits(limits):
        st.write(f"- {limit}")


def _format_conflict(conflict: dict) -> str:
    return (
        f"Désaccord détecté ({conflict.get('field') or 'champ inconnu'}) : "
        f"« {conflict.get('value_kept')} » "
        f"({conflict.get('source_kept')}, {conflict.get('date_kept')}) retenue ; "
        f"« {conflict.get('value_other')} » "
        f"({conflict.get('source_other')}, {conflict.get('date_other')}) "
        "signalée comme différente."
    )


def _render_flags(flags: list[str]) -> None:
    groups = group_flags(flags)
    renderers = {
        "Preuves indirectes": st.info,
        "Sources faibles ou forme topique": st.warning,
        "Phrases retirées": st.error,
        "Chiffres bloqués": st.warning,
        "Autres contrôles": st.caption,
    }
    for label, items in groups.items():
        if not items:
            continue
        st.markdown(f"**{label}**")
        for item in items:
            renderers[label](item)


def _render_versions(versions: list[str]) -> None:
    if not versions:
        return
    st.markdown("**Notes de version des documents**")
    for note in versions:
        st.warning(note)


def _render_source(ans, tr: dict, citation, by_id: dict) -> None:
    passage = next(
        (p for p in tr["passages"] if p.get("chunk_id") == citation.chunk_id),
        None,
    )
    st.markdown(f'<div id="source-{citation.n}"></div>', unsafe_allow_html=True)
    header = (
        f"[{citation.n}] {citation.source_name} — rang {citation.authority_rank} "
        f"— édition : {citation.edition} — collecte : {citation.collected_at}"
    )
    with st.expander(header, expanded=True):
        if passage and passage.get("why"):
            st.markdown("**Pourquoi ce passage :** " + " · ".join(passage["why"]))
        if ans.trace.get("rcp_slot") == citation.chunk_id:
            st.info("Place gardée pour la posologie (RCP).")
        full_text = by_id.get(citation.chunk_id, {}).get("text") or citation.quote
        st.write(full_text)
        st.caption(f"Identifiant : `{citation.chunk_id}`")
        for flag in flags_for_citation(ans.flags, citation.n):
            st.warning(flag)


def _render_sentences(ans) -> None:
    verification = ans.verification or {}
    sentences = verification.get("sentences") or ans.sentences or []
    if not sentences:
        st.write("Aucune phrase à vérifier.")
        return

    rate = verification.get("rate")
    removed = verification.get("removed") or []
    if rate is not None:
        st.metric("Phrases étayées", f"{float(rate) * 100:.1f} %")
    if removed:
        st.caption(
            f"{len(removed)} phrase(s) retirée(s) : elles ne sont pas affichées "
            "dans la réponse."
        )

    rows = []
    for sentence in sentences:
        supported = sentence.get("supported")
        if supported is True:
            verdict = "✅ étayée"
        elif supported is False:
            verdict = "❌ retirée — non affichée dans la réponse"
        else:
            verdict = "❔ non tranchée"
        method = {"rule": "règle", "judge": "juge"}.get(
            sentence.get("method"), sentence.get("method") or "—"
        )
        citations = ", ".join(f"[{n}]" for n in sentence.get("citations") or []) or "—"
        rows.append({
            "Phrase": sentence.get("texte", ""),
            "Citations": citations,
            "Verdict": verdict,
            "Méthode": method,
            "Raison": sentence.get("reason") or "—",
        })
    st.dataframe(rows, width="stretch", hide_index=True)


def _render_tools(tools: list[dict]) -> None:
    if not tools:
        st.write("Aucun appel d'outil.")
        return
    for tool in tools:
        with st.expander(f"Outil `{tool.get('name')}`", expanded=False):
            st.write("**Arguments**")
            st.json(tool.get("args") or {})
            st.write("**Résultat**")
            st.json(tool.get("result"))


def _graph_text(item) -> str:
    if not isinstance(item, dict):
        return str(item)
    pieces = []
    if item.get("pair"):
        pieces.append(f"**{item['pair']}**")
    label = item.get("label") or item.get("class")
    if label:
        pieces.append(str(label))
    if item.get("level"):
        pieces.append(f"niveau : {item['level']}")
    if item.get("chunk_ids"):
        pieces.append(f"{len(item['chunk_ids'])} passage(s)")
    return " — ".join(pieces) or str(item)


def _render_graph(graph: dict) -> None:
    direct = graph.get("direct") or []
    class_entries = graph.get("class") or []
    related = graph.get("related") or []
    absence = graph.get("absence") or []

    st.markdown("**Entrées directes**")
    if direct:
        for item in direct:
            st.markdown(f"- {_graph_text(item)}")
    else:
        st.caption("Aucune entrée directe.")

    st.markdown("**Entrées de classe**")
    if class_entries:
        for item in class_entries:
            st.markdown(f"- {_graph_text(item)}")
    else:
        st.caption("Aucune entrée de classe.")

    st.markdown("**Classes voisines (preuve indirecte)**")
    if related:
        with_via = [item for item in related if isinstance(item, dict) and item.get("via")]
        without_via = [item for item in related if not (isinstance(item, dict) and item.get("via"))]
        for via in sorted({item["via"] for item in with_via}):
            st.markdown(f"**Via `{via}`**")
            for item in (item for item in with_via if item.get("via") == via):
                level = item.get("level") or "niveau non précisé"
                st.markdown(f"- {item.get('class')} — {level}")
        for item in without_via:
            st.markdown(f"- {_graph_text(item)}")
    else:
        st.caption("Aucune classe voisine.")

    st.markdown("**Absences**")
    if absence:
        for item in absence:
            if isinstance(item, dict):
                st.markdown(f"- **{item.get('pair')}** : aucune entrée directe ou de classe.")
                if item.get("missing"):
                    st.caption("Entité absente du graphe : " + ", ".join(item["missing"]))
                if item.get("message"):
                    st.caption(item["message"])
            else:
                st.markdown(f"- **{item}** : aucune entrée directe ou de classe.")
    else:
        st.caption("Aucune absence signalée.")


def _render_chain_step(step: dict) -> None:
    name = step.get("name", "")
    outputs = step.get("outputs") or {}
    st.markdown(f"**Étape `{name}`**")

    if name == "entities":
        for entity in outputs.get("entities") or []:
            classes = ", ".join(entity.get("classes") or []) or "—"
            st.markdown(f"- **{entity.get('term')}** ({entity.get('dci')}) — classes : {classes}")
    elif name == "pairs":
        for pair in outputs.get("pairs") or []:
            st.markdown(
                f"- **{pair.get('pair')}** — {SCOPE_LABELS.get(pair.get('scope'), pair.get('scope'))}"
            )
            for entry in pair.get("entries") or []:
                st.caption(
                    f"  • {entry.get('label')} — {entry.get('level') or 'niveau non précisé'} "
                    f"— {len(entry.get('chunk_ids') or [])} passage(s)"
                )
            if pair.get("ignored_entries"):
                st.caption(f"  • {len(pair['ignored_entries'])} entrée(s) de classe moins spécifique(s)")
            if pair.get("missing"):
                st.caption("  • entité absente du graphe : " + ", ".join(pair["missing"]))
            if pair.get("no_passage"):
                st.caption("  • interaction connue du graphe, sans passage citable dans le corpus.")
    elif name == "levels":
        for level in outputs.get("levels") or []:
            value = level.get("level") or "niveau non fixé"
            st.markdown(f"- **{level.get('pair')}** — {value} ({level.get('scope')})")
        st.caption(f"Niveau maximal retenu : {outputs.get('max_level') or '—'}")
        st.caption(
            "Niveau des classes voisines (preuve indirecte) : "
            f"{outputs.get('related_class_max_level') or '—'}"
        )
    elif name == "absences":
        for absence in outputs.get("absences") or []:
            st.markdown(f"- **{absence.get('pair')}** — aucune entrée directe ou de classe")
            for related in absence.get("related_entries") or []:
                st.caption(
                    f"  • classe voisine {related.get('label')} via {related.get('via')}"
                )
    elif name == "equivalents":
        for equivalent in outputs.get("equivalents") or []:
            st.markdown(
                f"- **{equivalent.get('entity')}** — "
                f"{len(equivalent.get('presentations') or [])} présentation(s)"
            )
    elif name == "rcp":
        for entity in outputs.get("entities") or []:
            st.markdown(f"- **{entity.get('entity')}**")
            for section, chunks in (entity.get("sections") or {}).items():
                if chunks:
                    st.caption(f"  • RCP {section} : {len(chunks)} passage(s)")
                else:
                    st.caption(f"  • RCP {section} : aucun passage")
    else:
        st.json(outputs)


def _render_answer_tab(ans, tr: dict, by_id: dict) -> None:
    st.subheader(_status_badge(ans.status))

    st.markdown("**(a) Réponse courte**")
    valid_nums = {c.n for c in ans.citations}
    st.markdown(linkify_citations(ans.short, valid_nums), unsafe_allow_html=True)

    if ans.explanation:
        st.markdown("**(b) Explication**")
        st.markdown(linkify_citations(ans.explanation, valid_nums), unsafe_allow_html=True)

    st.markdown("**(c) Sources**")
    if not ans.citations:
        st.info("Aucune source citée.")
    else:
        for citation in ans.citations:
            _render_source(ans, tr, citation, by_id)
        if tr["conflicts"]:
            st.markdown("**Désaccords entre sources**")
            for conflict in tr["conflicts"]:
                st.warning(_format_conflict(conflict))

    st.markdown("**(d) Confiance et limites**")
    st.write(f"**Confiance :** {ans.confidence}")
    _render_limits(ans.limits)
    _render_versions(tr.get("versions") or [])
    if ans.flags:
        st.markdown("**Contrôles et alertes**")
        _render_flags(ans.flags)


def _render_trace_tab(ans, tr: dict, by_id: dict) -> None:
    c1, c2, c3 = st.columns(3)
    c1.metric("Route", tr["route"])
    c2.metric("Appels LLM réels", tr["llm"]["calls"])
    c3.metric("Lus depuis le cache", tr["llm"]["cached"])

    with st.expander("1. Passages sélectionnés", expanded=True):
        if tr["passages"]:
            for passage in tr["passages"]:
                title = (
                    f"[{passage['n']}] {passage.get('source_id') or 'source'} "
                    f"— rang {passage.get('rank') if passage.get('rank') is not None else '—'}"
                )
                with st.expander(title, expanded=False):
                    if passage.get("why"):
                        st.markdown("**Pourquoi ce passage :** " + " · ".join(passage["why"]))
                    if ans.trace.get("rcp_slot") == passage["chunk_id"]:
                        st.info("Place gardée pour la posologie (RCP).")
                    full_text = by_id.get(passage["chunk_id"], {}).get("text")
                    if full_text:
                        st.write(full_text)
                    st.caption(f"Identifiant : `{passage['chunk_id']}`")
        else:
            st.write("Aucun passage.")

    with st.expander("2. Étapes de la chaîne multi-étapes", expanded=bool(tr["chain"])):
        if not tr["chain"]:
            st.write("Chaîne non utilisée (moins de 2 entités ou refus).")
        else:
            for step in tr["chain"]:
                _render_chain_step(step)

    with st.expander("3. Relations du graphe", expanded=True):
        _render_graph(tr["graph"])

    with st.expander("4. Règles appliquées et conflits", expanded=True):
        st.write(f"**Niveau maximal retenu :** {tr['rules']['max_level'] or '—'}")
        related_max = tr["rules"].get("related_max_level")
        if related_max:
            st.caption(
                "Niveau des classes voisines, preuve indirecte : "
                f"{related_max} (jamais retenu comme niveau de la paire)."
            )
        if tr["conflicts"]:
            st.dataframe(tr["conflicts"], width="stretch")
        else:
            st.write("Aucun conflit entre sources détecté.")
        if tr["rules"]["flags"]:
            _render_flags(tr["rules"]["flags"])
        _render_versions(tr.get("versions") or [])

    with st.expander("5. Contrôle des chiffres, vérification phrase par phrase et outils", expanded=True):
        st.write(f"**Chiffres bloqués :** {tr['numbers']['blocked'] or 'aucun'}")
        st.markdown("**Vérification phrase par phrase**")
        _render_sentences(ans)
        st.markdown("**Appels d'outils**")
        _render_tools(tr["tools"])


def main() -> None:
    st.set_page_config(page_title="Pharmeazor — Assistant Pharmaceutique", page_icon="💊", layout="wide")
    st.title("💊 Pharmeazor — Assistant d'aide à la décision pharmaceutique")
    st.caption(
        "Système d'information sourcé pour pharmaciens et étudiants en santé. "
        "Ne prescrit pas, ne pose pas de diagnostic."
    )

    demo_param = str(st.query_params.get("demo", "")).lower()
    if demo_param in DEMO_KEYS and st.session_state.get("_last_demo") != demo_param:
        st.session_state["question"] = DEMO_QUESTIONS[DEMO_KEYS[demo_param]]
        st.session_state["_last_demo"] = demo_param
        st.session_state["auto_run"] = True
    elif "question" not in st.session_state:
        st.session_state["question"] = DEMO_QUESTIONS["Q3 — Amlodipine + Ibuprofène"]

    with st.sidebar:
        st.header("Paramètres")
        offline = st.toggle("Hors ligne (cache seulement)", value=True)
        method = st.selectbox("Méthode de recherche", ["bm25", "hybrid"], index=0)
        if offline and method == "hybrid":
            st.info(
                "En mode hors ligne, les questions à un seul médicament peuvent "
                "manquer dans le cache. La démonstration utilise `bm25`."
            )
        st.divider()
        st.subheader("Questions de démonstration")
        for label, q_text in DEMO_QUESTIONS.items():
            if st.button(label, width="stretch"):
                st.session_state["question"] = q_text
                st.session_state["auto_run"] = True

    question = st.text_area(
        "Posez votre question pharmaceutique :",
        key="question",
        height=100,
    )
    run_clicked = st.button("Analyser la question", type="primary") or st.session_state.pop("auto_run", False)

    if not run_clicked and "last_result" not in st.session_state:
        run_clicked = True

    if run_clicked and question.strip():
        retriever = _load_retriever(load_dense=(method != "bm25"))
        llm = LLMClient(offline=offline)
        try:
            ans = answer(question, retriever=retriever, llm=llm, method=method)
            steps = _enrich_chain_steps(question, retriever, ans.trace, method)
            tr = build_trace(
                ans, llm=llm, retriever=retriever,
                chain_steps=steps or None,
            )
            st.session_state["last_result"] = (ans, tr, retriever.by_id)
            st.session_state["last_error"] = None
        except CacheMiss:
            st.session_state["last_result"] = None
            st.session_state["last_error"] = (
                "Réponse absente du cache hors ligne pour cette question. "
                "Désactivez « Hors ligne (cache seulement) » avec une clé GROQ_API_KEY valide."
            )
        except LLMError as err:
            st.session_state["last_result"] = None
            st.session_state["last_error"] = str(err)

    if st.session_state.get("last_error"):
        st.warning(st.session_state["last_error"])
        return

    if not st.session_state.get("last_result"):
        return

    ans, tr, by_id = st.session_state["last_result"]

    tab_answer, tab_trace = st.tabs(["Réponse & Sources", "Trace du raisonnement"])

    with tab_answer:
        _render_answer_tab(ans, tr, by_id)

    with tab_trace:
        _render_trace_tab(ans, tr, by_id)


if __name__ == "__main__":
    main()
