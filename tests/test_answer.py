"""Tests W1 : réponse avec citations. Aucun appel réseau : modèle et recherche simulés."""
import json

import pytest

from pharmeazor import answer as A
from pharmeazor.config import INDEX_DIR
from pharmeazor.llm import MAX_PROMPT_TOKENS, LLMError, LLMResult, estimate_tokens

Q = "Peut-on associer l'ibuprofène et le ramipril ?"
DOSE_Q = "Quel est le dosage disponible du paracétamol ?"


class FakeLLM:
    """Renvoie un texte fixé ; peut refuser le mode JSON comme le ferait Groq (400)."""

    def __init__(self, reply, reject_json=False):
        self.reply = reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)
        self.reject_json = reject_json
        self.calls = []

    def complete(self, messages, *, purpose, json_mode=False, **kw):
        self.calls.append({"messages": messages, "json_mode": json_mode})
        if json_mode and self.reject_json:
            raise LLMError("Requête refusée par Groq (400) : response_format")
        return LLMResult(self.reply, False, 10, 10)


def result(cid, source_id, text, rank, signals=(), **meta):
    return {"chunk_id": cid, "source_id": source_id, "text": text, "metadata": meta,
            "signals": list(signals), "_rank": rank}


class FakeRetriever:
    def __init__(self, results, absence=()):
        self.results = results
        self.absence = list(absence)
        self.by_id = {r["chunk_id"]: {"authority_rank": r["_rank"],
                                      "source_name": r["source_id"]} for r in results}

    def search(self, query, **kw):
        return self.results, {"variants": [("raw", query)],
                              "graph": {"absence": self.absence, "pairs": []}}


THES = result("thesaurus:ains:56:13", "S_ANSM_THESAURUS",
              "AINS + IEC — Précaution d'emploi — Hydrater le malade et surveiller la fonction "
              "rénale en début de traitement.", 3, ["graph:class@1"], niveau="Précaution d'emploi")
RCP = result("anpp:x:4.2", "S_ANPP_RCP", "Posologie : 400 mg trois fois par jour, sans dépasser "
             "1200 mg par jour.", 1, ["canonical@1"], collected_at="2026-11-20T10:00:00+00:00")
PHARMNET = result("pharmnet:ibuprofene", "S_PHARMNET", "IBUPROFENE 400MG comprimé.", 4)
RELATED = result("thesaurus:ains:56:2", "S_ANSM_THESAURUS", "AINS + ARA II — Précaution "
                 "d'emploi.", 3, ["graph:related_class@1"], niveau="Précaution d'emploi")

COMPONENTS = {"chain": None, "rules": A._fallback_rules,
              "numbers": A._fallback_check_numbers, "source_info": A._fallback_source_info}


def ask(reply, results=(THES, RCP), question=Q, absence=(), llm=None):
    llm = llm or FakeLLM(reply)
    ans = A.answer(question, retriever=FakeRetriever(list(results), absence), llm=llm,
                   components=COMPONENTS)
    return ans, llm


def good(**over):
    data = {"peut_conclure": True, "reponse_courte": "Association possible avec précaution "
            "d'emploi.", "explication": "Hydrater et surveiller la fonction rénale.",
            "citations": [1], "confiance": "élevée", "limites": []}
    data.update(over)
    return data


# ---------------------------------------------------------------- refus
def test_out_of_scope_is_refused_without_calling_the_model():
    ans, llm = ask(good(), question="Quel médicament prendre pour mes douleurs dentaires ?")
    assert ans.status == "refused" and llm.calls == []


# ---------------------------------------------------------------- format
def test_answer_has_the_four_parts_and_dated_sources():
    ans, _ = ask(good(citations=[1, 2]))
    assert ans.status == "answered"
    assert ans.short and ans.explanation and ans.confidence and ans.citations
    rcp, thes = ans.citations  # numérotés par ordre d'autorité : RCP (1) puis Thésaurus (3)
    assert thes.edition == "septembre 2023" and thes.authority_rank == 3
    assert rcp.collected_at == "2026-11-20" and rcp.authority_rank == 1
    text = A.render(ans)
    for part in ("(a)", "(b)", "(c)", "(d)"):
        assert part in text


