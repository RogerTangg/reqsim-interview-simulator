"""Interview state: transcript and the code-controlled record of revealed requirements."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from reqsim.models import Case, HiddenRequirement

Speaker = Literal["analyst", "persona"]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Turn(BaseModel):
    turn: int  # 1-based question number within this stakeholder's interview
    speaker: Speaker
    stakeholder_id: str
    text: str
    timestamp: str = Field(default_factory=_now)


class RevealResult(BaseModel):
    triggered: list[str] = Field(default_factory=list)
    reasons: dict[str, str] = Field(default_factory=dict)


class InterviewSession:
    """Holds the transcript and which hidden requirements have been revealed.

    The set of revealed requirements is the *only* channel through which
    hidden-requirement text can reach the persona (spec §1.4, §6.2).
    """

    def __init__(self, case: Case, run_dir: Path | None = None) -> None:
        self.case = case
        self.run_dir = run_dir
        self.transcript: list[Turn] = []
        self.reveal_log: list[dict[str, Any]] = []
        self._revealed: dict[str, list[str]] = {s.id: [] for s in case.stakeholders}
        self._reqs = {s.id: {r.id: r for r in s.hidden_requirements} for s in case.stakeholders}
        if run_dir is not None:
            run_dir.mkdir(parents=True, exist_ok=True)

    # --- queries -------------------------------------------------------
    def turns_for(self, stakeholder_id: str) -> list[Turn]:
        return [t for t in self.transcript if t.stakeholder_id == stakeholder_id]

    def question_count(self, stakeholder_id: str) -> int:
        return sum(1 for t in self.turns_for(stakeholder_id) if t.speaker == "analyst")

    def revealed_ids(self, stakeholder_id: str) -> list[str]:
        return list(self._revealed[stakeholder_id])

    def revealed(self, stakeholder_id: str) -> list[HiddenRequirement]:
        return [self._reqs[stakeholder_id][rid] for rid in self._revealed[stakeholder_id]]

    def unrevealed(self, stakeholder_id: str) -> list[HiddenRequirement]:
        done = set(self._revealed[stakeholder_id])
        return [r for rid, r in self._reqs[stakeholder_id].items() if rid not in done]

    # --- mutations -----------------------------------------------------
    def add_turn(self, speaker: Speaker, stakeholder_id: str, text: str) -> Turn:
        if speaker == "analyst":
            number = self.question_count(stakeholder_id) + 1
        else:
            number = self.question_count(stakeholder_id)
        turn = Turn(turn=number, speaker=speaker, stakeholder_id=stakeholder_id, text=text)
        self.transcript.append(turn)
        self._append_jsonl("transcript.jsonl", turn.model_dump())
        return turn

    def apply_reveal(
        self,
        stakeholder_id: str,
        question: str,
        result: RevealResult,
        error: str | None = None,
    ) -> list[str]:
        """Mark triggered requirements as revealed; returns the newly revealed ids.

        Ids that are unknown or already revealed are dropped here, in code,
        regardless of what the judge returned.
        """
        pending = {r.id for r in self.unrevealed(stakeholder_id)}
        new = [rid for rid in dict.fromkeys(result.triggered) if rid in pending]
        self._revealed[stakeholder_id].extend(new)
        entry = {
            "turn": self.question_count(stakeholder_id),
            "stakeholder_id": stakeholder_id,
            "question": question,
            "candidates": sorted(pending),
            "triggered": new,
            "reasons": {rid: result.reasons.get(rid, "") for rid in new},
            "ignored": [rid for rid in result.triggered if rid not in new],
            "error": error,
            "revealed_so_far": self.revealed_ids(stakeholder_id),
            "timestamp": _now(),
        }
        self.reveal_log.append(entry)
        self._append_jsonl("reveals.jsonl", entry)
        return new

    def _append_jsonl(self, name: str, record: dict[str, Any]) -> None:
        if self.run_dir is None:
            return
        with (self.run_dir / name).open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
