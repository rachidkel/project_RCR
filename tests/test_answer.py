"""Tests W1 : réponse avec citations. Aucun appel réseau : modèle et recherche simulés."""
import json

import pytest

from pharmeazor import answer as A
from pharmeazor.config import INDEX_DIR
from pharmeazor.llm import MAX_PROMPT_TOKENS, LLMError, LLMResult, estimate_tokens

Q = "Peut-on associer l'ibuprofène et le ramipril ?"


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
    ans, _ = ask(good(citations=[1]), results=(PHARMNET,))
    assert ans.confidence == "moyenne"
    assert any("rang 4" in f for f in ans.flags)


def test_absence_is_never_presented_as_safety():
    ans, llm = ask(good(), absence=["amlodipine + AINS"])
    note = "ne signifie pas que l'association est sans risque"
    assert any(note in x for x in ans.limits)
    assert note in llm.calls[0]["messages"][1]["content"]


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
