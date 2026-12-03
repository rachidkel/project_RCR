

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




def test_related_class_evidence_is_labelled_and_never_sets_level():
    graph = simple_graph(
        ("AMLODIPINE", ["ANTIHYPERTENSEURS"]),
        ("HYDROCHLOROTHIAZIDE", ["ANTIHYPERTENSEURS", "DIURETIQUES"]),
        ("IBUPROFENE", ["ANTI-INFLAMMATOIRES NON STEROIDIENS"]),
        interactions=[
            {
                "interaction_id": "I_AINS_DIURETIQUES",
                "label": "ANTI-INFLAMMATOIRES NON STEROIDIENS - DIURETIQUES",
                "classes": ["ANTI-INFLAMMATOIRES NON STEROIDIENS", "DIURETIQUES"],
                "level": "Précaution d'emploi",
            },
        ],
    )
    records = [
        thesaurus_record("thesaurus:ains:0:0", "ANTI-INFLAMMATOIRES NON STEROIDIENS",
                         "DIURETIQUES", "Précaution d'emploi"),
    ]
    result = run_chain(
        "question",
        make_analysis(drug("amlodipine", "AMLODIPINE"), drug("ibuprofène", "IBUPROFENE")),
        FakeRetriever(records),
        graph,
    )
    levels = step(result, "levels")
    absences = step(result, "absences")

    assert result.max_level is None
    assert levels.outputs["max_level_scope"] is None
    assert levels.outputs["related_class_max_level"] == "Précaution d'emploi"
    assert "ne fixent jamais" in levels.outputs["class_evidence_note"]
    assert result.related and {"via", "class"} <= set(result.related[0])
    assert absences.outputs["absences"][0]["related_entries"][0]["scope"] == "related_class"
    assert any("graph:related_class" in evidence.why for evidence in result.evidence)


def test_missing_dci_is_reported_as_an_absence():
    graph = simple_graph(("RAMIPRIL", []), ("AMOXICILLINE", []))
    analysis = make_analysis(
        drug("ramipril", "RAMIPRIL"),
        drug("amoxicilline + acide clavulanique", "AMOXICILLINE + ACIDE CLAVULANIQUE"),
    )
    result = run_chain("question", analysis, FakeRetriever([]), graph)
    absences = step(result, "absences").outputs["absences"]

    assert result.max_level is None
    assert any("acide clavulanique" in item for item in result.absences)
    missing = [item for item in absences if item["missing"]]
    assert missing and missing[0]["missing"] == ["acide clavulanique"]
    assert missing[0]["relation_found"] is False


def test_equivalents_exclude_non_renewed_and_withdrawn(tmp_path: Path):
    fields = ["status", "DENOMINATION COMMUNE INTERNATIONALE", "NOM DE MARQUE", "FORME", "DOSAGE"]

    def write(name, rows):
        with (tmp_path / name).open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)

    write("nomenclature_active.csv", [
        {"status": "actif", "DENOMINATION COMMUNE INTERNATIONALE": "AMLODIPINE BESILATE",
         "NOM DE MARQUE": "MARQUE A", "FORME": "COMPRIME", "DOSAGE": "5MG"},
        {"status": "actif", "DENOMINATION COMMUNE INTERNATIONALE": "AMLODIPINE BESILATE",
         "NOM DE MARQUE": "MARQUE B", "FORME": "COMPRIME", "DOSAGE": "5MG"},
        {"status": "actif", "DENOMINATION COMMUNE INTERNATIONALE": "AMLODIPINE BESILATE",
         "NOM DE MARQUE": "MARQUE C", "FORME": "COMPRIME", "DOSAGE": "10MG"},
        {"status": "actif", "DENOMINATION COMMUNE INTERNATIONALE": "AMLODIPINE + VALSARTAN",
         "NOM DE MARQUE": "ASSOCIATION", "FORME": "COMPRIME", "DOSAGE": "5MG/160MG"},
    ])
    write("non_renouveles.csv", [
        {"status": "non_renouvele", "DENOMINATION COMMUNE INTERNATIONALE": "AMLODIPINE BESILATE",
         "NOM DE MARQUE": "MARQUE NON RENOUVELÉE", "FORME": "COMPRIME", "DOSAGE": "5MG"},
    ])
    write("retraits.csv", [
        {"status": "retire", "DENOMINATION COMMUNE INTERNATIONALE": "AMLODIPINE BESILATE",
         "NOM DE MARQUE": "MARQUE RETIRÉE", "FORME": "COMPRIME", "DOSAGE": "5MG"},
    ])

    groups = find_equivalents("AMLODIPINE", data_dir=tmp_path)
    five_mg = next(group for group in groups if group["dosage"] == "5MG")
    brands = set(five_mg["marques"])

    assert brands == {"MARQUE A", "MARQUE B"}
    assert "MARQUE NON RENOUVELÉE" not in brands
    assert "MARQUE RETIRÉE" not in brands
    assert "ASSOCIATION" not in brands  # AMLODIPINE + VALSARTAN n'est pas la même DCI


