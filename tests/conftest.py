"""Shared fixtures: a fake LiteLLM completion so tests never call a real API."""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest

from reqsim.llm import LLMClient


def make_response(text: str, prompt_tokens: int = 10, completion_tokens: int = 5) -> Any:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
        usage=SimpleNamespace(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens),
    )


class FakeCompletion:
    """Returns queued replies in order and records every call's kwargs."""

    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return make_response(self.replies.pop(0))


@pytest.fixture
def fake_llm() -> Callable[..., tuple[LLMClient, FakeCompletion]]:
    def factory(
        replies: list[str], *, budget_usd: float | None = None, cost: float = 0.01
    ) -> tuple[LLMClient, FakeCompletion]:
        fake = FakeCompletion(replies)
        client = LLMClient(
            "test-model", budget_usd=budget_usd, completion_fn=fake, cost_fn=lambda _r: cost
        )
        return client, fake

    return factory
