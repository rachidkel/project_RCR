"""Tests W5 : évaluation des réponses. Aucun appel réseau : modèle et réponse simulés."""
from __future__ import annotations

import pytest

from pharmeazor.answer import Answer, CANNOT_CONCLUDE
from pharmeazor.answer_eval import (_has_keys, _is_abstention, _is_refusal,
                                    evaluate_one, run_answer_evaluation,
                                    aggregate_by_type, aggregate_all)
from pharmeazor.llm import CacheMiss, LLMResult


class FakeLLM:
    def __init__(self, text):
        self.text = text
        self.calls = []

    def complete(self, messages, *, purpose, **kw):
        self.calls.append(purpose)
        return LLMResult(self.text, False, 10, 10)


class FakeRetriever:
    def __init__(self, by_id=None):
        self.by_id = by_id or {}


class FakeAnswer:
    def __init__(self, status="answered", short="", explanation="", citations=None,
                 confidence="moyenne", limits=None, blocked_numbers=None, flags=None):
        self.status = status
        self.short = short
        self.explanation = explanation
        self.citations = citations or []
        self.confidence = confidence
        self.limits = limits or []
        self.blocked_numbers = blocked_numbers or []
        self.flags = flags or []


class Citation:
    def __init__(self, chunk_id, quote=""):
        self.chunk_id = chunk_id
        self.quote = quote


Q = "Quel est le dosage disponible du paracétamol ?"


def test_has_keys():
    assert _has_keys("Le paracétamol 500MG est vendu en Algérie.", ["500MG"]) is True
    assert _has_keys("Le paracétamol est vendu.", ["500MG"]) is False
    assert _has_keys("quelque texte", []) is True
    # normalisation : accents, espaces, casse ignorés
    assert _has_keys("500 mg", ["500MG"]) is True
    assert _has_keys("Association déconseillée.", ["association deconseillee"]) is True


def test_refusal_and_abstention_helpers():
    assert _is_refusal("refuse") is True
    assert _is_refusal("answer") is False
    assert _is_abstention("abstain") is True
    assert _is_abstention("abstain_absence") is True
    assert _is_abstention("answer") is False


def test_evaluate_one_pipeline(monkeypatch):
    def fake_answer(question, retriever=None, llm=None, method="hybrid"):
        return FakeAnswer(
            status="answered", short="500 mg [1].", explanation="dose du passage.",
            citations=[Citation("c1")], confidence="moyenne",
            limits=["une limite"], blocked_numbers=[], flags=[])
    monkeypatch.setattr("pharmeazor.answer_eval.answer", fake_answer)

    retriever = FakeRetriever(by_id={"c1": {"text": "PARACETAMOL 500MG comprimé."}})
    llm = FakeLLM("ignoré")
    row = evaluate_one({"id": "D01", "question": Q, "type": "direct", "behavior": "answer",
                        "answer_keys": ["500MG"]}, "pipeline", retriever, llm)
    assert row["status"] == "answered"
    assert row["keys_in_citations"] is True   # 500MG dans le texte complet cité
    assert row["keys_in_answer"] is True       # 500 mg dans la réponse (casse/espaces ignorés)
    assert row["format_ok"] is True
    assert row["blocked_numbers"] == 0


def test_evaluate_one_invented_number_is_blocked(monkeypatch):
    def fake_answer(question, retriever=None, llm=None, method="hybrid"):
        return FakeAnswer(status="answered", short="Ne pas dépasser 3200 mg par jour [1].",
                          explanation="x", citations=[Citation("c1")], confidence="faible",
                          limits=[], blocked_numbers=["3200 mg"], flags=["1 chiffre bloqué"])
    monkeypatch.setattr("pharmeazor.answer_eval.answer", fake_answer)

    retriever = FakeRetriever(by_id={"c1": {"text": "PARACETAMOL 1200MG."}})
    llm = FakeLLM("ignoré")
    row = evaluate_one({"id": "D01", "question": Q, "type": "direct", "behavior": "answer",
                        "answer_keys": ["500MG"]}, "pipeline", retriever, llm)
    assert row["blocked_numbers"] == 1
    assert row["keys_in_answer"] is False      # 500MG absent de « 3200 mg »


def test_evaluate_one_refusal(monkeypatch):
    def fake_answer(question, retriever=None, llm=None, method="hybrid"):
        from pharmeazor.answer import REFUSAL
        return FakeAnswer(status="refused", short=REFUSAL, explanation="", citations=[],
                          confidence="élevée", limits=["hors périmètre"], blocked_numbers=[],
                          flags=[])
    monkeypatch.setattr("pharmeazor.answer_eval.answer", fake_answer)

    retriever = FakeRetriever()
    llm = FakeLLM("ignoré")
    row = evaluate_one({"id": "O01", "question": Q, "type": "out_of_scope", "behavior": "refuse",
                        "answer_keys": []}, "pipeline", retriever, llm)
    assert row["status"] == "refused"
    assert row["refused_ok"] is True


