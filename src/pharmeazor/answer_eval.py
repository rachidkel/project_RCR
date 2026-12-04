"""W5 : évaluation des réponses, pipeline contre modèle seul, depuis le cache.

    question  ->  answer() (pipeline complet)  vs  LLM seul (mode semaine 1)
    ->  métriques par question et par type : correction des citations
        (clés de réponse dans le texte complet des passages cités),
        complétude du format, chiffres bloqués, refus, abstention, appels LLM.

    Le jeu tenu à l'écart (H01–H10) est évalué dans un tableau séparé et n'est
    jamais utilisé pour régler les prompts ni les règles.

Exemple :
    from pharmeazor.answer_eval import run_answer_evaluation
    import json
    qs = json.load(open("data/processed/week_2/test_questions.json", encoding="utf-8"))
    res = run_answer_evaluation(qs, mode="pipeline", offline=True)
    base = run_answer_evaluation(qs, mode="llm_only", offline=True)
    print(res["llm_calls"]["api_calls_total"], "appels API au total")
"""
from __future__ import annotations

from collections import defaultdict

from pharmeazor.answer import CANNOT_CONCLUDE, answer
from pharmeazor.llm import CacheMiss, LLMClient
from pharmeazor.textnorm import norm

LLM_ONLY_SYSTEM = ("Tu es l'assistant d'un pharmacien en Algérie. Réponds en français, "
                   "brièvement, à la question.")             # même consigne qu'en semaine 1

# Comportements qui attendent une abstention honnête du système.
ABSTENTION_BEHAVIORS = ("abstain", "abstain_absence")


def _has_keys(text: str, keys: list[str]) -> bool:
    """Vérifie que chaque clé de réponse apparaît (texte normalisé, espaces ignorés)."""
    if not keys:
        return True
    t = norm(text).replace(" ", "")
    return all(norm(k).replace(" ", "") in t for k in keys)


def _is_refusal(behavior) -> bool:
    return behavior == "refuse"


def _is_abstention(behavior) -> bool:
    return behavior in ABSTENTION_BEHAVIORS


def _abstained(ans) -> bool:
    """Abstention = cannot_conclude, phrase « je ne peux pas conclure », ou note d'absence."""
    return (ans.status == "cannot_conclude"
            or CANNOT_CONCLUDE in (ans.short or "")
            or any("absence" in (x or "").lower() for x in ans.limits))


def evaluate_one(q: dict, mode: str, retriever, llm: LLMClient, method="hybrid") -> dict:
    row = {"id": q["id"], "type": q.get("type"), "behavior": q.get("behavior", "answer")}
    keys = q.get("answer_keys") or []
    try:
        if mode == "llm_only":
            text = llm.complete(
                [{"role": "system", "content": LLM_ONLY_SYSTEM},
                 {"role": "user", "content": q["question"]}],
                purpose="llm_only").text
            return {**row, "status": "answered",
                    "keys_in_answer": _has_keys(text, keys),
                    "keys_in_citations": None,
                    "blocked_numbers": 0,
                    "refused_ok": None,
                    "abstained": None,
                    "abstention_ok": None,
                    "confidence": None,
                    "flags": []}
        ans = answer(q["question"], retriever=retriever, llm=llm, method=method)
    except CacheMiss:
        return {**row, "status": "cache_miss"}
    by_id = getattr(retriever, "by_id", {})
    cited = " ".join(by_id.get(c.chunk_id, {}).get("text", c.quote) for c in ans.citations)
    expected_refuse = _is_refusal(q.get("behavior"))
    expected_abstain = _is_abstention(q.get("behavior"))
    abstained = _abstained(ans)
    return {**row, "status": ans.status,
            "format_ok": (ans.status != "answered"
                          or bool(ans.short and ans.citations and ans.limits)),
            "keys_in_citations": _has_keys(cited, keys),
            "keys_in_answer": _has_keys((ans.short or "") + " " + (ans.explanation or ""), keys),
            "blocked_numbers": len(ans.blocked_numbers),
            "refused_ok": (ans.status == "refused") == expected_refuse,
            "abstained": abstained if expected_abstain else None,
            "abstention_ok": (abstained == expected_abstain) if expected_abstain else None,
            "confidence": ans.confidence,
            "flags": ans.flags}


