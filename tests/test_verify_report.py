"""Tests W1 semaine 5 : tableau de vérification phrase par phrase. Aucun appel réseau."""
from pharmeazor import verify_report as R
from pharmeazor.answer import Answer, Citation

CIT = Citation(1, "thesaurus:ains:56:13", "ANSM Thésaurus", 3, "2026-11-10", "septembre 2023",
               "AINS + IEC — Précaution d'emploi.")
BY_ID = {"thesaurus:ains:56:13": {"text": "AINS + IEC — Précaution d'emploi — Hydrater le malade."}}


def make_answer(*verdicts):
    sentences = [{"part": "explication", "texte": f"Phrase {i}.", "citations": [1],
                  "supported": v, "method": "judge" if v is not None else "rule", "reason": "r"}
                 for i, v in enumerate(verdicts, 1)]
    return Answer("Q", "answered", "court", "expl", [CIT], "moyenne", [],
                  verification={"sentences": sentences})


def test_one_row_per_sentence_with_the_full_cited_passage():
    rows = R.answer_rows("H01", make_answer(True, False, None), BY_ID)
    assert [r["auto"] for r in rows] == ["oui", "non", "?"]
    assert [r["affichee"] for r in rows] == ["oui", "non", "oui"]
    assert "Hydrater le malade" in rows[0]["passages"] and rows[0]["passages"].startswith("[1] ANSM")


def test_human_labels_survive_a_rerun(tmp_path):
    path = tmp_path / "v.csv"
    rows = R.answer_rows("H01", make_answer(True, False), BY_ID)
    rows[1]["humain"], rows[1]["relu_par"] = "non", "ferrah"
    R.write_csv(rows, path)
    fresh = R.merge_human(R.answer_rows("H01", make_answer(True, False), BY_ID), R.read_human(path))
    assert (fresh[1]["humain"], fresh[1]["relu_par"]) == ("non", "ferrah")
    assert fresh[0]["humain"] == ""


def test_summary_rates_and_agreement():
    rows = R.answer_rows("H01", make_answer(True, True, False, None), BY_ID)
    for r, h in zip(rows, ["oui", "non", "non", "oui"]):
        r["humain"] = h
    s = R.summary(rows)
    assert s["auto_etayees"] == "66.7 % (2/3)" and s["auto_non_tranchees"] == 1
    assert s["humain_etayees"] == "50.0 % (2/4)" and s["accord"] == "66.7 % (2/3)"
    assert s["confusion"][("oui", "non")] == 1 and s["retirees"] == 1


def test_markdown_has_the_teacher_columns():
    md = R.render_markdown(R.answer_rows("H01", make_answer(True), BY_ID), {"answered": 1},
                           {"calls": 0, "cached": 2})
    assert "| Question | Phrase | Passage(s) cité(s) | Étayée (auto) |" in md
    assert "| H01 | Phrase 1. |" in md and "0 réel(s), 2 depuis le cache" in md
