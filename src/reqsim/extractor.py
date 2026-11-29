"""Extractor: turn an interview transcript into a requirement list (spec §6.5)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from reqsim.llm import LLMClient
from reqsim.models import Case, Category
from reqsim.prompts import render
from reqsim.session import Turn


class ExtractedRequirement(BaseModel):
    id: str = ""
    content: str = Field(min_length=1)
    category: Category
    source_stakeholder: str
    evidence_turn: int | None = None


class _ExtractorOutput(BaseModel):
    requirements: list[ExtractedRequirement]


def format_transcript(case: Case, transcript: list[Turn]) -> str:
    names = {s.id: f"{s.name}（id: {s.id}，{s.role}）" for s in case.stakeholders}
    lines: list[str] = []
    current = None
    for t in transcript:
        if t.stakeholder_id != current:
            current = t.stakeholder_id
            lines.append(f"\n### 受訪者：{names[current]}")
        who = "分析師" if t.speaker == "analyst" else "受訪者"
        lines.append(f"#{t.turn} {who}：{t.text}")
    return "\n".join(lines).strip()


def number_requirements(reqs: list[ExtractedRequirement]) -> list[ExtractedRequirement]:
    """Assign E01, E02, ... in code so ids are always well-formed and unique."""
    return [r.model_copy(update={"id": f"E{i:02d}"}) for i, r in enumerate(reqs, start=1)]


class Extractor:
    def __init__(self, llm: LLMClient, *, effort: str | None = None) -> None:
        self.llm = llm
        self.effort = effort

    def extract(self, case: Case, transcript: list[Turn]) -> list[ExtractedRequirement]:
        user = (
            f"## 個案\n{case.title}：{case.background.strip()}\n訪談目標：{case.interview_goal}\n\n"
            f"## 逐字稿\n{format_transcript(case, transcript)}"
        )
        messages = [
            {"role": "system", "content": render("extractor")},
            {"role": "user", "content": user},
        ]
        out = self.llm.chat_json(
            messages, _ExtractorOutput, component="extractor", effort=self.effort, retries=2
        )
        valid_ids = {s.id for s in case.stakeholders}
        kept = [r for r in out.requirements if r.source_stakeholder in valid_ids]
        return number_requirements(kept)
