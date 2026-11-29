"""Prompt templates (Markdown, `string.Template` placeholders)."""

from __future__ import annotations

from pathlib import Path
from string import Template

PROMPTS_DIR = Path(__file__).parent


def render(template: str, /, **values: object) -> str:
    """Render prompts/<template>.md, failing loudly on missing placeholders."""
    text = (PROMPTS_DIR / f"{template}.md").read_text(encoding="utf-8")
    return Template(text).substitute({k: str(v) for k, v in values.items()}).strip()