def test_rcp_sections_and_topical_limitation():
    graph = simple_graph(("IBUPROFENE", []))
    records = [
        anpp_record("anpp:gel:4.2", "Ibuprofène", "4.2",
                    product="GELFEN 5 %, Gel"),
        anpp_record("anpp:gel:4.4", "Ibuprofène", "4.4",
                    product="GELFEN 5 %, Gel"),
        anpp_record("anpp:gel:4.5", "Ibuprofène", "4.5",
                    product="GELFEN 5 %, Gel"),
        registry_record("nomenclature:ibuprofene", "IBUPROFENE"),
    ]
    result = run_chain(
        "question",
        make_analysis(drug("ibuprofène", "IBUPROFENE")),
        FakeRetriever(records),
        graph,
    )
    rcp = step(result, "rcp")
    sections = rcp.outputs["entities"][0]["sections"]
    why = {evidence.chunk_id: evidence.why for evidence in result.evidence}

    assert set(sections) == {"4.2", "4.4"}
    assert sections["4.2"][0]["chunk_id"] == "anpp:gel:4.2"
    assert "topique" in sections["4.2"][0]["limitation"]
    assert "anpp:gel:4.5" not in rcp.evidence_ids
    assert any("chain:rcp_4.2" in reasons for reasons in why.values())
    assert any("chain:rcp_4.4" in reasons for reasons in why.values())


def test_every_step_evidence_id_is_in_evidence_list():
    graph = simple_graph(
        ("RAMIPRIL", []),
        ("IBUPROFENE", []),
        interactions=[{
            "interaction_id": "I1",
            "label": "RAMIPRIL - IBUPROFENE",
            "substances": ["RAMIPRIL", "IBUPROFENE"],
            "level": "Précaution d'emploi",
        }],
    )
    records = [
        thesaurus_record("thesaurus:ramipril:0:0", "RAMIPRIL", "IBUPROFENE",
                         "Précaution d'emploi"),
        registry_record("nomenclature:ramipril", "RAMIPRIL"),
    ]
    result = run_chain(
        "question",
        make_analysis(drug("ramipril", "RAMIPRIL"), drug("ibuprofène", "IBUPROFENE")),
        FakeRetriever(records),
        graph,
    )
    known = {evidence.chunk_id for evidence in result.evidence}

    assert result.evidence
    for item in result.steps:
        assert set(item.evidence_ids) <= known


def test_chain_result_exposes_the_fields_answer_reads():
    graph = simple_graph(("RAMIPRIL", []), ("IBUPROFENE", []))
    result = run_chain(
        "question",
        make_analysis(drug("ramipril", "RAMIPRIL"), drug("ibuprofène", "IBUPROFENE")),
        FakeRetriever([]),
        graph,
    )

    assert isinstance(result, ChainResult)
    assert {"steps", "evidence", "max_level", "absences", "related", "equivalents"} <= set(vars(result))
    assert [item.name for item in result.steps] == [
        "entities", "pairs", "levels", "absences", "equivalents", "rcp"
    ]
    assert all(isinstance(item, str) for item in result.absences)


def test_severity_order_and_composite_level():
    assert severity("Contre-indication") == 0
    assert severity("Association déconseillée") == 1
    assert severity("Précaution d'emploi") == 2
    assert severity("A prendre en compte") == 3
    assert severity("Association déconseillée + A prendre en compte") == 1
    assert severity(None) == 4