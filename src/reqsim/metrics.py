"""Metric definitions (spec §8)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Protocol


class _MatchLike(Protocol):
    found: bool


class _LeakLike(Protocol):
    stakeholder_id: str
    turn: int


def recall(matches: Sequence[_MatchLike]) -> float:
    """Found hidden requirements / total hidden requirements."""
    return sum(m.found for m in matches) / len(matches) if matches else 0.0


def precision(matches: Sequence[_MatchLike], n_extracted: int) -> float:
    """Matched extracted requirements / total extracted (0 when nothing was extracted)."""
    return sum(m.found for m in matches) / n_extracted if n_extracted else 0.0


def efficiency(recall_value: float, total_turns: int) -> float:
    """Recall per interview round."""
    return recall_value / total_turns if total_turns else 0.0


def leak_rate(leaks: Iterable[_LeakLike], n_persona_replies: int) -> float:
    """Persona replies containing at least one unrevealed requirement / all persona replies."""
    leaky = {(leak.stakeholder_id, leak.turn) for leak in leaks}
    return len(leaky) / n_persona_replies if n_persona_replies else 0.0


def recall_pass_k(found_by_run: Sequence[Mapping[str, bool]]) -> float:
    """Recall^k: share of hidden requirements found in *every* one of the k runs."""
    if not found_by_run:
        return 0.0
    ids = list(found_by_run[0])
    return sum(all(run[i] for run in found_by_run) for i in ids) / len(ids)


def recall_at_k(found_by_run: Sequence[Mapping[str, bool]]) -> float:
    """Recall@k: share of hidden requirements found in *at least one* of the k runs."""
    if not found_by_run:
        return 0.0
    ids = list(found_by_run[0])
    return sum(any(run[i] for run in found_by_run) for i in ids) / len(ids)