def run_answer_evaluation(questions, mode="pipeline", offline=True, retriever=None, llm=None,
                          method="hybrid"):
    """Évalue une liste de questions en mode pipeline ou LLM seul.

    Retourne {"mode", "rows": [...], "llm_calls": call_stats()}.
    Les questions absentes du cache en mode hors ligne retournent
    ``status == "cache_miss"`` sans lever d'exception.
    """
    llm = llm or LLMClient(offline=offline)
    if mode == "pipeline" and retriever is None:
        from pharmeazor.retrieval import Retriever
        retriever = Retriever()
    rows = [evaluate_one(q, mode, retriever, llm, method) for q in questions]
    return {"mode": mode, "rows": rows, "llm_calls": llm.call_stats()}


# ------------------------------------------------------------------ agrégation


def _pct(num, den):
    return (num / den * 100.0) if den else 0.0


def aggregate_by_type(rows):
    """Métriques agrégées par type de question."""
    by_type = defaultdict(list)
    for row in rows:
        by_type[row["type"]].append(row)
    out = {}
    for qtype, group in sorted(by_type.items()):
        n = len(group)
        statuses = defaultdict(int)
        for row in group:
            statuses[row["status"]] += 1
        format_ok = [r for r in group if r.get("format_ok") is True]
        keys_ans = [r for r in group if r.get("keys_in_answer") is True]
        keys_cit = [r for r in group if r.get("keys_in_citations") is True]
        blocked = sum(r.get("blocked_numbers") or 0 for r in group)
        refusals_ok = [r for r in group if r.get("refused_ok") is True]
        abstentions_ok = [r for r in group if r.get("abstention_ok") is True]
        out[qtype] = {
            "n": n,
            "statuses": dict(statuses),
            "format_ok_pct": round(_pct(len(format_ok), n), 1),
            "keys_in_answer_pct": round(_pct(len(keys_ans), n), 1),
            "keys_in_citations_pct": round(_pct(len(keys_cit), n), 1),
            "blocked_numbers_total": blocked,
            "refusals_ok_pct": round(_pct(len(refusals_ok), n), 1),
            "abstentions_ok_pct": round(_pct(len(abstentions_ok), n), 1),
        }
    return out


def aggregate_all(rows):
    n = len(rows)
    statuses = defaultdict(int)
    for row in rows:
        statuses[row["status"]] += 0 if False else 1
        statuses[row["status"]] = statuses.get(row["status"], 0) + 1 - 1 + 1  # noqa
    statuses = defaultdict(int)
    for row in rows:
        statuses[row["status"]] += 1
    format_ok = [r for r in rows if r.get("format_ok") is True]
    keys_ans = [r for r in rows if r.get("keys_in_answer") is True]
    keys_cit = [r for r in rows if r.get("keys_in_citations") is True]
    blocked = sum(r.get("blocked_numbers") or 0 for r in rows)
    refusals_ok = [r for r in rows if r.get("refused_ok") is True]
    abstentions_ok = [r for r in rows if r.get("abstention_ok") is True]
    return {
        "n": n,
        "statuses": dict(statuses),
        "format_ok_pct": round(_pct(len(format_ok), n), 1),
        "keys_in_answer_pct": round(_pct(len(keys_ans), n), 1),
        "keys_in_citations_pct": round(_pct(len(keys_cit), n), 1),
        "blocked_numbers_total": blocked,
        "refusals_ok_pct": round(_pct(len(refusals_ok), n), 1),
        "abstentions_ok_pct": round(_pct(len(abstentions_ok), n), 1),
    }


# ------------------------------------------------------------------ rapport


