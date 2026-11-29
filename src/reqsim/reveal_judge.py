"""RevealJudge: decides which hidden requirements the latest question triggers (spec §6.2)."""

from __future__ import annotations

import logging

from reqsim.llm import LLMClient, LLMOutputError
from reqsim.models import HiddenRequirement, Stakeholder
from reqsim.prompts import render
from reqsim.session import RevealResult, Turn

logger = logging.getLogger(__name__)

CONTEXT_ROUNDS = 3


def _format_recent(turns: list[Turn]) -> str:
    recent = turns[-CONTEXT_ROUNDS * 2 :]
    if not recent:
        return "（尚無對話）"
    label = {"analyst": "訪談者", "persona": "受訪者"}
    return "\n".join(f"{label[t.speaker]}：{t.text}" for t in recent)


def _format_candidates(candidates: list[HiddenRequirement]) -> str:
    lines = []
    for r in candidates:
        kw = "、".join(r.reveal_keywords) or "（無）"
        lines.append(f"- {r.id}：揭露條件：{r.reveal_when}；輔助關鍵詞：{kw}")
    return "\n".join(lines)


class RevealJudge:
    def __init__(self, llm: LLMClient, *, effort: str | None = None) -> None:
        self.llm = llm
        self.effort = effort

    def judge(
        self,
        stakeholder: Stakeholder,
        question: str,
        history: list[Turn],
        candidates: list[HiddenRequirement],
    ) -> tuple[RevealResult, str | None]:
        """Return (result, error). On repeated invalid output: nothing triggered."""
        if not candidates:
            return RevealResult(), None
        user = (
            f"## 受訪者\n{stakeholder.name}（{stakeholder.role}）\n\n"
            f"## 尚未揭露的隱藏需求\n{_format_candidates(candidates)}\n\n"
            f"## 最近的對話\n{_format_recent(history)}\n\n"
            f"## 訪談者最新的提問\n{question}"
        )
        messages = [
            {"role": "system", "content": render("reveal_judge")},
            {"role": "user", "content": user},
        ]
        try:
            result = self.llm.chat_json(
                messages, RevealResult, component="reveal_judge", effort=self.effort
            )
        except LLMOutputError as exc:
            logger.warning("RevealJudge output invalid; treating as not triggered: %s", exc)
            return RevealResult(), str(exc)
        return result, None
