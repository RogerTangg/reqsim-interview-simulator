"""Load project settings from config.yaml and secrets from .env."""

from __future__ import annotations

from pathlib import Path

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field

DEFAULT_CONFIG_PATH = Path("config.yaml")


class InterviewConfig(BaseModel):
    max_turns_per_stakeholder: int = Field(12, ge=1)
    persona_max_chars: int = Field(120, ge=1)


class BudgetConfig(BaseModel):
    per_run_usd: float = Field(1.0, gt=0)
    total_usd: float = Field(10.0, gt=0)


class PathsConfig(BaseModel):
    cases_dir: Path = Path("cases")
    runs_dir: Path = Path("runs")
    results_dir: Path = Path("results")


class Settings(BaseModel):
    model: str
    judge_model: str
    # Per-component reasoning effort (low/medium/high); missing = provider default.
    effort: dict[str, str] = Field(default_factory=dict)
    interview: InterviewConfig = Field(default_factory=InterviewConfig)
    budget: BudgetConfig = Field(default_factory=BudgetConfig)
    paths: PathsConfig = Field(default_factory=PathsConfig)


def load_settings(path: Path = DEFAULT_CONFIG_PATH, *, load_env: bool = True) -> Settings:
    """Parse config.yaml into Settings; optionally load .env into os.environ."""
    if load_env:
        load_dotenv()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return Settings.model_validate(data)
