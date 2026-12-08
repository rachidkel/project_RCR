"""Tests W3 : règles explicites, métadonnées de sources et intégration avec answer()."""
from __future__ import annotations

from types import SimpleNamespace

from pharmeazor import answer as A
from pharmeazor.answer import Evidence, severity
from pharmeazor.rules import SOURCES_YAML, apply_rules, source_info
from tests.test_answer import FakeLLM, FakeRetriever, good


def _ev(cid: str, source_id: str, rank: int, text: str, why=(), **meta) -> Evidence:
    return Evidence(cid, source_id, rank, text, meta, source_id, list(why))


def _analysis(intent: str = "interaction", raw: str = ""):
    return SimpleNamespace(intent=intent, raw=raw)


def test_sources_yaml_covers_all_seven_corpus_sources():
    expected = {
        "S_ANPP_RCP",
        "S_MIPH_NOMENCLATURE",
        "S_DZ_NOMENCLATURE",
        "S_ANSM_THESAURUS",
        "S_EMA",
        "S_PHARMNET",
        "S_DWA",
    }
    assert SOURCES_YAML.exists()
    for sid in expected:
        info = source_info(sid)
        assert info["edition"] != "à confirmer"
        assert info["collected_at"] != "à confirmer"
        assert info.get("case") in (1, 2, 3)


def test_source_info_keeps_anpp_chunk_own_date():
    info = source_info("S_ANPP_RCP", {"collected_at": "2026-11-21T06:49:38"})
    assert info["collected_at"] == "2026-11-21"
    assert info["edition"] == "RCP en vigueur à la date de collecte"

    override = source_info("S_ANPP_RCP", {"collected_at": "2026-11-20T10:00:00+00:00"})
    assert override["collected_at"] == "2026-11-20"


def test_authority_order_ranks_highest_authority_first():
    ev_rank4 = _ev("pharmnet:paracetamol", "S_PHARMNET", 4, "PARACETAMOL 500MG")
    ev_rank2 = _ev("nomenclature:paracetamol", "S_MIPH_NOMENCLATURE", 2, "PARACETAMOL 500MG")
    ev_rank1 = _ev("anpp:panadol:4.2", "S_ANPP_RCP", 1, "PANADOL 1g", product="PANADOL 1g.")

    rep = apply_rules([ev_rank4, ev_rank2, ev_rank1], _analysis(intent="dosage"))
    assert [e.authority_rank for e in rep.kept] == [1, 2, 4]


def test_severity_order_most_severe_wins_and_indirect_never_sets_level():
    assert [severity(lvl) for lvl in A.LEVELS] == [0, 1, 2, 3]

    indirect_ci = _ev(
        "thesaurus:x:1",
        "S_ANSM_THESAURUS",
        3,
        "Classe A + Classe B — Contre-indication — Risque.",
        why=["graph:related_class@1"],
        niveau="Contre-indication",
    )
    direct_pe = _ev(
        "thesaurus:y:1",
        "S_ANSM_THESAURUS",
        3,
        "AINS + IEC — Précaution d'emploi — Hydrater le malade.",
        why=["graph:class@1"],
        niveau="Précaution d'emploi",
    )
    direct_asdec = _ev(
        "thesaurus:z:1",
        "S_ANSM_THESAURUS",
        3,
        "Fluoxétine + Tramadol — Association déconseillée — Risque sérotoninergique.",
        why=["graph:direct@1"],
        niveau="Association déconseillée",
    )

    rep = apply_rules([indirect_ci, direct_pe, direct_asdec], _analysis())
    assert rep.max_level == "Association déconseillée"
    assert any(cid == "thesaurus:x:1" and "indirecte" in msg for cid, msg in rep.flagged)


