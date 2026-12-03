

from __future__ import annotations

import csv
from pathlib import Path

import pytest

import pharmeazor.chains as chains
from pharmeazor.answer import severity
from pharmeazor.chains import (
    ABSENCE_WORDING,
    ChainResult,
    find_equivalents,
    run_chain,
    split_combinations,
)
from pharmeazor.graph import KnowledgeGraph
from pharmeazor.query import Entity, QueryAnalysis


class FakeRetriever:
 

    def __init__(self, records):
        self.records = records
        self.by_id = {record["chunk_id"]: record for record in records}


def thesaurus_record(chunk_id, substance, target, level, text=None):
    return {
        "chunk_id": chunk_id,
        "doc_id": chunk_id.rsplit(":", 1)[0],
        "source_id": "S_ANSM_THESAURUS",
        "source_name": "ANSM Thésaurus",
        "authority_rank": 3,
        "lang": "fr",
        "text": text or f"{substance} + {target} — {level} — texte de test.",
        "metadata": {
            "substance": substance,
            "cible": target,
            "niveau": level,
            "voir_aussi": "",
            "membres": "",
        },
    }


def anpp_record(chunk_id, dci, section, product="SPECIALITE 5 mg, comprimé", text=None):
    return {
        "chunk_id": chunk_id,
        "doc_id": chunk_id.rsplit(":", 1)[0],
        "source_id": "S_ANPP_RCP",
        "source_name": "ANPP RCP",
        "authority_rank": 1,
        "lang": "fr",
        "text": text or f"RCP {product} — section {section} — texte de test.",
        "metadata": {
            "product": product,
            "dci": dci,
            "section": section,
            "section_title": "Test",
            "url": "https://example.test/rcp.pdf",
            "collected_at": "2026-11-21T00:00:00",
        },
    }


def registry_record(chunk_id, dci, source_id="S_MIPH_NOMENCLATURE"):
    return {
        "chunk_id": chunk_id,
        "doc_id": chunk_id,
        "source_id": source_id,
        "source_name": "Nomenclature",
        "authority_rank": 2,
        "lang": "fr",
        "text": f"{dci} — fiche de test.",
        "metadata": {"dci": dci, "marques": ["MARQUE TEST"], "formes": ["COMPRIME"],
                     "dosages": ["5MG"], "statuts": ["actif"]},
    }


def make_analysis(*entities):
    return QueryAnalysis(
        raw="question de test",
        normalized="question de test",
        entities=list(entities),
        intent="interaction",
        expanded_terms=[],
        out_of_scope=False,
    )


def drug(term, dci, classes=()):
    return Entity(term=term, dci=dci, classes=list(classes))


def simple_graph(*drugs, interactions=()):
    graph = KnowledgeGraph()
    for dci, classes in drugs:
        graph.add_dci(dci, classes=list(classes))
    for interaction in interactions:
        graph.add_interaction(**interaction)
    return graph


@pytest.fixture(autouse=True)
def empty_nomenclature(tmp_path, monkeypatch):
    

    directory = tmp_path / "nomenclature"
    directory.mkdir()
    monkeypatch.setattr(chains, "NOMENCLATURE_DIR", directory)


def step(result: ChainResult, name: str):
    return next(item for item in result.steps if item.name == name)


def test_split_combination_products_into_simple_dcis():
    component = Entity(
        term="amoxicilline + acide clavulanique",
        dci="AMOXICILLINE + ACIDE CLAVULANIQUE",
    )
    parts = split_combinations([component])

    assert [item.entity.dci for item in parts] == ["AMOXICILLINE", "ACIDE CLAVULANIQUE"]
    assert {item.origin for item in parts} == {0}
    assert all(item.parent == "AMOXICILLINE + ACIDE CLAVULANIQUE" for item in parts)


def test_pair_enumeration_for_four_drugs():
    graph = simple_graph(
        ("RAMIPRIL", []),
        ("IBUPROFENE", []),
        ("AMOXICILLINE", []),
        ("PARACETAMOL", []),
    )
    analysis = make_analysis(
        drug("ramipril", "RAMIPRIL"),
        drug("ibuprofène", "IBUPROFENE"),
        drug("amoxicilline", "AMOXICILLINE"),
        drug("paracétamol", "PARACETAMOL"),
    )
    result = run_chain("question", analysis, FakeRetriever([]), graph)
    pairs = step(result, "pairs")

    assert pairs.outputs["checked"] == 6
    assert pairs.outputs["pairs_expected"] == 6
    assert len(pairs.outputs["pairs"]) == 6
    assert pairs.outputs["skipped_same_product"] == 0


