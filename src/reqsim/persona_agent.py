"""PersonaAgent: plays a stakeholder who only knows revealed requirements (spec §6.3)."""

from __future__ import annotations

import re

from reqsim.llm import LLMClient, Messages
from reqsim.models import Case, HiddenRequirement, Stakeholder
from reqsim.prompts import render
from reqsim.session import Turn

_SENTENCE_END = re.compile(r"[。！？!?…]")
# Short stage directions such as "（想了想）" or a leading "陳店長：" speaker label.
_STAGE_DIRECTION = re.compile(r"[（(][^）)\n]{1,30}[）)]")
_BLANK_LINES = re.compile(r"\n\s*\n+")
_LITERACY = {"low": "不太熟悉", "medium": "普通", "high": "很熟悉"}


def clean_reply(text: str, speaker_name: str) -> str:
    """Strip stage directions and speaker labels the model sometimes adds."""
    text = _STAGE_DIRECTION.sub("", text).strip()
    for prefix in (f"{speaker_name}：", f"{speaker_name}:"):
        if text.startswith(prefix):
            text = text[len(prefix) :].strip()
    return _BLANK_LINES.sub("\n", text)


def truncate_reply(text: str, max_chars: int) -> str:
    """Enforce the reply length limit in code, cutting at a sentence end if possible."""
    text = text.strip()
    if len(text) <= max_chars:
        return text
    head = text[:max_chars]
    ends = [m.end() for m in _SENTENCE_END.finditer(head)]
    return head[: ends[-1]] if ends else head


def build_system_prompt(
    case: Case,
    stakeholder: Stakeholder,
    revealed: list[HiddenRequirement],
    newly_revealed: set[str],
    max_chars: int,
) -> str:
    earlier = [r for r in revealed if r.id not in newly_revealed]
    new = [r for r in revealed if r.id in newly_revealed]
    none = "（沒有）"
    revealed_block = "\n".join(f"- {r.reveal_text}" for r in earlier) or none
    new_block = "\n".join(f"- {r.reveal_text}" for r in new) or none
    if stakeholder.persona.tech_literacy == "high":
        jargon_rule = "可以使用一般的科技用語。"
    else:
        jargon_rule = "不要使用「需求」「功能規格」「系統分析」這類專業用語。"
    persona = stakeholder.persona
    return render(
        "persona",
        name=stakeholder.name,
        role=stakeholder.role,
        personality=persona.personality,
        tech_literacy=_LITERACY[persona.tech_literacy],
        attitude=persona.attitude,
        background=case.background.strip(),
        public_info=stakeholder.public_info,
        revealed=revealed_block,
        new_revealed=new_block,
        jargon_rule=jargon_rule,
        max_chars=max_chars,
    )


class PersonaAgent:
    def __init__(self, llm: LLMClient, *, max_chars: int = 120, effort: str | None = None) -> None:
        self.llm = llm
        self.max_chars = max_chars
        self.effort = effort

    def build_messages(
        self,
        case: Case,
        stakeholder: Stakeholder,
        revealed: list[HiddenRequirement],
        newly_revealed: set[str],
        history: list[Turn],
        question: str,
    ) -> Messages:
        """Messages contain only public info, revealed reveal_text and this stakeholder's chat."""
        messages: Messages = [
            {
                "role": "system",
                "content": build_system_prompt(
                    case, stakeholder, revealed, newly_revealed, self.max_chars
                ),
            }
        ]
        for t in history:
            role = "user" if t.speaker == "analyst" else "assistant"
            messages.append({"role": role, "content": t.text})
        messages.append({"role": "user", "content": question})
        return messages

    def reply(
        self,
        case: Case,
        stakeholder: Stakeholder,
        revealed: list[HiddenRequirement],
        newly_revealed: set[str],
        history: list[Turn],
        question: str,
    ) -> str:
        messages = self.build_messages(
            case, stakeholder, revealed, newly_revealed, history, question
        )
        text = self.llm.chat(messages, component="persona", effort=self.effort)
        return truncate_reply(clean_reply(text, stakeholder.name), self.max_chars)
