from __future__ import annotations

import pytest
from pydantic import BaseModel

from reqsim.llm import BudgetExceededError, LLMOutputError, extract_json


class Out(BaseModel):
    triggered: list[str]


def test_chat_records_usage(fake_llm):
    client, fake = fake_llm(["你好"])
    assert client.chat([{"role": "user", "content": "hi"}], component="persona") == "你好"
    assert fake.calls[0]["model"] == "test-model"
    assert "temperature" not in fake.calls[0]
    assert fake.calls[0]["timeout"] == 120.0 and fake.calls[0]["num_retries"] == 2
    summary = client.usage_summary()
    assert summary["by_component"]["persona"]["calls"] == 1
    assert summary["total_tokens"] == 15
    assert summary["total_cost_usd"] == pytest.approx(0.01)


def test_budget_guard_stops_calls(fake_llm):
    client, _ = fake_llm(["a", "b"], budget_usd=0.01, cost=0.01)
    client.chat([], component="x")
    with pytest.raises(BudgetExceededError):
        client.chat([], component="x")


def test_chat_json_retries_then_succeeds(fake_llm):
    client, fake = fake_llm(["not json", '```json\n{"triggered": ["R01"]}\n```'])
    result = client.chat_json([], Out, component="reveal_judge")
    assert result.triggered == ["R01"]
    assert len(fake.calls) == 2


def test_chat_json_fails_after_retries(fake_llm):
    client, _ = fake_llm(["bad", '{"wrong": 1}'])
    with pytest.raises(LLMOutputError):
        client.chat_json([], Out, component="judge")


def test_extract_json_plain():
    assert extract_json(' {"a": 1} ') == {"a": 1}
