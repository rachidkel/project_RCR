"""Outils déterministes que le LLM peut appeler (W4).

Les outils n'appellent aucun service externe : ils interrogent le graphe,
le corpus local, le vérificateur de nombres et la nomenclature algérienne.
"""
from __future__ import annotations

from typing import Any

from .textnorm import norm

LOOKUP_INTERACTION = {
    "type": "function",
    "function": {
        "name": "lookup_interaction",
        "description": (
            "Recherche dans le graphe et le corpus ANSM l'interaction entre deux DCI. "
            "Renvoie le niveau, la portée et le passage documentaire exact."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "dci_a": {"type": "string", "description": "Première DCI"},
                "dci_b": {"type": "string", "description": "Deuxième DCI"},
            },
            "required": ["dci_a", "dci_b"],
        },
    },
}

CHECK_NUMBERS = {
    "type": "function",
    "function": {
        "name": "check_numbers",
        "description": (
            "Vérifie que les chiffres et posologies d'un texte sont présents dans "
            "les passages documentaires cités."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "passage_ids": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["text", "passage_ids"],
        },
    },
}

FIND_EQUIVALENTS = {
    "type": "function",
    "function": {
        "name": "find_equivalents",
        "description": (
            "Trouve les produits algériens actifs correspondant à une DCI, "
            "avec filtres facultatifs de dosage et de forme."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "dci": {"type": "string"},
                "dosage": {"type": ["string", "null"]},
                "forme": {"type": ["string", "null"]},
            },
            "required": ["dci"],
        },
    },
}

TOOLS = [LOOKUP_INTERACTION, CHECK_NUMBERS, FIND_EQUIVALENTS]


def _records_by_id(retriever) -> dict[str, dict]:
    records = getattr(retriever, "records", None) or []
    by_id = getattr(retriever, "by_id", None) or {}
    if by_id:
        # Retriever.by_id may contain metadata only; prefer full corpus records.
        full = {r.get("chunk_id"): r for r in records if r.get("chunk_id")}
        return {**by_id, **full}
    return {r.get("chunk_id"): r for r in records if r.get("chunk_id")}


def lookup_interaction(dci_a: str, dci_b: str, *, retriever, graph) -> dict:
    """Retourne les preuves du graphe, avec leur chunk_id et leur texte source."""
    if not isinstance(dci_a, str) or not dci_a.strip() or not isinstance(dci_b, str) or not dci_b.strip():
        raise ValueError("dci_a et dci_b doivent être deux chaînes non vides.")
    if graph is None or retriever is None:
        raise ValueError("Le graphe et le retriever sont nécessaires.")

    from .chains import run_chain
    from .query import analyze_query

    question = f"Interaction entre {dci_a} et {dci_b}"
    analysis = analyze_query(question)
    chain = run_chain(question, analysis, retriever, graph)
    evidence = list(getattr(chain, "evidence", []) or [])
    rows = []
    for item in evidence:
        scope = "absence"
        for reason in getattr(item, "why", []) or []:
            if "graph:direct" in reason:
                scope = "direct"
                break
            if "graph:class" in reason:
                scope = "class"
            elif "graph:related_class" in reason and scope == "absence":
                scope = "neighbouring_class"
        # Les RCP récupérés par la chaîne ne sont pas des résultats de l'outil
        # graphe : seules les preuves portant un signal graph:* sont exposées.
        if scope == "absence":
            continue
        rows.append({
            "passage_id": item.chunk_id,
            "text": item.text,
            "level": item.metadata.get("niveau"),
            "scope": scope,
            "source": item.source_name or item.source_id,
        })

    if rows:
        # Garder les preuves directes / de classe avant les preuves indirectes.
        order = {"direct": 0, "class": 1, "neighbouring_class": 2, "absence": 3}
        rows.sort(key=lambda r: (order.get(r["scope"], 3), r["passage_id"]))
        return {"found": True, "dci_a": dci_a, "dci_b": dci_b, "results": rows}

    explanation = graph.explain_absence(dci_a, dci_b)
    return {
        "found": False, "dci_a": dci_a, "dci_b": dci_b,
        "level": None, "passage_id": None, "text": "",
        "scope": "absence", "message": explanation.get("message", ""),
        "results": [],
    }


def check_numbers(text: str, passage_ids: list[str], *, retriever) -> dict:
    if not isinstance(text, str):
        raise ValueError("text doit être une chaîne.")
    if not isinstance(passage_ids, list) or not all(isinstance(x, str) for x in passage_ids):
        raise ValueError("passage_ids doit être une liste de chunk_id.")
    from .numbers import check_numbers as check
    records = _records_by_id(retriever)
    passages = [records[cid].get("text", "") for cid in passage_ids if cid in records]
    result = check(text, passages)
    blocked = [getattr(item, "raw", str(item)) for item in result.blocked]
    return {
        "ok": bool(result.ok), "blocked": blocked,
        "checked_passages": [cid for cid in passage_ids if cid in records],
        "missing_passages": [cid for cid in passage_ids if cid not in records],
    }


def find_equivalents(dci: str, dosage: str | None = None,
                     forme: str | None = None) -> dict:
    if not isinstance(dci, str) or not dci.strip():
        raise ValueError("dci doit être une chaîne non vide.")
    from .chains import find_equivalents as find
    rows = find(dci)
    if dosage:
        wanted = norm(dosage)
        rows = [r for r in rows if wanted in norm(r.get("dosage", ""))]
    if forme:
        wanted = norm(forme)
        rows = [r for r in rows if wanted in norm(r.get("forme", ""))]
    return {"dci": dci, "count": len(rows), "results": rows}


def run_tool(name: str, args: dict, ctx: dict) -> dict:
    """Dispatch sécurisé des trois fonctions autorisées."""
    if not isinstance(args, dict):
        raise ValueError("Les arguments de l'outil doivent être un objet JSON.")
    if name == "lookup_interaction":
        return lookup_interaction(args.get("dci_a"), args.get("dci_b"),
                                  retriever=ctx.get("retriever"), graph=ctx.get("graph"))
    if name == "check_numbers":
        return check_numbers(args.get("text", ""), args.get("passage_ids", []),
                             retriever=ctx.get("retriever"))
    if name == "find_equivalents":
        return find_equivalents(args.get("dci"), args.get("dosage"), args.get("forme"))
    raise ValueError(f"Outil inconnu : {name}")