def test_passages_are_sent_in_authority_order():
    _, llm = ask(good())
    user = llm.calls[0]["messages"][1]["content"]
    assert user.index("[1] S_ANPP_RCP") < user.index("[2] S_ANSM_THESAURUS")


def test_prompt_stays_within_budget():
    long = [result(f"c:{i}", "S_ANSM_THESAURUS", "x" * 5000, 3) for i in range(10)]
    _, llm = ask(good(), results=long)
    assert estimate_tokens(llm.calls[0]["messages"]) <= MAX_PROMPT_TOKENS


# ---------------------------------------------------------------- contrôles
def test_invented_citation_number_is_removed():
    ans, _ = ask(good(citations=[1, 9]))
    assert [c.n for c in ans.citations] == [1]
    assert any("[9]" in f for f in ans.flags)


def test_number_missing_from_cited_passage_is_blocked():
    ans, _ = ask(good(reponse_courte="Ne pas dépasser 3200 mg par jour.", citations=[1]),
                 results=(RCP, THES))
    assert "3200 mg" in ans.blocked_numbers
    assert "3200" not in ans.short and "[chiffre bloqué]" in ans.short
    assert ans.confidence == "faible"


def test_number_copied_from_the_passage_is_kept():
    ans, _ = ask(good(reponse_courte="Ne pas dépasser 1200 mg par jour.", citations=[1]),
                 results=(RCP, THES))
    assert ans.blocked_numbers == [] and "1200 mg" in ans.short


def test_passage_references_are_not_numbers():
    # Vu avec le vrai modèle : « Les deux passages ([4] et [5]) » était bloqué.
    ans, _ = ask(good(explication="Les deux passages [1] et [2], puis [1]-[2] et les "
                                  "passages 1 et 2, le disent.", citations=[1, 2]))
    assert ans.blocked_numbers == []
    assert "[1] et [2]" in ans.explanation


def test_references_without_brackets_are_not_numbers():
    # Vu avec le vrai modèle : « Les deux passages (3 et 4) » était bloqué.
    ans, _ = ask(good(explication="Les deux passages (1 et 2) et le passage 2 le disent.",
                      citations=[1, 2]))
    assert ans.blocked_numbers == []
    assert "(1 et 2)" in ans.explanation


def test_case_and_spacing_do_not_block_a_copied_dosage():
    # Vu avec le vrai modèle : « 500 mg » bloqué alors que le registre écrit « 500MG ».
    reg = result("nomenclature:paracetamol", "S_MIPH_NOMENCLATURE",
                 "PARACETAMOL — dosages : 500MG, 1G, 2,4%", 2)
    ans, _ = ask(good(reponse_courte="Dosages : 500 mg, 1 g et 2,4 %.", citations=[1]),
                 results=(reg,), question=DOSE_Q)
    assert ans.status == "answered" and ans.blocked_numbers == []


def test_a_converted_dosage_is_still_blocked():
    reg = result("nomenclature:paracetamol", "S_MIPH_NOMENCLATURE", "PARACETAMOL — 500MG", 2)
    ans, _ = ask(good(reponse_courte="Dosage : 0,5 g.", citations=[1]), results=(reg,),
                 question=DOSE_Q)
    assert ans.blocked_numbers == ["0,5 g"]


def test_masking_only_touches_the_blocked_number():
    text = A.mask_numbers("Voir [3] : 3 prises, 13 jours, 3,5 mg, puis 3.", ["3"])
    assert text == "Voir [3] : [chiffre bloqué] prises, 13 jours, 3,5 mg, puis [chiffre bloqué]."


