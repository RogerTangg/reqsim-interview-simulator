"""Thin LiteLLM wrapper: usage/cost tracking, budget guard, validated JSON output."""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)
Messages = list[dict[str, str]]
CompletionFn = Callable[..., Any]
CostFn = Callable[[Any], float]

_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)


class BudgetExceededError(RuntimeError):
    """Raised when accumulated cost reaches the configured budget."""


class LLMOutputError(RuntimeError):
    """Raised when the model output cannot be parsed into the requested schema."""


@dataclass
class UsageRecord:
    component: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_s: float


def _default_completion(**kwargs: Any) -> Any:
    import litellm

    return litellm.completion(**kwargs)


def _default_cost(response: Any) -> float:
    import litellm

    try:
        return float(litellm.completion_cost(completion_response=response))
    except Exception:  # pricing unknown for this model
        logger.warning("Could not compute cost for response; recording 0.0")
        return 0.0


def extract_json(text: str) -> Any:
    """Parse JSON from model text, tolerating a surrounding markdown code fence."""
    stripped = text.strip()
    match = _FENCE_RE.match(stripped)
    if match:
        stripped = match.group(1)
    return json.loads(stripped)


class LLMClient:
    """Calls the LLM through LiteLLM and records usage per component.

    `completion_fn` and `cost_fn` are injectable so tests never hit a real API.
    """

    def __init__(
        self,
        model: str,
        *,
        budget_usd: float | None = None,
        completion_fn: CompletionFn | None = None,
        cost_fn: CostFn | None = None,
        timeout_s: float = 120.0,
        max_retries: int = 2,
    ) -> None:
        self.model = model
        # A stalled request once hung for an hour without these (DECISIONS D22).
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.budget_usd = budget_usd
        self._completion = completion_fn or _default_completion
        self._cost = cost_fn or _default_cost
        self.usage: list[UsageRecord] = []

    @property
    def total_cost(self) -> float:
        return sum(r.cost_usd for r in self.usage)

    def _check_budget(self) -> None:
        if self.budget_usd is not None and self.total_cost >= self.budget_usd:
            raise BudgetExceededError(
                f"Budget exhausted: ${self.total_cost:.4f} >= ${self.budget_usd:.4f}"
            )

    def chat(
        self,
        messages: Messages,
        *,
        component: str,
        model: str | None = None,
        effort: str | None = None,
    ) -> str:
        """Send a chat request and return the assistant text.

        Sampling parameters (temperature etc.) are never sent: current Claude
        models reject non-default values (DECISIONS D2). `effort` maps to
        LiteLLM's `reasoning_effort`.
        """
        self._check_budget()
        use_model = model or self.model
        kwargs: dict[str, Any] = {
            "model": use_model,
            "messages": messages,
            "timeout": self.timeout_s,
            "num_retries": self.max_retries,
        }
        if effort:
            kwargs["reasoning_effort"] = effort
        start = time.perf_counter()
        response = self._completion(**kwargs)
        latency = time.perf_counter() - start
        usage = getattr(response, "usage", None)
        self.usage.append(
            UsageRecord(
                component=component,
                model=use_model,
                input_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
                output_tokens=int(getattr(usage, "completion_tokens", 0) or 0),
                cost_usd=self._cost(response),
                latency_s=round(latency, 3),
            )
        )
        content = response.choices[0].message.content
        return str(content or "")

    def chat_json(
        self,
        messages: Messages,
        schema: type[T],
        *,
        component: str,
        model: str | None = None,
        effort: str | None = None,
        retries: int = 1,
    ) -> T:
        """Request JSON output and validate it with `schema`, retrying on failure."""
        attempt_messages = list(messages)
        last_error: Exception | None = None
        for _ in range(retries + 1):
            text = self.chat(attempt_messages, component=component, model=model, effort=effort)
            try:
                return schema.model_validate(extract_json(text))
            except (json.JSONDecodeError, ValidationError) as exc:
                last_error = exc
                attempt_messages = [
                    *messages,
                    {"role": "assistant", "content": text},
                    {
                        "role": "user",
                        "content": f"Invalid output ({exc.__class__.__name__}). "
                        "Reply with only valid JSON matching the requested format.",
                    },
                ]
        raise LLMOutputError(f"{component}: invalid JSON after {retries + 1} attempts") from (
            last_error
        )

    def usage_summary(self) -> dict[str, Any]:
        """Aggregate usage by component, for usage.json."""
        by_component: dict[str, dict[str, float]] = {}
        for r in self.usage:
            agg = by_component.setdefault(
                r.component,
                {
                    "calls": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "cost_usd": 0.0,
                    "latency_s": 0.0,
                },
            )
            agg["calls"] += 1
            agg["input_tokens"] += r.input_tokens
            agg["output_tokens"] += r.output_tokens
            agg["cost_usd"] += r.cost_usd
            agg["latency_s"] += r.latency_s
        return {
            "total_cost_usd": self.total_cost,
            "total_tokens": sum(r.input_tokens + r.output_tokens for r in self.usage),
            "by_component": by_component,
            "calls": [asdict(r) for r in self.usage],
        }
