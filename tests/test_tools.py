"""Tests W4 : outils locaux et appels de fonctions Groq, sans réseau."""
import json
from types import SimpleNamespace

import pytest

from pharmeazor import tools
from pharmeazor.llm import LLMClient


class FakeRetriever:
    def __init__(self, records):
        self.records = records
        self.by_id = {r["chunk_id"]: r for r in records}


def test_check_numbers_uses_only_requested_passages():
    retriever = FakeRetriever([
        {"chunk_id": "p1", "text": "Dose maximale : 500 mg."},
        {"chunk_id": "p2", "text": "Dose maximale : 900 mg."},
    ])
    result = tools.check_numbers("La dose est 500 mg.", ["p1"], retriever=retriever)
    assert result["ok"] is True
    assert result["checked_passages"] == ["p1"]


def test_check_numbers_blocks_an_unjustified_number():
    retriever = FakeRetriever([{"chunk_id": "p1", "text": "Dose : 500 mg."}])
    result = tools.check_numbers("La dose est 900 mg.", ["p1"], retriever=retriever)
    assert result["ok"] is False
    assert result["blocked"] == ["900 mg"]


def test_check_numbers_reports_unknown_passage_ids():
    retriever = FakeRetriever([])
    result = tools.check_numbers("Dose 500 mg", ["missing"], retriever=retriever)
    assert result["missing_passages"] == ["missing"]
    assert result["ok"] is False


def test_find_equivalents_applies_dosage_and_form_filters(monkeypatch):
    rows = [
        {"forme": "COMPRIME", "dosage": "500 mg", "marques": ["A"]},
        {"forme": "SIROP", "dosage": "250 mg/5 ml", "marques": ["B"]},
    ]
    monkeypatch.setattr("pharmeazor.chains.find_equivalents", lambda dci: rows)
    result = tools.find_equivalents("PARACETAMOL", dosage="500", forme="comprime")
    assert result["count"] == 1
    assert result["results"][0]["marques"] == ["A"]


def test_lookup_interaction_returns_passage_and_scope(monkeypatch):
    evidence = SimpleNamespace(
        chunk_id="thesaurus:tramadol:580:4",
        text="TRAMADOL + FLUOXETINE — Association déconseillée.",
        metadata={"niveau": "Association déconseillée"},
        source_name="ANSM",
        source_id="S_ANSM_THESAURUS",
        why=["graph:direct"],
    )
    fake_chain = SimpleNamespace(evidence=[evidence])
    monkeypatch.setattr("pharmeazor.chains.run_chain", lambda *a: fake_chain)
    monkeypatch.setattr("pharmeazor.query.analyze_query", lambda q: object())
    result = tools.lookup_interaction("fluoxétine", "tramadol",
                                      retriever=FakeRetriever([]), graph=object())
    assert result["found"] is True
    assert result["results"][0]["passage_id"] == "thesaurus:tramadol:580:4"
    assert result["results"][0]["scope"] == "direct"
    assert result["results"][0]["level"] == "Association déconseillée"


def test_unknown_tool_is_rejected():
    with pytest.raises(ValueError, match="Outil inconnu"):
        tools.run_tool("delete_everything", {}, {})


def test_llm_sends_tool_schemas_and_caches_tool_calls(tmp_path):
    calls = []

    def transport(payload, api_key, timeout):
        calls.append(payload)
        return 200, {}, {
            "choices": [{
                "message": {
                    "content": "",
                    "tool_calls": [{
                        "id": "call_1", "type": "function",
                        "function": {"name": "lookup_interaction",
                                     "arguments": json.dumps({"dci_a": "A", "dci_b": "B"})}
                    }]
                },
                "finish_reason": "tool_calls"
            }],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2}
        }

    schemas = [{"type": "function", "function": {"name": "lookup_interaction"}}]
    client = LLMClient(cache_path=tmp_path / "cache.jsonl", api_key="test",
                       transport=transport, sleep=lambda _: None)
    first = client.complete([{"role": "user", "content": "test"}],
                            purpose="tools", tools=schemas)
    second = client.complete([{"role": "user", "content": "test"}],
                             purpose="tools", tools=schemas)
    assert calls[0]["tools"] == schemas
    assert first.tool_calls[0]["id"] == "call_1"
    assert second.cached is True and second.tool_calls == first.tool_calls
    assert len(calls) == 1


