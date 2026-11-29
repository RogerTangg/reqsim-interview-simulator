"""Pydantic schemas for case files (spec §5.1)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Category = Literal["functional", "non_functional", "constraint", "business_rule"]
Difficulty = Literal["easy", "medium", "hard"]
TechLiteracy = Literal["low", "medium", "high"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Persona(_Strict):
    personality: str = Field(min_length=1)
    tech_literacy: TechLiteracy
    attitude: str = Field(min_length=1)


class HiddenRequirement(_Strict):
    id: str = Field(pattern=r"^R\d{2}$")
    content: str = Field(min_length=1)
    category: Category
    reveal_when: str = Field(min_length=1)
    reveal_keywords: list[str] = Field(default_factory=list)
    difficulty: Difficulty
    reveal_text: str = Field(min_length=1)
    # Marks requirements that only make sense when combining what several
    # stakeholders say (e.g. conflicting statements). See DECISIONS D5.
    cross_stakeholder: bool = False


class Stakeholder(_Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    name: str = Field(min_length=1)
    role: str = Field(min_length=1)
    persona: Persona
    public_info: str = Field(min_length=1)
    hidden_requirements: list[HiddenRequirement]


class Case(_Strict):
    case_id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
    title: str = Field(min_length=1)
    background: str = Field(min_length=1)
    interview_goal: str = Field(min_length=1)
    stakeholders: list[Stakeholder]

    def all_requirements(self) -> list[HiddenRequirement]:
        return [r for s in self.stakeholders for r in s.hidden_requirements]
