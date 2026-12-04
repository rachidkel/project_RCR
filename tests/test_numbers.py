"""Tests W4 : contrôle des chiffres, extraction de quantités, dosage et forme."""
import pytest

from pharmeazor import numbers as N
from pharmeazor.answer import mask_numbers
from pharmeazor.numbers import (check_numbers, extract_dosage_form, extract_quantities)

PASSAGE = "PARACETAMOL 500MG COMPRIME. Ne pas dépasser 3 g par jour, espacer de 4 heures."


def blocked(text, passages=(PASSAGE,)):
    return [q.raw for q in check_numbers(text, list(passages)).blocked]


# --- cas tirés de vraies réponses du modèle (section 5.4 du plan) -------------------------
@pytest.mark.parametrize("text, expected", [
    ("Dosage : 500 mg [1].", []),                      # casse/espaces ignorés, [1] = renvoi
    ("Jusqu'à 4 g/j.", ["4 g/j"]),                     # dose inventée
    ("0,5 g", ["0,5 g"]),                              # conversion : pas mot pour mot
    ("voir passages (3 et 4) et [1]-[2]", []),         # renvois, pas des chiffres
    ("3 g par jour, toutes les 4 heures", []),
])
def test_cases_from_real_model_answers(text, expected):
    assert blocked(text) == expected


def test_invented_dose_is_blocked_and_copied_number_accepted():
    assert not check_numbers("Maximum 4 g par jour.", [PASSAGE]).ok
    assert check_numbers("Maximum 3 g par jour.", [PASSAGE]).ok


# --- équivalences acceptées ---------------------------------------------------------------
@pytest.mark.parametrize("text", ["3 g/j", "3 G/J", "4 h", "4 heures", "500MG", "500 Mg"])
def test_equivalent_writings_are_accepted(text):
    assert blocked(text) == []


def test_decimal_separator_is_not_a_difference():
    assert blocked("0,5 g", ["Dose : 0.5 g par prise"]) == []
    assert blocked("0.5 g", ["Dose : 0,5 g par prise"]) == []


def test_conversion_stays_blocked_in_both_directions():
    assert blocked("1 g", ["Dose : 1000 mg"]) == ["1 g"]
    assert blocked("500 mg", ["Dose : 0,5 g"]) == ["500 mg"]


def test_same_value_other_unit_is_blocked():
    assert blocked("3 mg", [PASSAGE]) == ["3 mg"]      # le passage dit 3 g


def test_bare_number_accepted_only_if_value_is_in_passages():
    assert blocked("Espacer de 4, toujours.", [PASSAGE]) == []      # 4 figure dans le passage
    assert blocked("Espacer de 7, toujours.", [PASSAGE]) == ["7"]
    assert blocked("Espacer de 4 prises", [PASSAGE]) == ["4 prises"]  # 4 heures != 4 prises


def test_each_blocked_text_is_reported_once():
    assert blocked("4 g/j puis encore 4 g/j") == ["4 g/j"]


# --- ce qui n'est pas une quantité -----------------------------------------------------------
@pytest.mark.parametrize("text", [
    "Voir la rubrique 4.2 et la section 4.4.",
    "Édition de septembre 2023.",
    "Collecté le 2026-11-21 puis le 21/11/2026.",
    "Substrat du CYP3A4, vitamine B12.",
    "1. Première étape\n2. Deuxième étape",
    "Le 1er patient, la 2e dose.",
])
def test_non_quantities_are_ignored(text):
    assert extract_quantities(text) == []
    assert blocked(text, [""]) == []


# --- extraction ------------------------------------------------------------------------------
def test_extract_quantities_units_and_raw_as_written():
    qs = extract_quantities("≥ 1 g par prise, 20 mg/j, 2 heures, 0,5 g, 3 g/j, 1 000 mg")
    assert [q.raw for q in qs] == ["≥ 1 g", "20 mg/j", "2 heures", "0,5 g", "3 g/j", "1 000 mg"]
    assert qs[0].full == "≥ 1 g par prise"            # « par prise » compte, mais n'est pas masqué
    assert [q.value for q in qs] == [1, 20, 2, 0.5, 3, 1000]
    assert qs[0].key == (1, "g/prise") and qs[1].key == (20, "mg/j")


def test_operators_and_percent():
    qs = extract_quantities("seuil ≥ 1 g, moins de < 5 %, > 20 mg/semaine")
    assert [q.raw for q in qs] == ["≥ 1 g", "< 5 %", "> 20 mg/semaine"]