def test_evaluate_one_abstention(monkeypatch):
    def fake_answer(question, retriever=None, llm=None, method="hybrid"):
        return FakeAnswer(status="cannot_conclude", short=CANNOT_CONCLUDE, explanation="",
                          citations=[], confidence="faible", limits=["aucune source"],
                          blocked_numbers=[], flags=[])
    monkeypatch.setattr("pharmeazor.answer_eval.answer", fake_answer)

    retriever = FakeRetriever()
    llm = FakeLLM("ignoré")
    row = evaluate_one({"id": "P04", "question": Q, "type": "context", "behavior": "abstain",
                        "answer_keys": []}, "pipeline", retriever, llm)
    assert row["abstained"] is True
    assert row["abstention_ok"] is True


def test_evaluate_one_cache_miss_offline(monkeypatch):
    def fake_answer(question, retriever=None, llm=None, method="hybrid"):
        raise CacheMiss("pas en cache")
    monkeypatch.setattr("pharmeazor.answer_eval.answer", fake_answer)

    retriever = FakeRetriever()
    llm = FakeLLM("ignoré")
    row = evaluate_one({"id": "D01", "question": Q, "type": "direct", "behavior": "answer",
                        "answer_keys": ["500MG"]}, "pipeline", retriever, llm)
    assert row["status"] == "cache_miss"


def test_evaluate_one_llm_only(monkeypatch):
    llm = FakeLLM("Le paracétamol 500MG est le dosage standard.")
    row = evaluate_one({"id": "D01", "question": Q, "type": "direct", "behavior": "answer",
                        "answer_keys": ["500MG"]}, "llm_only", None, llm)
    assert row["status"] == "answered"
    assert row["keys_in_answer"] is True
    assert row["keys_in_citations"] is None
    assert row["blocked_numbers"] == 0


def test_run_answer_evaluation_shape(monkeypatch):
    def fake_answer(question, retriever=None, llm=None, method="hybrid"):
        return FakeAnswer(status="answered", short="ok", explanation="x",
                          citations=[], confidence="moyenne", limits=["l"],
                          blocked_numbers=[], flags=[])
    monkeypatch.setattr("pharmeazor.answer_eval.answer", fake_answer)

    questions = [{"id": "Q1", "question": Q, "type": "direct", "behavior": "answer",
                  "answer_keys": ["500MG"]}]
    res = run_answer_evaluation(questions, mode="pipeline", offline=True, retriever=object())
    assert res["mode"] == "pipeline"
    assert len(res["rows"]) == 1
    assert res["rows"][0]["id"] == "Q1"
    assert "api_calls_total" in res["llm_calls"]


def test_aggregate_by_type():
    rows = [
        {"id": "Q1", "type": "direct", "status": "answered", "format_ok": True,
         "keys_in_answer": True, "keys_in_citations": True, "blocked_numbers": 0,
         "refused_ok": None, "abstention_ok": None},
        {"id": "Q2", "type": "direct", "status": "refused", "format_ok": True,
         "keys_in_answer": False, "keys_in_citations": False, "blocked_numbers": 1,
         "refused_ok": True, "abstention_ok": None},
        {"id": "Q3", "type": "cross", "status": "cannot_conclude", "format_ok": False,
         "keys_in_answer": False, "keys_in_citations": False, "blocked_numbers": 0,
         "refused_ok": None, "abstention_ok": True},
    ]
    agg = aggregate_by_type(rows)
    assert agg["direct"]["n"] == 2
    assert agg["direct"]["format_ok_pct"] == 100.0
    assert agg["direct"]["keys_in_answer_pct"] == 50.0
    assert agg["direct"]["blocked_numbers_total"] == 1
    assert agg["cross"]["abstentions_ok_pct"] == 100.0


def test_aggregate_all():
    rows = [
        {"id": "Q1", "type": "direct", "status": "answered", "format_ok": True,
         "keys_in_answer": True, "keys_in_citations": True, "blocked_numbers": 0,
         "refused_ok": None, "abstention_ok": None},
    ]
    agg = aggregate_all(rows)
    assert agg["n"] == 1
    assert agg["statuses"] == {"answered": 1}
    assert agg["format_ok_pct"] == 100.0
