"""AnalystAgent: an LLM systems analyst interviewing with a fixed strategy (spec §6.4)."""

from __future__ import annotations

from reqsim.llm import LLMClient, Messages
from reqsim.models import Case, Stakeholder
from reqsim.prompts import PROMPTS_DIR, render
from reqsim.session import Turn

END_MARKER = "[END_INTERVIEW]"
STRATEGIES = {"S1": "analyst_s1", "S2": "analyst_s2", "S3": "analyst_s3"}


def available_strategies() -> list[str]:
    return [s for s, f in STRATEGIES.items() if (PROMPTS_DIR / f"{f}.md").exists()]


def _stakeholder_line(s: Stakeholder) -> str:
    return f"- {s.name}（{s.role}）：{s.public_info}"


def _format_previous(case: Case, previous: list[Turn]) -> str:
    if not previous:
        return "（這是第一位受訪者）"
    names = {s.id: s.name for s in case.stakeholders}
    return "\n".join(
        f"[{names[t.stakeholder_id]}] {'分析師' if t.speaker == 'analyst' else '受訪者'}：{t.text}"
        for t in previous
    )


class AnalystAgent:
    def __init__(
        self,
        llm: LLMClient,
        strategy: str,
        *,
        max_turns: int = 12,
        effort: str | None = None,
    ) -> None:
        if strategy not in STRATEGIES:
            raise ValueError(f"Unknown strategy {strategy!r}; expected one of {list(STRATEGIES)}")
        self.llm = llm
        self.strategy = strategy
        self.max_turns = max_turns
        self.effort = effort

    def build_messages(
        self,
        case: Case,
        stakeholder: Stakeholder,
        history: list[Turn],
        previous: list[Turn],
    ) -> Messages:
        system = render(
            "analyst_base",
            title=case.title,
            background=case.background.strip(),
            interview_goal=case.interview_goal,
            stakeholders="\n".join(_stakeholder_line(s) for s in case.stakeholders),
            current=_stakeholder_line(stakeholder),
            previous=_format_previous(case, previous),
            strategy=render(STRATEGIES[self.strategy]),
            max_turns=self.max_turns,
        )
        messages: Messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": f"（{stakeholder.name}已經坐下，請開始訪談。）"},
        ]
        asked = 0
        for t in history:
            if t.speaker == "analyst":
                asked += 1
                messages.append({"role": "assistant", "content": t.text})
            else:
                note = f"\n\n（已問 {asked}/{self.max_turns} 題）"
                messages.append({"role": "user", "content": t.text + note})
        return messages

    def next_question(
        self,
        case: Case,
        stakeholder: Stakeholder,
        history: list[Turn],
        previous: list[Turn],
    ) -> str | None:
        """Return the next question, or None when the analyst ends the interview."""
        messages = self.build_messages(case, stakeholder, history, previous)
        text = self.llm.chat(messages, component="analyst", effort=self.effort).strip()
        if END_MARKER in text or not text:
            return None
        return text