def test_conditional_dose_level_is_preserved_with_its_condition():
    aspirin_ains = _ev(
        "thesaurus:acide acetylsalicylique:5:3",
        "S_ANSM_THESAURUS",
        3,
        "ACIDE ACETYLSALICYLIQUE + ANTI-INFLAMMATOIRES NON STÉROÏDIENS — "
        "Association déconseillée + A prendre en compte — Association déconseillée avec : "
        "- des doses anti-inflammatoires d'acide acétylsalicylique (>=1g par prise et/ou >=3g par jour) "
        "- des doses antalgiques ou antipyrétiques (>=500 mg par prise et/ou <3g par jour) "
        "A prendre en compte avec : - des doses antiagrégantes (de 50 mg à 375 mg par jour).",
        niveau="Association déconseillée + A prendre en compte",
    )
    rep = apply_rules([aspirin_ains], _analysis())
    assert rep.max_level is not None
    assert severity(rep.max_level) == 1
    assert ">=1g par prise" in rep.max_level
    assert any("conditionnel" in msg for _, msg in rep.flagged)


def test_weaker_source_rank4_never_shown_without_flag():
    pn = _ev("pharmnet:paracetamol", "S_PHARMNET", 4, "PARACETAMOL 500MG comprimé.")
    rep = apply_rules([pn], _analysis(intent="dosage"))
    assert any(cid == "pharmnet:paracetamol" and "rang 4" in msg for cid, msg in rep.flagged)

    # Vérification bout en bout dans answer() avec FakeLLM / FakeRetriever.
    raw_pn = {
        "chunk_id": "pharmnet:paracetamol",
        "source_id": "S_PHARMNET",
        "text": "PARACETAMOL 500MG comprimé.",
        "metadata": {},
        "signals": ["canonical@1"],
        "_rank": 4,
    }
    ans = A.answer(
        "Quel est le dosage disponible du paracétamol ?",
        retriever=FakeRetriever([raw_pn]),
        llm=FakeLLM(good(reponse_courte="Dosage : 500MG.", citations=[1])),
    )
    assert ans.status == "answered"
    assert ans.confidence == "moyenne"
    assert any("rang 4" in f for f in ans.flags)


def test_topical_rcp_is_flagged_in_rules_and_in_answer():
    gel = _ev(
        "anpp:gelfen:4.5",
        "S_ANPP_RCP",
        1,
        "RCP ANPP — GELFEN 5 %, Gel (Ibuprofène) — Interactions médicamenteuses.",
        product="GELFEN 5 %, Gel",
        collected_at="2026-11-21T06:49:38",
    )
    rep = apply_rules([gel], _analysis(intent="interaction"))
    assert any(cid == "anpp:gelfen:4.5" and "topique" in msg for cid, msg in rep.flagged)

    raw_gel = {
        "chunk_id": "anpp:gelfen:4.5",
        "source_id": "S_ANPP_RCP",
        "text": "RCP ANPP — GELFEN 5 %, Gel (Ibuprofène) — faible passage systémique.",
        "metadata": {"product": "GELFEN 5 %, Gel", "collected_at": "2026-11-21T06:49:38"},
        "signals": ["chain:rcp_4.4"],
        "_rank": 1,
    }
    ans = A.answer(
        "Peut-on associer l'ibuprofène et le ramipril ?",
        retriever=FakeRetriever([raw_gel]),
        llm=FakeLLM(good(reponse_courte="Précaution d'emploi.", citations=[1])),
        components={
            "chain": None,
            "rules": lambda ev, an: vars(apply_rules(ev, an)),
            "numbers": A._fallback_check_numbers,
            "source_info": source_info,
        },
    )
    assert any("topique" in f for f in ans.flags)


def test_registry_conflict_is_detected_at_field_level_and_flagged():
    miph = _ev(
        "nomenclature:ramipril",
        "S_MIPH_NOMENCLATURE",
        2,
        "RAMIPRIL — marques : RAMINORM, TRIATEC",
        dci="RAMIPRIL",
    )
    dz = _ev(
        "nomenclature_dz:ramipril",
        "S_DZ_NOMENCLATURE",
        2,
        "NOMENCLATURE DZ — RAMIPRIL — marques : RAMINORM, RAMITEC, TRIATEC",
        inn="RAMIPRIL",
    )
    rep = apply_rules([dz, miph], _analysis(intent="dosage"))
    assert rep.conflicts
    for conflict in rep.conflicts:
        assert conflict["dci"] == "RAMIPRIL"
        for key in ("field", "value_kept", "source_kept", "date_kept",
                    "value_other", "source_other", "date_other", "display"):
            assert key in conflict
    assert any(cid == "nomenclature_dz:ramipril" and "Désaccord détecté" in msg
               for cid, msg in rep.flagged)


