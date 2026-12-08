"""Tests W3 : désaccords au niveau champ (statut, forme, dosage, marque)."""
from __future__ import annotations

from pharmeazor.conflicts import (
    FieldConflict,
    conflicts_for_sources,
    field_conflicts,
    form_class,
    sample,
    source_meta,
    stats,
)

FIELDS = {"statut", "forme", "dosage", "marque"}


def _conflict(fieldname: str, value_a: str, value_b: str) -> FieldConflict:
    return FieldConflict("C0001", "RAMIPRIL", "RAMITEC 5MG COMPRIME", fieldname,
                         "S_MIPH_NOMENCLATURE", value_a, "août 2026",
                         "S_DZ_NOMENCLATURE", value_b, "registre MIPH circa 2018")


def test_sources_are_dated_from_config():
    meta = source_meta()
    assert meta["S_MIPH_NOMENCLATURE"]["rank"] == 2
    assert meta["S_DZ_NOMENCLATURE"]["rank"] == 2
    assert meta["S_PHARMNET"]["rank"] == 4
    assert "2026" in meta["S_MIPH_NOMENCLATURE"]["date"]
    assert "2018" in meta["S_DZ_NOMENCLATURE"]["date"]
    assert "2026" in meta["S_PHARMNET"]["date"]


def test_field_conflicts_have_two_sources_two_values_and_dates():
    rows = field_conflicts("RAMIPRIL")
    assert rows, "RAMIPRIL doit avoir des candidats (MIPH, export DZ, Pharm'Net)"
    for row in rows:
        assert row.field in FIELDS
        assert row.dci == "RAMIPRIL"
        assert row.source_a != row.source_b
        assert row.value_a and row.value_b
        assert row.date_a and row.date_b
        assert row.product
        assert row.id.startswith("C")


def test_ids_are_unique_and_sorted_across_the_whole_corpus():
    rows = field_conflicts()
    ids = [row.id for row in rows]
    assert len(ids) == len(set(ids))
    assert ids == sorted(ids)


def test_form_normalization_and_reformulation_are_not_true_disagreements():
    assert form_class("COMP. PELLI.") == form_class("COMPRIME PELLICULE") == "comprime"
    assert form_class("COMP. SEC.") == "comprime"
    assert form_class("GLES.") == form_class("GELULE") == "gelule"

    dosage = _conflict("dosage", "500MG", "500 mg")
    assert dosage.true_disagreement is False
    assert dosage.verdict == "reformulation"

    form = _conflict("forme", "COMPRIME PELLICULE", "COMP. PELLI.")
    assert form.true_disagreement is False


def test_real_disagreements_are_flagged():
    assert _conflict("statut", "non renouvelé", "enregistré").true_disagreement is True
    assert _conflict("statut", "retiré", "enregistré").true_disagreement is True
    assert _conflict("forme", "COMPRIME", "SUPPOSITOIRE").true_disagreement is True
    assert _conflict("dosage", "5MG", "10MG").true_disagreement is True
    assert _conflict("marque", "RAMITEC", "absente").true_disagreement is True


def test_display_line_names_both_values_sources_and_dates():
    line = _conflict("statut", "enregistré", "retiré").display()
    assert line.startswith("Désaccord détecté (statut)")
    assert "« enregistré »" in line and "« retiré »" in line
    assert "MIPH" in line and "Export DZ" in line
    assert "août 2026" in line and "circa 2018" in line
    assert "retenue" in line and "signalée comme différente" in line


def test_as_trace_matches_the_w2_contract():
    trace = _conflict("statut", "enregistré", "retiré").as_trace()
    for key in ("field", "value_kept", "source_kept", "date_kept",
                "value_other", "source_other", "date_other", "display"):
        assert key in trace
    assert trace["value_kept"] == "enregistré"
    assert trace["source_other"] == "S_DZ_NOMENCLATURE"


def test_sample_is_reproducible_and_ignores_input_order():
    rows = field_conflicts()
    first = sample(rows, n=20, seed=2026)
    second = sample(list(reversed(rows)), n=20, seed=2026)
    assert [row.id for row in first] == [row.id for row in second]
    assert len({row.id for row in first}) == 20


def test_conflicts_for_sources_needs_both_sources_present():
    only_miph = conflicts_for_sources("RAMIPRIL", {"S_MIPH_NOMENCLATURE"})
    assert only_miph == []

    both = conflicts_for_sources(
        "RAMIPRIL", {"S_MIPH_NOMENCLATURE", "S_DZ_NOMENCLATURE"})
    assert both
    for row in both:
        assert {row.source_a, row.source_b} == {
            "S_MIPH_NOMENCLATURE", "S_DZ_NOMENCLATURE"}


def test_stats_count_by_field_and_rate():
    rows = field_conflicts("RAMIPRIL")
    result = stats(rows)
    assert result["total"] == len(rows)
    assert set(result["by_field"]) <= FIELDS
    assert 0.0 <= result["rate"] <= 1.0