def test_tool_schemas_are_part_of_cache_key(tmp_path):
    calls = []
    def transport(payload, api_key, timeout):
        calls.append(payload)
        return 200, {}, {"choices": [{"message": {"content": "ok"},
                                      "finish_reason": "stop"}]}
    client = LLMClient(cache_path=tmp_path / "cache.jsonl", api_key="test",
                       transport=transport, sleep=lambda _: None)
    msg = [{"role": "user", "content": "same"}]
    client.complete(msg, purpose="tools", tools=[{"name": "tool_a"}])
    client.complete(msg, purpose="tools", tools=[{"name": "tool_b"}])
    assert len(calls) == 2


def test_answer_use_tools_adds_tool_passage_and_records_trace(monkeypatch):
    from pharmeazor import answer as answer_module
    from pharmeazor.answer import _fallback_check_numbers, _fallback_rules, _fallback_source_info
    from pharmeazor.llm import LLMResult

    original = {
        "chunk_id": "initial:1", "source_id": "S_ANSM_THESAURUS",
        "source_name": "ANSM", "authority_rank": 3,
        "text": "Passage initial sans niveau.", "metadata": {}, "signals": [],
    }
    tool_record = {
        "chunk_id": "tool:fluoxetine-tramadol", "source_id": "S_ANSM_THESAURUS",
        "source_name": "ANSM", "authority_rank": 3,
        "text": "FLUOXETINE + TRAMADOL — Association déconseillée.",
        "metadata": {"niveau": "Association déconseillée"},
    }

    class Retriever:
        records = [original, tool_record]
        by_id = {r["chunk_id"]: r for r in records}
        def search(self, *args, **kwargs):
            return [original], {"variants": [], "graph": {"absence": [], "pairs": []}}

    class FakeLLM:
        def __init__(self):
            self.n = 0
        def complete(self, messages, *, purpose, **kwargs):
            self.n += 1
            if self.n == 1:
                return LLMResult("", False, 1, 1, False, [{
                    "id": "call_lookup", "type": "function",
                    "function": {"name": "lookup_interaction",
                                 "arguments": json.dumps({"dci_a": "fluoxétine",
                                                          "dci_b": "tramadol"})}
                }])
            return LLMResult(json.dumps({
                "peut_conclure": True,
                "reponse_courte": [{"texte": "Association déconseillée.", "citations": [1]}],
                "explication": [{"texte": "Le passage documente cette association.", "citations": [1]}],
                "confiance": "élevée", "limites": []
            }, ensure_ascii=False), False, 1, 1)

    monkeypatch.setattr("pharmeazor.tools.run_tool", lambda name, args, ctx: {
        "found": True, "results": [{
            "passage_id": "tool:fluoxetine-tramadol",
            "text": tool_record["text"], "level": "Association déconseillée",
            "scope": "direct", "source": "ANSM"
        }]
    })
    components = {
        "chain": None, "rules": _fallback_rules,
        "numbers": _fallback_check_numbers, "source_info": _fallback_source_info,
    }
    result = answer_module.answer(
        "Peut-on associer la fluoxétine et le tramadol ?",
        retriever=Retriever(), graph=object(), llm=FakeLLM(),
        components=components, use_tools=True,
    )
    assert result.status == "answered"
    assert result.citations[0].chunk_id == "tool:fluoxetine-tramadol"
    assert result.trace["route"] == "tools"
    assert result.trace["tools"][0]["name"] == "lookup_interaction"
