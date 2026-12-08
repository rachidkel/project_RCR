"""Interface web Streamlit Pharmeazor (Lot W2).

Lancer depuis la racine du dépôt :
    streamlit run app/streamlit_app.py
"""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from pharmeazor.answer import answer
from pharmeazor.chains import run_chain
from pharmeazor.llm import CacheMiss, LLMClient
from pharmeazor.query import analyze_query
from pharmeazor.retrieval import Retriever
from pharmeazor.trace import build_trace

DEMO_QUESTIONS = {
    "Q3 — Amlodipine + Ibuprofène": (
        "Pour un patient hypertendu âgé qui prend déjà de l'Amlodipine, est-il possible de lui "
        "associer de l'Ibuprofène pour traiter des douleurs articulaires ? Quel est le niveau "
        "d'interaction documenté, quelles sont les précautions ou contre-indications spécifiques, "
        "quelle est la posologie maximale recommandée, et que disent les sources officielles à ce sujet ?"
    ),
    "Ordonnance — 4 médicaments": (
        "Un patient fictif prend du ramipril, de l'hydrochlorothiazide, de l'ibuprofène "
        "et de l'amoxicilline + acide clavulanique. Quelles interactions faut-il vérifier ?"
    ),
    "Dosage — Paracétamol": "Quel est le dosage disponible du paracétamol ?",
    "Hors périmètre — Refus": "Quel médicament prendre pour mes douleurs dentaires ?",
}

DEMO_KEYS = {
    "q3": "Q3 — Amlodipine + Ibuprofène",
    "ordonnance": "Ordonnance — 4 médicaments",
    "dosage": "Dosage — Paracétamol",
    "refus": "Hors périmètre — Refus",
}

_CIT_RE = re.compile(r"\[(\d+)\]")


def _linkify_citations(text: str, valid_nums: set[int]) -> str:
    escaped = html.escape(text or "")

    def _repl(match: re.Match[str]) -> str:
        num = int(match.group(1))
        if num in valid_nums:
            return f'<a href="#source-{num}" style="text-decoration:none;font-weight:600;">[{num}]</a>'
        return f"[{num}]"

    return _CIT_RE.sub(_repl, escaped).replace("\n", "<br>")


@st.cache_resource(show_spinner="Chargement de l'index BM25...")
def _load_retriever(load_dense: bool = False) -> Retriever:
    return Retriever(load_dense=load_dense)


def _enrich_chain_steps(question: str, retriever: Retriever, trace_dict: dict) -> list[dict]:
    steps = trace_dict.get("chain") or []
    if not steps:
        return []
    has_details = any(s.get("outputs") or s.get("evidence_ids") for s in steps)
    if has_details:
        return steps
    analysis = analyze_query(question)
    if len(analysis.entities) < 2:
        return steps
    res = run_chain(question, analysis, retriever, None)
    return [
        {
            "name": s.name,
            "inputs": dict(s.inputs),
            "outputs": dict(s.outputs),
            "evidence_ids": list(s.evidence_ids),
        }
        for s in res.steps
    ]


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
            tr = build_trace(ans, llm=llm, retriever=retriever)
            tr["chain"] = _enrich_chain_steps(question, retriever, tr)
            st.session_state["last_result"] = (ans, tr, retriever.by_id)
            st.session_state["last_error"] = None
        except CacheMiss:
            st.session_state["last_result"] = None
            st.session_state["last_error"] = (
                "Réponse absente du cache hors ligne pour cette question. "
                "Désactivez « Hors ligne (cache seulement) » avec une clé GROQ_API_KEY valide."
            )

    if st.session_state.get("last_error"):
        st.warning(st.session_state["last_error"])
        return

    if not st.session_state.get("last_result"):
        return

    ans, tr, by_id = st.session_state["last_result"]
    valid_nums = {c.n for c in ans.citations}

    tab_answer, tab_trace = st.tabs(["Réponse & Sources", "Trace du raisonnement"])

    with tab_answer:
        status_badge = {
            "answered": "✅ Réponse sourcée",
            "cannot_conclude": "⚠️ Impossible de conclure",
            "refused": "🚫 Hors périmètre (refus)",
        }.get(ans.status, ans.status)
        st.subheader(status_badge)

        st.markdown("**(a) Réponse courte**")
        st.markdown(_linkify_citations(ans.short, valid_nums), unsafe_allow_html=True)

        if ans.explanation:
            st.markdown("**(b) Explication**")
            st.markdown(_linkify_citations(ans.explanation, valid_nums), unsafe_allow_html=True)

        st.markdown("**(c) Sources**")
        if not ans.citations:
            st.info("Aucune source citée.")
        else:
            for c in ans.citations:
                st.markdown(f'<div id="source-{c.n}"></div>', unsafe_allow_html=True)
                full_text = by_id.get(c.chunk_id, {}).get("text") or c.quote
                header = (
                    f"[{c.n}] {c.source_name} — rang {c.authority_rank} "
                    f"— édition : {c.edition} — collecte : {c.collected_at}"
                )
                with st.expander(header, expanded=True):
                    st.write(full_text)
                    st.caption(f"Identifiant : `{c.chunk_id}`")

        st.markdown("**(d) Confiance et limites**")
        st.write(f"**Confiance :** {ans.confidence}")
        for lim in ans.limits:
            st.write(f"- {lim}")
        if ans.flags:
            st.markdown("**Contrôles et alertes**")
            for fl in ans.flags:
                st.warning(fl)

    with tab_trace:
        c1, c2, c3 = st.columns(3)
        c1.metric("Route", tr["route"])
        c2.metric("Appels LLM réels", tr["llm"]["calls"])
        c3.metric("Lus depuis le cache", tr["llm"]["cached"])

        with st.expander("1. Passages sélectionnés", expanded=True):
            if tr["passages"]:
                st.dataframe(tr["passages"], width="stretch")
            else:
                st.write("Aucun passage.")

        with st.expander("2. Étapes de la chaîne multi-étapes", expanded=bool(tr["chain"])):
            if not tr["chain"]:
                st.write("Chaîne non utilisée (moins de 2 entités ou refus).")
            else:
                for step in tr["chain"]:
                    st.markdown(f"**Étape `{step['name']}`**")
                    st.json({"outputs": step["outputs"], "evidence_ids": step["evidence_ids"]})

        with st.expander("3. Relations du graphe", expanded=True):
            st.json(tr["graph"])

        with st.expander("4. Règles appliquées et conflits", expanded=True):
            st.write(f"**Niveau maximal retenu :** {tr['rules']['max_level'] or '—'}")
            st.write(f"**Alertes :** {tr['rules']['flags'] or 'aucune'}")
            if tr["conflicts"]:
                st.dataframe(tr["conflicts"], width="stretch")
            else:
                st.write("Aucun conflit entre sources détecté.")

        with st.expander("5. Contrôle des chiffres, vérification phrase par phrase et outils", expanded=True):
            st.write(f"**Chiffres bloqués :** {tr['numbers']['blocked'] or 'aucun'}")
            st.write(f"**Vérification des phrases :** {tr['verification']}")
            if getattr(ans, "sentences", None):
                st.dataframe(ans.sentences, width="stretch")
            st.write(f"**Appels d'outils :** {tr['tools'] or 'aucun'}")


if __name__ == "__main__":
    main()
