"""W2 : contrat unifié de trace pour l'interface web et l'audit.

Transforme ``Answer`` (et son ``Answer.trace``) en un dictionnaire normalisé
contenant la route empruntée, les passages sélectionnés, les relations du
graphe, les étapes de chaîne, les règles/drapeaux, les conflits, les chiffres
bloqués, la vérification phrase par phrase, les appels d'outils et les stats LLM.

Exemple :
    from pharmeazor.answer import answer
    from pharmeazor.trace import build_trace

    ans = answer("Peut-on associer l'ibuprofène et le ramipril ?", ...)
    trace = build_trace(ans, llm=llm, retriever=retriever)
"""
from __future__ import annotations

from typing import Any


def _as_dict(obj: Any) -> dict:
    if isinstance(obj, dict):
        return obj
    return {k: getattr(obj, k) for k in dir(obj)
            if not k.startswith("_") and not callable(getattr(obj, k))}


def _normalize_passages(ans: Any, raw_trace: dict, by_id: dict) -> list[dict]:
    cit_by_id = {c.chunk_id: c for c in getattr(ans, "citations", [])}
    cit_num = {c.chunk_id: c.n for c in getattr(ans, "citations", [])}
    passages: list[dict] = []
    for idx, item in enumerate(raw_trace.get("passages", []), start=1):
        if isinstance(item, dict):
            cid = item.get("chunk_id", "")
            rec = by_id.get(cid, {})
            cit = cit_by_id.get(cid)
            passages.append({
                "n": item.get("n") or cit_num.get(cid, idx),
                "chunk_id": cid,
                "source_id": item.get("source_id") or rec.get("source_id", ""),
                "rank": item.get("rank") or rec.get("authority_rank") or getattr(cit, "authority_rank", None),
                "why": list(item.get("why", [])),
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
                "why": [],
            })
    if not passages and getattr(ans, "citations", None):
        for cit in ans.citations:
            rec = by_id.get(cit.chunk_id, {})
            passages.append({
                "n": cit.n,
                "chunk_id": cit.chunk_id,
                "source_id": rec.get("source_id", cit.source_name),
                "rank": cit.authority_rank,
                "why": [],
            })
    return passages


def _normalize_chain(raw_trace: dict) -> list[dict]:
    steps = raw_trace.get("chain") or []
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


def _normalize_graph(raw_trace: dict) -> dict:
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


def _normalize_conflicts(raw_trace: dict) -> list[dict]:
    out = []
    for c in raw_trace.get("conflicts", []):
        d = _as_dict(c)
        out.append({
            "field": d.get("field", ""),
            "value_kept": d.get("value_kept", d.get("value_a", "")),
            "source_kept": d.get("source_kept", d.get("source_a", "")),
            "date_kept": d.get("date_kept", d.get("date_a", "")),
            "value_other": d.get("value_other", d.get("value_b", "")),
            "source_other": d.get("source_other", d.get("source_b", "")),
            "date_other": d.get("date_other", d.get("date_b", "")),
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


def _detect_route(ans: Any, raw_trace: dict) -> str:
    if raw_trace.get("route") in ("refused", "search", "chain", "tools"):
        return raw_trace["route"]
    if getattr(ans, "status", "") == "refused":
        return "refused"
    if raw_trace.get("tools"):
        return "tools"
    if raw_trace.get("chain"):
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


def build_trace(ans: Any, llm: Any = None, retriever: Any = None) -> dict:
    """Construit la trace normalisée W2 depuis un objet ``Answer``."""
    raw_trace = dict(getattr(ans, "trace", None) or {})
    by_id = getattr(retriever, "by_id", {}) if retriever is not None else {}

    rules_raw = raw_trace.get("rules") or {}
    flags = list(rules_raw.get("flags", getattr(ans, "flags", []) or []))
    max_level = rules_raw.get("max_level", raw_trace.get("max_level"))

    ver_raw = getattr(ans, "verification", None) or raw_trace.get("verification") or {}
    verification = {
        "rate": ver_raw.get("rate"),
        "removed": list(ver_raw.get("removed", [])),
    }

    numbers_raw = raw_trace.get("numbers") or {}
    blocked = list(numbers_raw.get("blocked", getattr(ans, "blocked_numbers", []) or []))

    return {
        "route": _detect_route(ans, raw_trace),
        "passages": _normalize_passages(ans, raw_trace, by_id),
        "graph": _normalize_graph(raw_trace),
        "chain": _normalize_chain(raw_trace),
        "rules": {"flags": flags, "max_level": max_level},
        "conflicts": _normalize_conflicts(raw_trace),
        "numbers": {"blocked": blocked},
        "verification": verification,
        "tools": _normalize_tools(raw_trace),
        "llm": _llm_counts(raw_trace, llm),
    }
