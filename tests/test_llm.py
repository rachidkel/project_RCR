"""Tests W1 : client LLM. Aucun appel réseau : Groq est remplacé par un faux transport."""
import json

import pytest

from pharmeazor.llm import (MAX_PROMPT_TOKENS, CacheMiss, LLMClient, LLMError, LLMUnavailable,
                            PromptTooLong)

MSG = [{"role": "user", "content": "Bonjour"}]


def ok_body(text="Réponse", finish="stop"):
    return {"choices": [{"message": {"content": text}, "finish_reason": finish}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 3}}


class FakeGroq:
    """Renvoie une suite de réponses (statut, en-têtes, corps) et compte les appels."""

    def __init__(self, *responses):
        self.responses = list(responses) or [(200, {}, ok_body())]
        self.calls = []

    def __call__(self, payload, api_key, timeout):
        self.calls.append(payload)
        return self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]


def client(tmp_path, fake, **kw):
    return LLMClient(cache_path=tmp_path / "cache.jsonl", api_key="test-key",
                     transport=fake, sleep=lambda s: None, **kw)


def test_second_call_comes_from_cache(tmp_path):
    fake = FakeGroq()
    llm = client(tmp_path, fake)
    first = llm.complete(MSG, purpose="t")
    second = client(tmp_path, fake).complete(MSG, purpose="t")  # nouveau client, même cache
    assert (first.cached, second.cached) == (False, True)
    assert second.text == "Réponse" and len(fake.calls) == 1


def test_parameters_are_part_of_the_cache_key(tmp_path):
    fake = FakeGroq()
    llm = client(tmp_path, fake)
    llm.complete(MSG, purpose="t", temperature=0.0)
    llm.complete(MSG, purpose="t", temperature=0.5)
    assert len(fake.calls) == 2


def test_offline_never_calls_the_api(tmp_path):
    fake = FakeGroq()
    with pytest.raises(CacheMiss):
        client(tmp_path, fake, offline=True).complete(MSG, purpose="t")
    assert fake.calls == []


def test_retries_on_rate_limit_then_succeeds(tmp_path):
    waits = []
    fake = FakeGroq((429, {"retry-after": "7"}, None), (200, {}, ok_body("ok")))
    llm = LLMClient(cache_path=tmp_path / "c.jsonl", api_key="k", transport=fake,
                    sleep=waits.append)
    assert llm.complete(MSG, purpose="t").text == "ok"
    assert waits == [7.0]  # respecte Retry-After


def test_persistent_failure_says_to_tell_the_teacher(tmp_path):
    fake = FakeGroq((503, {}, None))
    with pytest.raises(LLMUnavailable, match="enseignant"):
        client(tmp_path, fake).complete(MSG, purpose="t")
    assert len(fake.calls) == 4


def test_invalid_key_stops_immediately(tmp_path):
    fake = FakeGroq((401, {}, None))
    with pytest.raises(LLMError, match="401"):
        client(tmp_path, fake).complete(MSG, purpose="t")
    assert len(fake.calls) == 1


def test_prompt_over_budget_is_refused_before_sending(tmp_path):
    fake = FakeGroq()
    long = [{"role": "user", "content": "x" * (MAX_PROMPT_TOKENS * 4)}]
    with pytest.raises(PromptTooLong):
        client(tmp_path, fake).complete(long, purpose="t")
    assert fake.calls == []


def test_only_the_common_model_is_allowed(tmp_path):
    with pytest.raises(LLMError, match="Modèle refusé"):
        LLMClient(model="openai/gpt-oss-20b", cache_path=tmp_path / "c.jsonl")


def test_missing_key_is_reported(tmp_path):
    with pytest.raises(LLMError, match="GROQ_API_KEY"):
        LLMClient(cache_path=tmp_path / "c.jsonl", api_key="", transport=FakeGroq(),
                  sleep=lambda s: None).complete(MSG, purpose="t")


def test_truncated_answer_is_flagged(tmp_path):
    fake = FakeGroq((200, {}, ok_body("coupé", finish="length")))
    assert client(tmp_path, fake).complete(MSG, purpose="t").truncated


def test_call_stats_count_api_calls_by_purpose(tmp_path):
    fake = FakeGroq()
    llm = client(tmp_path, fake)
    llm.complete(MSG, purpose="answer")
    llm.complete([{"role": "user", "content": "Autre"}], purpose="answer")
    llm.complete(MSG, purpose="answer")  # cache
    stats = llm.call_stats()
    assert stats["api_calls_total"] == 2 and stats["by_purpose"] == {"answer": 2}
    assert stats["this_session"]["cached"] == 1


def test_cache_never_contains_the_key(tmp_path):
    llm = client(tmp_path, FakeGroq())
    llm.complete(MSG, purpose="t")
    content = (tmp_path / "cache.jsonl").read_text(encoding="utf-8")
    assert "test-key" not in content
    assert json.loads(content)["model"] == "openai/gpt-oss-120b"


def test_reasoning_effort_is_sent_and_part_of_the_cache_key(tmp_path):
    fake = FakeGroq()
    llm = client(tmp_path, fake)
    llm.complete(MSG, purpose="t")
    llm.complete(MSG, purpose="t", reasoning_effort="low")
    assert "reasoning_effort" not in fake.calls[0]
    assert fake.calls[1]["reasoning_effort"] == "low" and len(fake.calls) == 2


def test_without_reasoning_effort_old_cache_keys_are_unchanged(tmp_path):
    from pharmeazor.llm import cache_key
    llm = client(tmp_path, FakeGroq())
    llm.complete(MSG, purpose="t")
    old = cache_key(llm.model, MSG, {"max_tokens": 1000, "temperature": 0.0, "json_mode": False})
    assert old in llm._load_cache()