def test_most_relevant_passages_are_kept_before_sorting_by_authority():
    # Vu avec le vrai modèle : des RCP de rang 1 peu pertinents chassaient le Thésaurus.
    relevant = [result(f"thesaurus:{i}", "S_ANSM_THESAURUS", f"AINS + classe {i}", 3)
                for i in range(6)]
    late_rcp = result("anpp:late:4.5", "S_ANPP_RCP", "Interactions : CYP3A4.", 1)
    _, llm = ask(good(), results=relevant + [late_rcp])
    user = llm.calls[0]["messages"][1]["content"]
    assert "CYP3A4" not in user and "AINS + classe 5" in user


def test_registries_are_not_sent_for_an_interaction_question():
    # Vu avec le vrai modèle : nomenclature:ramipril occupait une place sur 6.
    _, llm = ask(good(), results=(THES, PHARMNET))
    assert "IBUPROFENE 400MG" not in llm.calls[0]["messages"][1]["content"]


def test_graph_evidence_comes_first_for_an_interaction_question():
    # Vu avec le vrai modèle : 4 RCP sur le CYP3A4 chassaient les preuves du graphe.
    rcps = [result(f"anpp:a:{i}", "S_ANPP_RCP", f"Interactions CYP3A4 {i}.", 1, [f"raw@{i}"])
            for i in range(6)]
    graph = [result(f"thesaurus:g:{i}", "S_ANSM_THESAURUS", f"AINS + IEC {i}", 3,
                    [f"graph:related_class@{i}"], niveau="Précaution d'emploi") for i in range(4)]
    _, llm = ask(good(), results=rcps + graph)
    user = llm.calls[0]["messages"][1]["content"]
    assert all(f"AINS + IEC {i}" in user for i in range(4))


def test_absence_with_related_classes_is_explained_to_the_model():
    related = [{"via": "ANTIHYPERTENSEURS SAUF ALPHA-BLOQUANTS", "class": "IEC"},
               {"via": "ANTIHYPERTENSEURS SAUF ALPHA-BLOQUANTS", "class": "ARA II"},
               {"via": "ANTIHYPERTENSEURS SAUF ALPHA-BLOQUANTS", "class": "IEC"}]
    notes = A._related_notes(["amlodipine + AINS"], related)
    assert len(notes) == 1
    assert "IEC, ARA II" in notes[0] and "pas des interactions propres" in notes[0]
    assert A._related_notes([], related) == []


def test_rules_add_the_interaction_level_if_the_model_omits_it():
    ans, _ = ask(good(reponse_courte="Association possible.", citations=[2]))
    assert "Précaution d'emploi" in ans.short


def test_indirect_evidence_lowers_confidence_and_is_flagged():
    ans, _ = ask(good(citations=[1]), results=(RELATED,))
    assert ans.confidence == "faible"
    assert any("indirecte" in f for f in ans.flags)


def test_indirect_evidence_never_sets_the_retained_level():
    ans, _ = ask(good(reponse_courte="Pas d'entrée directe pour cette paire.", citations=[1]),
                 results=(RELATED,), absence=["amlodipine + AINS"])
    assert "Niveau retenu" not in ans.short


def test_unofficial_source_caps_confidence_and_is_flagged():
    ans, _ = ask(good(reponse_courte="Dosage : 400MG.", citations=[1]), results=(PHARMNET,),
                 question=DOSE_Q)
    assert ans.confidence == "moyenne"
    assert any("rang 4" in f for f in ans.flags)


def test_absence_is_never_presented_as_safety():
    ans, llm = ask(good(), absence=["amlodipine + AINS"])
    note = "ne signifie pas que l'association est sans risque"
    assert any(note in x for x in ans.limits)
    assert note in llm.calls[0]["messages"][1]["content"]


# ---------------------------------------------------------------- branchements W2 / W3
def test_chain_results_are_used_with_their_absences_and_related_classes():
    def fake_chain(question, analysis, retriever, graph):
        ev = A.Evidence("thesaurus:ains:56:13", "S_ANSM_THESAURUS", 3, "AINS + IEC — Précaution "
                        "d'emploi.", {"niveau": "Précaution d'emploi"}, "Thésaurus",
                        ["graph:related_class@1"])
        return {"steps": [], "evidence": [ev], "absences": ["amlodipine + AINS"],
                "related": [{"via": "ANTIHYPERTENSEURS SAUF ALPHA-BLOQUANTS", "class": "IEC"}]}
    llm = FakeLLM(good())
    comps = dict(COMPONENTS, chain=fake_chain)
    A.answer("Peut-on associer l'amlodipine avec les AINS ?", retriever=FakeRetriever([]),
             llm=llm, components=comps)
    user = llm.calls[0]["messages"][1]["content"]
    assert "Pas d'entrée directe pour amlodipine + AINS" in user and "(IEC)" in user