def test_a_true_conflict_is_shown_in_the_answer_and_the_trace():
    miph = {
        "chunk_id": "nomenclature:ramipril",
        "source_id": "S_MIPH_NOMENCLATURE",
        "text": "RAMIPRIL — marques : RAMINORM, TRIATEC",
        "metadata": {"dci": "RAMIPRIL"},
        "signals": ["canonical@1"],
        "_rank": 2,
    }
    dz = {
        "chunk_id": "nomenclature_dz:ramipril",
        "source_id": "S_DZ_NOMENCLATURE",
        "text": "NOMENCLATURE DZ — RAMIPRIL — statut F",
        "metadata": {"inn": "RAMIPRIL"},
        "signals": ["canonical@1"],
        "_rank": 2,
    }
    llm = FakeLLM(good(citations=[1]))
    ans = A.answer(
        "Quels dosages existent pour le ramipril ?",
        retriever=FakeRetriever([miph, dz]),
        llm=llm,
        components={
            "chain": None,
            "rules": lambda ev, an: vars(apply_rules(ev, an)),
            "numbers": A._fallback_check_numbers,
            "source_info": source_info,
            "verify": None,
        },
    )
    assert ans.trace["conflicts"]
    assert any("Désaccord détecté" in limit for limit in ans.limits)
    # Le désaccord est affiché après coup : le prompt envoyé au modèle ne change pas
    # (gel du mercredi, cache intact).
    prompt = " ".join(m["content"] for m in llm.calls[0]["messages"])
    assert "Désaccord détecté" not in prompt


def test_absence_note_and_extra_refusal():
    rep_abs = apply_rules([], _analysis(intent="interaction", raw="Amlodipine + AINS"))
    assert any("sans risque" in n for n in rep_abs.absence_notes)

    # ANPP 4.5 sans Thésaurus ne doit pas déclencher à tort la note « classes voisines ».
    anpp_45 = _ev(
        "anpp:mibral:4.5",
        "S_ANPP_RCP",
        1,
        "RCP ANPP — MIBRAL 5 mg — Interactions médicamenteuses.",
        section="4.5",
        product="MIBRAL 5 mg, gélule",
    )
    rep_rcp_only = apply_rules([anpp_45], _analysis(intent="interaction", raw="Amlodipine + AINS"))
    assert not any("classes voisines" in n for n in rep_rcp_only.absence_notes)

    rep_ref = apply_rules([], _analysis(intent="unknown", raw="Quel traitement choisir ?"))
    assert rep_ref.refusal == A.REFUSAL


def test_ordonnance_question_passes_through_answer():
    thes = {
        "chunk_id": "thesaurus:ains:56:13",
        "source_id": "S_ANSM_THESAURUS",
        "text": "AINS + IEC — Précaution d'emploi — Hydrater le malade.",
        "metadata": {"niveau": "Précaution d'emploi"},
        "signals": ["graph:class@1"],
        "_rank": 3,
    }
    ans = A.answer(
        "Vérifier cette ordonnance : ramipril et ibuprofène",
        retriever=FakeRetriever([thes]),
        llm=FakeLLM(good(citations=[1])),
        components={
            "chain": None,
            "rules": lambda ev, an: vars(apply_rules(ev, an)),
            "numbers": A._fallback_check_numbers,
            "source_info": source_info,
        },
    )
    assert ans.status == "answered"

    refused = A.answer(
        "Rédige-moi une ordonnance",
        retriever=FakeRetriever([thes]),
        llm=FakeLLM(good(citations=[1])),
    )
    assert refused.status == "refused"
