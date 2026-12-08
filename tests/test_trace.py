"""Tests W2 : contrat unifié de trace (src/pharmeazor/trace.py)."""
from __future__ import annotations

from dataclasses import dataclass, field

from pharmeazor.answer import Answer, Citation
from pharmeazor.trace import build_trace


@dataclass
class _FakeStep:
    name: str
    inputs: dict = field(default_factory=dict)
    outputs: dict = field(default_factory=dict)
    evidence_ids: list[str] = field(default_factory=list)


class _FakeLLM:
    def __init__(self, calls: int, cached: int):
        self._calls = calls
        self._cached = cached

    def call_stats(self) -> dict:
        return {"this_session": {"calls": self._calls, "cached": self._cached}}


class _FakeRetriever:
    def __init__(self, by_id: dict):
        self.by_id = by_id


EXPECTED_KEYS = {
    "route", "passages", "graph", "chain", "rules",
    "conflicts", "numbers", "verification", "tools", "llm",
}


def test_build_trace_refused():
    ans = Answer(
        question="Quel médicament prendre ?",
        status="refused",
        short="Refus.",
        explanation="",
        citations=[],
        confidence="élevée",
        limits=["Hors périmètre"],
        trace={"intent": "out_of_scope", "entities": []},
    )
    tr = build_trace(ans, llm=_FakeLLM(0, 0))
    assert set(tr.keys()) == EXPECTED_KEYS
    assert tr["route"] == "refused"
    assert tr["passages"] == []
    assert tr["llm"] == {"calls": 0, "cached": 0}


def test_build_trace_search_with_graph_and_numbers():
    cit = Citation(
        n=1,
        chunk_id="thesaurus:ains:56:13",
        source_name="ANSM Thésaurus",
        authority_rank=3,
        collected_at="2026-11-10",
        edition="septembre 2023",
        quote="AINS + IEC...",
    )
    ans = Answer(
        question="AINS + IEC ?",
        status="answered",
        short="Précaution d'emploi [1].",
        explanation="Surveiller la fonction rénale [1].",
        citations=[cit],
        confidence="faible",
        limits=[],
        blocked_numbers=["4 g/j"],
        flags=["1 chiffre(s) absent(s) des passages cités, bloqué(s)"],
        trace={
            "passages": ["thesaurus:ains:56:13"],
            "retrieval": {
                "variants": ["ains iec"],
                "graph": {
                    "direct": [],
                    "class": ["thesaurus:ains:56:13"],
                    "related": [{"via": "ANTIHYPERTENSEURS", "class": "IEC"}],
                    "absence": ["Amlodipine + Ibuprofène"],
                },
            },
        },
    )
    retriever = _FakeRetriever({
        "thesaurus:ains:56:13": {"source_id": "S_ANSM_THESAURUS", "authority_rank": 3, "text": "..."}
    })
    tr = build_trace(ans, llm=_FakeLLM(0, 1), retriever=retriever)
    assert tr["route"] == "search"
    assert tr["passages"][0]["source_id"] == "S_ANSM_THESAURUS"
    assert tr["passages"][0]["rank"] == 3
    assert tr["graph"]["class"] == ["thesaurus:ains:56:13"]
    assert tr["graph"]["related"] == [{"via": "ANTIHYPERTENSEURS", "class": "IEC"}]
    assert tr["graph"]["absence"] == ["Amlodipine + Ibuprofène"]
    assert tr["numbers"]["blocked"] == ["4 g/j"]
    assert tr["rules"]["flags"] == ["1 chiffre(s) absent(s) des passages cités, bloqué(s)"]
    assert tr["llm"] == {"calls": 0, "cached": 1}


def test_build_trace_chain_conflicts_verification_tools():
    ans = Answer(
        question="Ramipril + Ibuprofène",
        status="answered",
        short="Précaution [1].",
        explanation="Détails.",
        citations=[],
        confidence="moyenne",
        limits=[],
        trace={
            "chain": [_FakeStep(name="entities", outputs={"count": 2}, evidence_ids=["c1"])],
            "rules": {"flags": ["topical"], "max_level": "Précaution d'emploi"},
            "conflicts": [{
                "field": "statut",
                "value_kept": "ENREGISTRE", "source_kept": "MIPH", "date_kept": "2026-08",
                "value_other": "RETIRE", "source_other": "DZ 2018", "date_other": "2018",
            }],
            "tools": [{"name": "lookup_interaction", "args": {"dci_a": "RAMIPRIL", "dci_b": "IBUPROFENE"}, "result": {"level": "Précaution d'emploi"}}],
        },
    )
    # Simulate W1 attributes
    ans.verification = {"rate": 1.0, "removed": []}
    tr = build_trace(ans)
    assert tr["route"] == "tools"
    assert tr["chain"][0]["name"] == "entities"
    assert tr["chain"][0]["evidence_ids"] == ["c1"]
    assert tr["rules"]["max_level"] == "Précaution d'emploi"
    assert len(tr["conflicts"]) == 1
    assert tr["conflicts"][0]["value_kept"] == "ENREGISTRE"
    assert tr["verification"] == {"rate": 1.0, "removed": []}
    assert tr["tools"][0]["name"] == "lookup_interaction"
