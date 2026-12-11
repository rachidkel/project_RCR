"""Démo de l'interface : les 4 questions doivent répondre depuis le cache.

Aucun réseau, aucune clé : ``LLMClient(offline=True)`` et méthode ``bm25``.
Le test est ignoré si l'index BM25 n'a pas été construit.
"""
from __future__ import annotations

import pytest

from app.demo_questions import DEMO_KEYS, DEMO_QUESTIONS
from pharmeazor.answer import answer
from pharmeazor.config import INDEX_DIR
from pharmeazor.llm import CacheMiss, LLMClient
from pharmeazor.retrieval import Retriever
from pharmeazor.trace import build_trace

HAS_BM25 = (INDEX_DIR / "bm25").exists() and (INDEX_DIR / "bm25_chunk_ids.json").exists()
pytestmark = pytest.mark.skipif(
    not HAS_BM25,
    reason="index BM25 absent (scripts/08_build_index.py --bm25-only)",
)

CASES = [
    ("q3", "answered"),
    ("ordonnance", "answered"),
    ("dosage", "answered"),
    ("refus", "refused"),
]


@pytest.fixture(scope="module")
def retriever():
    return Retriever(load_dense=False)


@pytest.mark.parametrize("key,expected_status", CASES)
def test_demo_question_offline(key, expected_status, retriever):
    llm = LLMClient(offline=True)
    try:
        ans = answer(
            DEMO_QUESTIONS[DEMO_KEYS[key]],
            retriever=retriever,
            llm=llm,
            method="bm25",
        )
    except CacheMiss as exc:  # pragma: no cover - message utile si le cache change
        pytest.fail(f"CacheMiss sur la démo {key} : {exc}")

    assert ans.status == expected_status
    assert llm.call_stats()["this_session"]["calls"] == 0

    tr = build_trace(ans, llm=llm, retriever=retriever)
    assert tr["route"] in ("chain", "search", "refused")

    if key in ("q3", "ordonnance"):
        assert any(tr["graph"][name] for name in ("direct", "class", "related", "absence"))
    if key == "ordonnance":
        assert tr["rules"]["max_level"] == "Précaution d'emploi"
    if key == "q3":
        assert tr["rules"]["max_level"] is None
        assert any(
            item.get("pair") == "Amlodipine + Ibuprofène"
            for item in tr["graph"]["absence"]
        )