def test_positions_point_to_raw_text():
    text = "Dose: 3 g/j max"
    q = extract_quantities(text)[0]
    assert text[q.start:q.end].strip() == q.raw == "3 g/j"


def test_empty_inputs_never_crash():
    assert extract_quantities("") == [] and extract_quantities(None) == []
    assert check_numbers("", []).ok and check_numbers("500 mg", []).blocked[0].raw == "500 mg"


# --- contrat avec answer.py ------------------------------------------------------------------
def test_blocked_raw_is_masked_exactly_where_written():
    answer = "Maximum 4 g/j, soit 500 mg toutes les 4 heures [1]."
    res = check_numbers(answer, [PASSAGE])
    assert [q.raw for q in res.blocked] == ["4 g/j"]
    masked = mask_numbers(answer, [q.raw for q in res.blocked])
    assert masked == "Maximum [chiffre bloqué], soit 500 mg toutes les 4 heures [1]."


def test_operator_quantity_is_masked_as_written():
    answer = "Interdit si ≥ 2 g par prise."
    res = check_numbers(answer, [PASSAGE])
    assert mask_numbers(answer, [q.raw for q in res.blocked]) == \
        "Interdit si [chiffre bloqué] par prise."


def test_par_jour_is_compared_but_not_masked():
    res = check_numbers("Ne pas dépasser 3200 mg par jour.", [PASSAGE])
    assert [q.raw for q in res.blocked] == ["3200 mg"]
    # la même quantité avec une autre périodicité n'est pas celle du passage
    assert blocked("3 g par semaine") == ["3 g"]
    assert blocked("3 g par jour") == [] and blocked("3 g/j") == []


def test_answer_uses_the_numbers_module():
    from pharmeazor import answer as A
    comps = A._components()
    out = comps["numbers"]("Jusqu'à 4 g/j.", [PASSAGE])
    assert out["ok"] is False and out["blocked"][0].raw == "4 g/j"
    assert N.NumberCheck(True).blocked == []


# --- dosage et forme (Q10, Q17 : même DCI, plusieurs présentations) -------------------------
@pytest.mark.parametrize("question, expected", [
    ("amoxicilline 500 mg comprimé pelliculé", {"dosage": "500MG", "forme": "COMPRIME PELLICULE"}),
    ("Paracétamol 500 mg comprimés", {"dosage": "500MG", "forme": "COMPRIME"}),
    ("ramipril 5 mg gélule", {"dosage": "5MG", "forme": "GELULE"}),
    ("amoxicilline 125 mg/5 ml suspension buvable",
     {"dosage": "125MG/5ML", "forme": "SUSPENSION BUVABLE"}),
    ("sirop de paracétamol 2,4 %", {"dosage": "2,4%", "forme": "SIROP"}),
    ("Ibuprofène 400 mg", {"dosage": "400MG"}),
    ("Quelle gélule pour le ramipril ?", {"forme": "GELULE"}),
])
def test_extract_dosage_form(question, expected):
    assert extract_dosage_form(question) == expected


@pytest.mark.parametrize("question", [
    "Quelles sont les marques d'amoxicilline enregistrées en Algérie ?",       # Q10
    "Quelles sont les interactions des inhibiteurs de l'enzyme de conversion ?",  # Q17
    "",
])
def test_no_dosage_no_form_gives_empty_dict(question):
    assert extract_dosage_form(question) == {}


def test_longest_form_wins():
    assert extract_dosage_form("comprimé pelliculé sécable")["forme"] == "COMPRIME PELLICULE SECABLE"
    assert extract_dosage_form("comprimé orodispersible")["forme"] == "COMPRIME ORODISPERSIBLE"


def test_end_to_end_invented_dose_blocked_in_answer():
    """Démo W6 : le modèle invente 3200 mg, answer() le masque avec le vrai module W4."""
    from pharmeazor import answer as A
    from .test_answer import RCP, THES, FakeLLM, FakeRetriever, good
    comps = {"chain": None, "rules": A._fallback_rules, "source_info": A._fallback_source_info,
             "numbers": lambda t, p: vars(N.check_numbers(t, p))}
    reply = good(reponse_courte="Ne pas dépasser 3200 mg par jour, ou 1200 mg par jour [1].",
                 citations=[1])
    ans = A.answer("Peut-on associer l'ibuprofène et le ramipril ?",
                   retriever=FakeRetriever([RCP, THES]), llm=FakeLLM(reply), components=comps)
    assert ans.blocked_numbers == ["3200 mg"]
    assert "[chiffre bloqué] par jour" in ans.short and "1200 mg par jour" in ans.short
    assert ans.confidence == "faible"
