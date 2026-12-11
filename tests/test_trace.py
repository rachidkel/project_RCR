"""Tests W2 : contrat unifié de trace et utilitaires d'affichage."""
from __future__ import annotations

from dataclasses import dataclass, field

from pharmeazor.answer import Answer, Citation
from pharmeazor.trace import (
    build_trace, citation_numbers, dedupe_limits, group_flags,
    linkify_citations,
)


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
    "conflicts", "numbers", "verification", "tools", "versions", "llm",
}


def _citation(n: int, chunk_id: str) -> Citation:
    return Citation(
        n=n,
        chunk_id=chunk_id,
        source_name="ANSM Thésaurus",
        authority_rank=3,
        collected_at="2026-11-10",
        edition="septembre 2023",
        quote="Extrait…",
    )


def _answer_with_chain(steps: list[dict], **kwargs) -> Answer:
    return Answer(
        question=kwargs.pop("question", "Amlodipine + Ibuprofène"),
        status=kwargs.pop("status", "answered"),
        short=kwargs.pop("short", "Réponse."),
        explanation=kwargs.pop("explanation", ""),
        citations=kwargs.pop("citations", []),
        confidence=kwargs.pop("confidence", "faible"),
        limits=kwargs.pop("limits", []),
        flags=kwargs.pop("flags", []),
        trace={"chain": steps, **kwargs.pop("trace", {})},
    )


def test_linkify_citations_multi_numbers_and_ranges():
    text = "Voir [1, 5], [1-3], [8] et [chiffre bloqué]."
    rendered = linkify_citations(text, {1, 2, 3, 5})

    assert citation_numbers(text) == [1, 2, 3, 5, 8]
    assert rendered.count('href="#source-1"') == 2
    assert 'href="#source-2"' in rendered
    assert 'href="#source-3"' in rendered
    assert 'href="#source-5"' in rendered
    assert 'href="#source-8"' not in rendered
    assert "[chiffre bloqué]" in rendered
    assert "color:#b00020" in rendered


def test_linkify_adjacent_groups():
    rendered = linkify_citations("Voir [1]-[3].", {1, 3})
    assert 'href="#source-1"' in rendered
    assert 'href="#source-3"' in rendered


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
    assert tr["versions"] == []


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


def test_build_trace_graph_from_chain_steps():
    steps = [
        {
            "name": "pairs",
            "inputs": {},
            "outputs": {
                "pairs": [
                    {
                        "pair": "ramipril + ibuprofène",
                        "scope": "class",
                        "entries": [{
                            "label": "AINS - IEC", "level": "Précaution d'emploi",
                            "scope": "class", "chunk_ids": ["c1"],
                        }],
                        "ignored_entries": [],
                    },
                    {
                        "pair": "amlodipine + ibuprofène",
                        "scope": "related_class",
                        "entries": [{
                            "label": "ARAII - AINS", "level": "Précaution d'emploi",
                            "scope": "related_class", "chunk_ids": ["c2"],
                        }],
                    },
                    {
                        "pair": "ramipril + amoxicilline",
                        "scope": "absence",
                        "entries": [],
                    },
                ],
            },
            "evidence_ids": ["c1", "c2"],
        },
        {
            "name": "levels",
            "inputs": {},
            "outputs": {
                "levels": [
                    {"pair": "ramipril + ibuprofène", "level": "Précaution d'emploi",
                     "scope": "class", "related_class_level": None},
                    {"pair": "amlodipine + ibuprofène", "level": None,
                     "scope": "related_class", "related_class_level": "Précaution d'emploi"},
                ],
                "max_level": "Précaution d'emploi",
                "related_class_max_level": "Précaution d'emploi",
            },
            "evidence_ids": [],
        },
        {
            "name": "absences",
            "inputs": {},
            "outputs": {
                "absences": [
                    {
                        "pair": "amlodipine + ibuprofène",
                        "message": "Aucune entrée spécifique…",
                        "graph_message": "",
                        "missing": [],
                        "no_passage": False,
                        "related_entries": [{
                            "label": "DIURÉTIQUES",
                            "via": "ANTIHYPERTENSEURS SAUF ALPHA-BLOQUANTS",
                        }],
                    },
                    {
                        "pair": "ramipril + amoxicilline",
                        "message": "Aucune entrée spécifique…",
                        "graph_message": "",
                        "missing": [],
                        "no_passage": False,
                        "related_entries": [],
                    },
                ],
            },
            "evidence_ids": [],
        },
    ]
    ans = _answer_with_chain(steps)
    tr = build_trace(ans)
    assert tr["route"] == "chain"
    assert tr["graph"]["class"][0]["chunk_ids"] == ["c1"]
    assert any(
        item.get("via") == "ANTIHYPERTENSEURS SAUF ALPHA-BLOQUANTS"
        and item.get("class") == "DIURÉTIQUES"
        for item in tr["graph"]["related"]
    )
    assert any(item["pair"] == "ramipril + amoxicilline" for item in tr["graph"]["absence"])
    assert tr["rules"]["max_level"] == "Précaution d'emploi"


def test_related_class_level_never_becomes_max_level():
    steps = [{
        "name": "levels",
        "inputs": {},
        "outputs": {
            "levels": [],
            "max_level": None,
            "related_class_max_level": "Association déconseillée",
        },
        "evidence_ids": [],
    }]
    ans = _answer_with_chain(
        steps,
        short="Aucune entrée directe. Niveau retenu (le plus grave dans les sources citées) : Précaution d'emploi.",
    )
    tr = build_trace(ans)
    assert tr["rules"]["max_level"] == "Précaution d'emploi"
    assert tr["rules"]["related_max_level"] == "Association déconseillée"

    ans_no_sentence = _answer_with_chain(steps, short="Aucune entrée directe.")
    tr_no_sentence = build_trace(ans_no_sentence)
    assert tr_no_sentence["rules"]["max_level"] is None
    assert tr_no_sentence["rules"]["related_max_level"] == "Association déconseillée"


def test_why_rebuilt_from_flags():
    ans = Answer(
        question="AINS + IEC ?",
        status="answered",
        short="Précaution [1].",
        explanation="",
        citations=[_citation(1, "c1")],
        confidence="faible",
        limits=[],
        flags=["[1] preuve indirecte : interaction de classe voisine"],
        trace={"passages": ["c1"]},
    )
    tr = build_trace(ans, retriever=_FakeRetriever({"c1": {"source_id": "S", "authority_rank": 3}}))
    assert any("preuve indirecte" in reason for reason in tr["passages"][0]["why"])


def test_dedupe_limits_display_keeps_sans_risque():
    limits = [
        "L’absence d’entrée directe ne garantit pas que l’association est sans risque.",
        "l absence d entree directe ne garantit pas que l association est sans risque",
        "Autre limite.",
        "Autre limite",
    ]
    out = dedupe_limits(limits)
    assert len(out) == 2
    assert any("sans risque" in limit for limit in out)


def test_group_flags():
    groups = group_flags([
        "[1] preuve indirecte : interaction de classe voisine",
        "[1] RCP d'une forme topique : ne pas transposer",
        "phrase retirée (non étayée) : « … » — raison",
        "1 chiffre(s) absent(s) des passages cités, bloqué(s)",
        "niveau d'interaction ajouté par les règles",
    ])
    assert len(groups["Preuves indirectes"]) == 1
    assert len(groups["Sources faibles ou forme topique"]) == 1
    assert len(groups["Phrases retirées"]) == 1
    assert len(groups["Chiffres bloqués"]) == 1
    assert len(groups["Autres contrôles"]) == 1