def test_source_info_receives_the_passage_metadata():
    seen = []
    comps = dict(COMPONENTS, source_info=lambda sid, meta=None: seen.append(meta) or {})
    A.answer(Q, retriever=FakeRetriever([RCP]), llm=FakeLLM(good()), components=comps)
    assert seen and seen[0].get("collected_at", "").startswith("2026-11-20")


def test_no_interaction_level_is_added_to_a_dosage_answer():
    ans = A.answer(DOSE_Q, retriever=FakeRetriever([THES, RCP]), components=COMPONENTS,
                   llm=FakeLLM(good(reponse_courte="Posologie : 400 mg.", citations=[1, 2])))
    assert ans.status == "answered" and "Niveau retenu" not in ans.short


# ---------------------------------------------------------------- cas limites
def test_model_says_it_cannot_conclude():
    ans, _ = ask(good(peut_conclure=False, citations=[]))
    assert ans.status == "cannot_conclude" and ans.short == A.CANNOT_CONCLUDE


def test_unreadable_model_output_shows_nothing():
    ans, _ = ask("Désolé, voici ma réponse sans JSON.")
    assert ans.status == "cannot_conclude" and ans.citations == []


def test_json_mode_refused_falls_back_to_plain_call():
    llm = FakeLLM("```json\n" + json.dumps(good()) + "\n```", reject_json=True)
    ans, _ = ask(None, llm=llm)
    assert ans.status == "answered"
    assert [c["json_mode"] for c in llm.calls] == [True, False]


# ---------------------------------------------------------------- corpus réel
@pytest.mark.skipif(not (INDEX_DIR / "bm25").exists(), reason="index BM25 absent")
def test_real_corpus_passages_carry_their_authority():
    from pharmeazor.retrieval import Retriever
    retriever = Retriever(load_dense=False)
    llm = FakeLLM(good(citations=[1]))
    ans = A.answer(Q, retriever=retriever, llm=llm, components=COMPONENTS, method="bm25")
    assert ans.status == "answered"
    cited = ans.citations[0]
    assert cited.chunk_id in retriever.by_id
    assert cited.authority_rank == retriever.by_id[cited.chunk_id]["authority_rank"]
    assert "AINS" in llm.calls[0]["messages"][1]["content"] or \
        "ANTI-INFLAMMATOIRES" in llm.calls[0]["messages"][1]["content"]


# ---------------------------------------------------------------- semaine 5 : une citation par phrase
def per_sentence(**over):
    data = {"peut_conclure": True,
            "reponse_courte": [{"texte": "Association possible avec précaution d'emploi.",
                                "citations": [2]}],
            "explication": [{"texte": "Il faut surveiller la fonction rénale.", "citations": [2]},
                            {"texte": "La posologie est de 400 mg trois fois par jour.",
                             "citations": [1, 9]}],
            "confiance": "élevée", "limites": []}
    data.update(over)
    return data


def test_prompt_asks_for_one_citation_list_per_sentence():
    _, llm = ask(per_sentence())
    system = llm.calls[0]["messages"][0]["content"]
    assert '"texte"' in system and "phrase par phrase" in system


def test_each_sentence_is_shown_with_its_own_citations():
    ans, _ = ask(per_sentence())
    assert ans.short.startswith("Association possible avec précaution d'emploi [2].")
    assert ans.explanation == ("Il faut surveiller la fonction rénale [2]. "
                               "La posologie est de 400 mg trois fois par jour [1].")
    assert [c.n for c in ans.citations] == [1, 2]
    assert "citation [9] inexistante retirée" in ans.flags


