"""Tests W1 semaine 5 : vérification phrase par phrase. Aucun appel réseau."""
import json

import pytest

from pharmeazor import verify as V
from pharmeazor.llm import CacheMiss, LLMError, LLMResult

THES = ("IBUPROFENE + RAMIPRIL — Précaution d'emploi — Boire abondamment et surveiller la "
        "fonction rénale en début de traitement.")
RELATED = ("ANTI-INFLAMMATOIRES NON STÉROÏDIENS + BÊTA-BLOQUANTS — Précaution d'emploi — "
           "Réduction de l'effet antihypertenseur.")
RCP = "Posologie : 1 comprimé de 400 mg, 3 fois par jour, sans dépasser 1200 mg par jour."
PASSAGES = {1: THES, 2: RCP, 3: RELATED}


class FakeJudge:
    def __init__(self, text=None, error=None, cached=False):
        self.text, self.error, self.cached, self.calls = text, error, cached, []

    def complete(self, messages, **kw):
        self.calls.append({"messages": messages, **kw})
        if self.error and (len(self.calls) == 1 or not isinstance(self.error, LLMError)
                           or "400" not in str(self.error)):
            raise self.error
        return LLMResult(self.text, self.cached, 0, 0)


def verdicts(*flags):
    return json.dumps({"phrases": [{"i": i, "etayee": f, "raison": "r"}
                                   for i, f in enumerate(flags, 1)]})


# ---------------------------------------------------------------- découpage
def test_sentences_are_split_on_end_punctuation_only():
    text = "L'association est possible [1]. Surveiller la fonction rénale [1]. Dose : 400 mg [2]."
    assert len(V.split_sentences(text)) == 3
    assert V.split_sentences("Voir le RCP p. 4 [2].") == ["Voir le RCP p. 4 [2]."]


@pytest.mark.parametrize("text, expected", [
    ("Phrase [1].", [1]),
    ("Phrase [1]-[3].", [1, 2, 3]),
    ("Phrase [1-3].", [1, 2, 3]),
    ("Phrase [2, 4] et [4].", [2, 4]),
    ("Sans citation.", []),
])
def test_cited_numbers(text, expected):
    assert V.cited_numbers(text) == expected


def test_indirect_numbers_come_from_the_rule_flags():
    flags = ["[1] preuve indirecte : interaction de classe voisine",
             "[4] source non officielle (rang 4) : à recouper",
             "[3] preuve indirecte : interaction de classe voisine"]
    assert V.indirect_numbers(flags) == {1, 3}


# ---------------------------------------------------------------- règles sûres
def test_content_sentence_without_citation_is_not_supported():
    c = V.rule_check("L'association est sans danger chez le sujet âgé.", [], PASSAGES)
    assert c.supported is False and c.reason == "aucun passage cité"


def test_citation_to_a_passage_not_given_is_not_supported():
    c = V.rule_check("Surveiller la fonction rénale.", [7], PASSAGES)
    assert c.supported is False


def test_short_sentence_is_left_undecided():
    assert V.rule_check("Oui [1].", [1], PASSAGES).supported is None


def test_level_absent_from_cited_passages_is_rejected():
    c = V.rule_check("L'association est contre-indiquée : contre-indication [1].", [1], PASSAGES)
    assert c.supported is False and "contre-indication" in c.reason


def test_level_found_only_in_indirect_evidence_goes_to_the_judge_with_a_hint():
    c = V.rule_check("L'association amlodipine + ibuprofène relève d'une précaution d'emploi [3].",
                     [3], PASSAGES, indirect={3})
    assert c.supported is None and "preuve indirecte" in c.hint


def test_level_found_in_direct_evidence_goes_to_the_judge_without_hint():
    c = V.rule_check("Ibuprofène + ramipril : précaution d'emploi [1].", [1], PASSAGES, indirect={3})
    assert c.supported is None and c.hint == ""


# ---------------------------------------------------------------- juge
SENTS = [("Ibuprofène + ramipril : précaution d'emploi [1].", [1]),
         ("Il faut surveiller la fonction rénale en début de traitement [1].", [1]),
         ("La précaution concerne les formes orales classiques [1].", [1])]


def test_without_model_only_sure_rules_decide():
    v = V.verify(SENTS + [("Phrase sans source sur le patient âgé.", [])], PASSAGES)
    assert [s.supported for s in v.sentences] == [None, None, None, False]
    assert v.rate == 0.0 and v.calls == 0


def test_judge_decides_the_remaining_sentences_in_one_call():
    judge = FakeJudge(verdicts(True, True, False))
    v = V.verify(SENTS, PASSAGES, llm=judge)
    assert len(judge.calls) == 1 and judge.calls[0]["purpose"] == "verify"
    assert [s.supported for s in v.sentences] == [True, True, False]
    assert v.removed == [SENTS[2][0]] and v.rate == pytest.approx(2 / 3) and v.calls == 1


def test_judge_prompt_shows_only_cited_passages_marks_indirect_and_passes_hints():
    judge = FakeJudge(verdicts(False))
    V.verify([("Amlodipine + ibuprofène : précaution d'emploi [3].", [3])], PASSAGES,
             indirect={3}, llm=judge)
    user = judge.calls[0]["messages"][1]["content"]
    assert "[3] PREUVE INDIRECTE" in user and THES not in user and RCP not in user
    assert "attention : le niveau" in user and "[3]" not in user.split("Phrases :")[1]


def test_cached_judgement_costs_no_call():
    v = V.verify(SENTS, PASSAGES, llm=FakeJudge(verdicts(True, True, True), cached=True))
    assert v.calls == 0 and v.rate == 1.0


def test_unreadable_judgement_leaves_sentences_undecided():
    v = V.verify(SENTS, PASSAGES, llm=FakeJudge("je ne sais pas"))
    assert all(s.supported is None for s in v.sentences)
    assert v.sentences[0].reason == "verdict du juge illisible"


def test_judgement_wrapped_in_text_is_still_read():
    v = V.verify(SENTS, PASSAGES, llm=FakeJudge("Voici : " + verdicts(True, False, True)))
    assert [s.supported for s in v.sentences] == [True, False, True]


def test_json_mode_refused_falls_back_to_plain_call():
    judge = FakeJudge(verdicts(True, True, True), error=LLMError("HTTP 400 json_validate_failed"))
    v = V.verify(SENTS, PASSAGES, llm=judge)
    assert len(judge.calls) == 2 and judge.calls[1].get("json_mode") is None
    assert v.rate == 1.0


def test_model_outage_keeps_sentences_undecided():
    v = V.verify(SENTS, PASSAGES, llm=FakeJudge(error=LLMError("HTTP 503")))
    assert all(s.supported is None for s in v.sentences)
    assert "juge indisponible" in v.sentences[0].reason


def test_offline_cache_miss_is_not_hidden():
    with pytest.raises(CacheMiss):
        V.verify(SENTS, PASSAGES, llm=FakeJudge(error=CacheMiss("absent du cache")))


def test_judge_is_told_that_naming_the_labelled_source_is_supported():
    assert "étiquette" in V.JUDGE_SYSTEM


def test_judge_uses_low_reasoning_effort_by_default():
    judge = FakeJudge(verdicts(True, True, True))
    V.verify(SENTS, PASSAGES, llm=judge)
    assert judge.calls[0]["reasoning_effort"] == "low" and judge.calls[0]["max_tokens"] >= 1500


def test_judge_is_told_that_class_evidence_applied_silently_to_the_drug_is_not_supported():
    assert "sans dire que c'est une classe voisine" in V.JUDGE_SYSTEM