def test_most_severe_level_wins_within_the_winning_scope():
    graph = simple_graph(
        ("RAMIPRIL", []),
        ("IBUPROFENE", []),
        interactions=[
            {
                "interaction_id": "I_PRECAUTION",
                "label": "RAMIPRIL - IBUPROFENE",
                "substances": ["RAMIPRIL", "IBUPROFENE"],
                "level": "Précaution d'emploi",
            },
            {
                "interaction_id": "I_CONTRE",
                "label": "RAMIPRIL - IBUPROFENE",
                "substances": ["RAMIPRIL", "IBUPROFENE"],
                "level": "Contre-indication",
            },
        ],
    )
    records = [
        thesaurus_record("thesaurus:ramipril:0:0", "RAMIPRIL", "IBUPROFENE",
                         "Précaution d'emploi"),
        thesaurus_record("thesaurus:ramipril:0:1", "RAMIPRIL", "IBUPROFENE",
                         "Contre-indication"),
    ]
    result = run_chain(
        "question",
        make_analysis(drug("ramipril", "RAMIPRIL"), drug("ibuprofène", "IBUPROFENE")),
        FakeRetriever(records),
        graph,
    )
    levels = step(result, "levels")

    assert result.max_level == "Contre-indication"
    assert levels.outputs["levels"][0]["level"] == "Contre-indication"
    assert levels.outputs["max_level_scope"] == "direct"


def test_direct_entry_beats_softer_class_entry():
    graph = simple_graph(
        ("FLUOXETINE", ["INHIBITEURS SELECTIFS DE LA RECAPTURE DE LA SEROTONINE"]),
        ("TRAMADOL", ["MEDICAMENTS MIXTES ADRENERGIQUES-SEROTONINERGIQUES"]),
        interactions=[
            {
                "interaction_id": "I_DIRECT",
                "label": "FLUOXETINE - TRAMADOL",
                "substances": ["FLUOXETINE", "TRAMADOL"],
                "level": "Association déconseillée",
            },
            {
                "interaction_id": "I_CLASSE",
                "label": "INHIBITEURS SELECTIFS DE LA RECAPTURE DE LA SEROTONINE - TRAMADOL",
                "classes": ["INHIBITEURS SELECTIFS DE LA RECAPTURE DE LA SEROTONINE"],
                "substances": ["TRAMADOL"],
                "level": "A prendre en compte",
            },
        ],
    )
    records = [
        thesaurus_record("thesaurus:fluoxetine:0:0", "FLUOXETINE", "TRAMADOL",
                         "Association déconseillée"),
        thesaurus_record("thesaurus:isrs:0:0",
                         "INHIBITEURS SELECTIFS DE LA RECAPTURE DE LA SEROTONINE",
                         "TRAMADOL", "A prendre en compte"),
    ]
    result = run_chain(
        "question",
        make_analysis(drug("fluoxétine", "FLUOXETINE"), drug("tramadol", "TRAMADOL")),
        FakeRetriever(records),
        graph,
    )
    pairs = step(result, "pairs").outputs["pairs"]

    assert pairs[0]["scope"] == "direct"
    assert pairs[0]["entries"][0]["level"] == "Association déconseillée"
    assert any(hit["level"] == "A prendre en compte" for hit in pairs[0]["ignored_entries"])
    assert result.max_level == "Association déconseillée"


def test_absence_is_reported_never_as_no_risk():
    graph = simple_graph(("RAMIPRIL", []), ("PARACETAMOL", []))
    result = run_chain(
        "question",
        make_analysis(drug("ramipril", "RAMIPRIL"), drug("paracétamol", "PARACETAMOL")),
        FakeRetriever([]),
        graph,
    )
    absences = step(result, "absences")

    assert result.max_level is None
    assert result.absences == ["ramipril + paracétamol"]
    assert absences.outputs["absences"][0]["relation_found"] is False
    assert ABSENCE_WORDING in absences.outputs["absences"][0]["message"]
    assert "ne signifie pas absence de risque" in absences.outputs["absences"][0]["message"]
    assert "aucun risque" not in " ".join(result.absences).lower()