def test_sentences_are_kept_for_the_checker():
    ans, _ = ask(per_sentence())
    assert [(s["part"], s["citations"]) for s in ans.sentences] == [
        ("short", [2]), ("explication", [2]), ("explication", [1])]


def test_reference_already_written_in_the_sentence_is_not_repeated():
    ans, _ = ask(per_sentence(explication=[{"texte": "Surveiller la fonction rénale [2].",
                                            "citations": [2]}]))
    assert ans.explanation == "Surveiller la fonction rénale [2]."


def test_old_cached_format_is_still_read_sentence_by_sentence():
    ans, _ = ask(good(explication="Hydrater [2]. Surveiller la fonction rénale [2].",
                      citations=[2]))
    assert [s["citations"] for s in ans.sentences if s["part"] == "explication"] == [[2], [2]]
    assert ans.explanation == "Hydrater [2]. Surveiller la fonction rénale [2]."


# ---------------------------------------------------------------- semaine 5 : place gardée pour la posologie
DOSE_INTERACTION_Q = ("Peut-on associer l'ibuprofène et le ramipril, et quelle est la posologie "
                      "maximale ?")
CLASS_ENTRIES = [result(f"thesaurus:ains:56:{i}", "S_ANSM_THESAURUS",
                        f"AINS + classe {i} — Précaution d'emploi.", 3, ["graph:class@1"],
                        niveau="Précaution d'emploi") for i in range(20, 26)]
GEL = result("anpp:gel:4.2", "S_ANPP_RCP", "Posologie : 3 applications par jour.", 1,
             ["chain:rcp_4.2"], product="GELFEN 5 %, Gel")


def test_dose_question_keeps_one_slot_for_the_rcp_posology():
    ans, llm = ask(per_sentence(), results=CLASS_ENTRIES + [RCP], question=DOSE_INTERACTION_Q)
    user = llm.calls[0]["messages"][1]["content"]
    assert "400 mg trois fois par jour" in user and user.count("[") >= 6
    assert ans.trace["rcp_slot"] == "anpp:x:4.2"


def test_without_a_dose_question_relevance_order_is_unchanged():
    ans, llm = ask(per_sentence(), results=CLASS_ENTRIES + [RCP])
    assert "400 mg" not in llm.calls[0]["messages"][1]["content"]
    assert "rcp_slot" not in ans.trace


def test_rcp_passage_label_names_the_product_and_its_form():
    _, llm = ask(per_sentence(), results=CLASS_ENTRIES[:2] + [GEL], question=DOSE_INTERACTION_Q)
    assert "produit : GELFEN 5 %, Gel" in llm.calls[0]["messages"][1]["content"]


# ---------------------------------------------------------------- semaine 5 : vérification dans answer()
class ByPurposeLLM:
    """Une réponse pour la rédaction (« answer »), une autre pour le juge (« verify »)."""

    def __init__(self, answer_reply, judge_reply):
        self.replies = {"answer": answer_reply, "verify": judge_reply}
        self.calls = []

    def complete(self, messages, *, purpose, **kw):
        self.calls.append({"purpose": purpose, "messages": messages})
        reply = self.replies[purpose]
        return LLMResult(reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False),
                         False, 0, 0)


def judged(*flags):
    return {"phrases": [{"i": i, "etayee": f, "raison": "généralisation" if not f else "ok"}
                        for i, f in enumerate(flags, 1)]}


def ask_verified(reply, judge, results=(THES, RCP), question=Q):
    from pharmeazor import verify
    llm = ByPurposeLLM(reply, judge)
    ans = A.answer(question, retriever=FakeRetriever(list(results)), llm=llm,
                   components=dict(COMPONENTS, verify=verify.verify))
    return ans, llm