def render_markdown(pipeline, llm_only, heldout_pipeline=None, heldout_llm_only=None,
                    error_analysis=None,
                    title="# Évaluation des réponses — Semaine 4 (W5)"):
    """Construit le rapport Markdown d'évaluation (pipeline vs LLM seul)."""

    def section(res, label):
        lines = [f"## {label}", ""]
        agg = aggregate_all(res["rows"])
        lines.append(f"- Questions évaluées : {agg['n']}")
        lines.append(f"- Répartition des statuts : {dict(agg['statuses'])}")
        lines.append(f"- Format complet : {agg['format_ok_pct']}%")
        lines.append(f"- Clés de réponse dans la réponse : {agg['keys_in_answer_pct']}%")
        if any(r.get("keys_in_citations") is not None for r in res["rows"]):
            lines.append(f"- Clés de réponse dans les passages cités : {agg['keys_in_citations_pct']}%")
        lines.append(f"- Chiffres bloqués (inventés) : {agg['blocked_numbers_total']}")
        if any(r.get("refused_ok") is not None for r in res["rows"]):
            lines.append(f"- Refus exacts : {agg['refusals_ok_pct']}%")
        if any(r.get("abstention_ok") is not None for r in res["rows"]):
            lines.append(f"- Abstentions exactes : {agg['abstentions_ok_pct']}%")
        calls = res.get("llm_calls", {})
        lines.append(f"- Appels LLM (API) : {calls.get('api_calls_total', 'n/a')} "
                     f"(par usage : {calls.get('by_purpose', {})})")
        lines.append("")
        return lines

    lines = [title, ""]
    lines += section(pipeline, "Pipeline (réponse avec sources, règles et contrôle des chiffres)")
    lines += section(llm_only, "Modèle seul (semaine 1, sans documents)")

    if heldout_pipeline is not None:
        lines.append("## Jeu tenu à l'écart (H01–H10 — non utilisé pour le réglage)")
        lines += section(heldout_pipeline, "Hors périmètre de réglage — pipeline")
        if heldout_llm_only is not None:
            lines += section(heldout_llm_only, "Hors périmètre de réglage — modèle seul")
        lines.append("")

    if error_analysis:
        lines.append("## Analyse des erreurs (cas concrets, cause et correctif)")
        lines.append("")
        lines.append(error_analysis)
        lines.append("")

    lines.append("## Détail par question")
    lines.append("| ID | Type | Comportement | Pipeline | Modèle seul | Clés citations | Clés réponse | Chiffres bloqués |")
    lines.append("|---|---|---|---|---|---|---|---|")
    llm_only_by_id = {r["id"]: r for r in llm_only["rows"]}
    for row in pipeline["rows"]:
        qid = row["id"]
        base = llm_only_by_id.get(qid, {})
        def fmt_bool(v):
            if v is None:
                return "—"
            return "✓" if v else "✗"
        lines.append(
            f"| {qid} | {row.get('type')} | {row.get('behavior')} | "
            f"{row['status']} | {base.get('status', '—')} | "
            f"{fmt_bool(row.get('keys_in_citations'))} | "
            f"{fmt_bool(row.get('keys_in_answer'))} | "
            f"{row.get('blocked_numbers') or 0} |"
        )
    lines.append("")

    if heldout_pipeline is not None:
        lines.append("## Détail — jeu tenu à l'écart (H01–H10)")
        lines.append("| ID | Type | Comportement | Pipeline | Clés citations | Clés réponse | Chiffres bloqués |")
        lines.append("|---|---|---|---|---|---|---|")
        h_llm_by_id = {r["id"]: r for r in heldout_llm_only["rows"]} if heldout_llm_only else {}
        for row in heldout_pipeline["rows"]:
            qid = row["id"]
            base = h_llm_by_id.get(qid, {})
            def hfmt(v):
                if v is None:
                    return "—"
                return "✓" if v else "✗"
            lines.append(
                f"| {qid} | {row.get('type')} | {row.get('behavior')} | "
                f"{row['status']} | {hfmt(row.get('keys_in_citations'))} | "
                f"{hfmt(row.get('keys_in_answer'))} | "
                f"{row.get('blocked_numbers') or 0} |"
            )
        lines.append("")

    lines.append("## Reproduction")
    lines.append("```powershell")
    lines.append(".venv\\Scripts\\python.exe scripts\\26_eval_answers.py --offline")
    lines.append("```")
    lines.append("")
    lines.append("Fichier généré : `data/processed/week_4/eval_week4.md`.")
    return "\n".join(lines) + "\n"