def test_unsupported_sentence_is_removed_flagged_and_lowers_confidence():
    reply = per_sentence(explication=[
        {"texte": "Il faut surveiller la fonction rénale.", "citations": [2]},
        {"texte": "La précaution concerne les formes orales classiques.", "citations": [2]}])
    ans, llm = ask_verified(reply, judged(True, True, False))
    assert [c["purpose"] for c in llm.calls] == ["answer", "verify"]
    assert ans.explanation == "Il faut surveiller la fonction rénale [2]."
    assert any(f.startswith("phrase retirée (non étayée) : « La précaution concerne") for f in ans.flags)
    assert ans.confidence == "faible"
    assert ans.verification["rate"] == pytest.approx(2 / 3)
    assert ans.trace["verification"]["removed"] == ["La précaution concerne les formes orales classiques."]


def test_fully_supported_answer_is_unchanged():
    ans, _ = ask_verified(per_sentence(explication=[
        {"texte": "Il faut surveiller la fonction rénale.", "citations": [2]}]), judged(True, True))
    assert ans.explanation == "Il faut surveiller la fonction rénale [2]."
    assert ans.confidence == "élevée" and ans.verification["removed"] == []


def test_short_answer_fully_removed_is_replaced_by_a_notice():
    ans, _ = ask_verified(per_sentence(explication=[
        {"texte": "Il faut surveiller la fonction rénale.", "citations": [2]}]), judged(False, True))
    assert ans.short.startswith(A.REMOVED_SHORT)


def test_sentence_without_citation_is_removed_without_asking_the_judge_about_it():
    reply = per_sentence(explication=[
        {"texte": "L'association est sans danger chez le sujet âgé.", "citations": []},
        {"texte": "Il faut surveiller la fonction rénale.", "citations": [2]}])
    ans, llm = ask_verified(reply, judged(True, True))
    judge_prompt = llm.calls[1]["messages"][1]["content"]
    assert "sans danger" not in judge_prompt and "sans danger" not in ans.explanation
    assert any("aucun passage cité" in f for f in ans.flags)


def test_judge_is_told_which_passages_are_indirect_evidence():
    reply = per_sentence(reponse_courte=[{"texte": "Pas d'entrée directe ; les AINS avec les ARA II "
                                                   "relèvent d'une précaution d'emploi.",
                                          "citations": [1]}], explication=[])
    _, llm = ask_verified(reply, judged(True), results=[RELATED])
    assert "[1] PREUVE INDIRECTE" in llm.calls[1]["messages"][1]["content"]


def test_answer_call_leaves_room_for_hidden_reasoning():
    seen = []

    class Recorder(FakeLLM):
        def complete(self, messages, **kw):
            seen.append(kw)
            return super().complete(messages, **kw)

    ask(per_sentence(), llm=Recorder(per_sentence()))
    assert seen[0]["max_tokens"] == A.ANSWER_MAX_TOKENS >= 2000
    assert seen[0]["reasoning_effort"] == "low"


def test_judge_sees_the_same_passage_labels_as_the_writer():
    ans, llm = ask_verified(per_sentence(explication=[
        {"texte": "Le Thésaurus de l'ANSM demande de surveiller la fonction rénale.",
         "citations": [2]}]), judged(True, True))
    judge_prompt = llm.calls[1]["messages"][1]["content"]
    assert "[2]" in judge_prompt and "S_ANSM_THESAURUS" in judge_prompt
    assert "référence étrangère (rang 3)" in judge_prompt


def test_removed_short_answer_falls_back_to_the_absence_note():
    from pharmeazor import verify
    reply = per_sentence(reponse_courte=[{"texte": "L'amlodipine relève d'une précaution d'emploi "
                                                   "avec les AINS.", "citations": [1]}],
                         explication=[{"texte": "Les AINS avec les ARA II relèvent d'une "
                                                "précaution d'emploi.", "citations": [1]}])
    llm = ByPurposeLLM(reply, judged(False, True))
    ans = A.answer("Peut-on associer l'amlodipine avec les AINS ?",
                   retriever=FakeRetriever([RELATED], absence=["amlodipine + AINS"]), llm=llm,
                   components=dict(COMPONENTS, verify=verify.verify))
    assert ans.short.startswith("Aucune entrée n'a été trouvée pour amlodipine + AINS")
