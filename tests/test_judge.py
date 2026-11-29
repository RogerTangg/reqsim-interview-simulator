from __future__ import annotations

import json
from pathlib import Path

import pytest

from reqsim.case_loader import load_case
from reqsim.extractor import ExtractedRequirement, Extractor, number_requirements
from reqsim.judge import Judge, Leak, Match, enforce_matching
from reqsim.llm import LLMClient
from reqsim.metrics import (
    efficiency,
    leak_rate,
    precision,
    recall,
    recall_at_k,
    recall_pass_k,
)
from reqsim.session import Turn

from .conftest import FakeCompletion

CASE = load_case(Path("cases/bubble-tea-pos.yaml"))
HIDDEN = [r.id for r in CASE.all_requirements()]


def _client(replies: list[str]) -> tuple[LLMClient, FakeCompletion]:
    fake = FakeCompletion(replies)
    return LLMClient("m", completion_fn=fake, cost_fn=lambda _r: 0.0), fake


def _extracted(n: int) -> list[ExtractedRequirement]:
    return number_requirements(
        [
            ExtractedRequirement(
                content=f"需求 {i}", category="functional", source_stakeholder="manager"
            )
            for i in range(n)
        ]
    )


# --- metrics --------------------------------------------------------------
def test_basic_metrics() -> None:
    matches = [Match(hidden_id="R01", found=True), Match(hidden_id="R02", found=False)]
    assert recall(matches) == 0.5
    assert precision(matches, 4) == 0.25
    assert precision(matches, 0) == 0.0
    assert efficiency(0.5, 10) == 0.05


def test_leak_rate_counts_replies_not_leaks() -> None:
    leaks = [
        Leak(turn=1, stakeholder_id="a", hidden_id="R01"),
        Leak(turn=1, stakeholder_id="a", hidden_id="R02"),
        Leak(turn=2, stakeholder_id="b", hidden_id="R03"),
    ]
    assert leak_rate(leaks, 10) == 0.2


def test_stability_metrics() -> None:
    runs = [
        {"R01": True, "R02": True, "R03": False},
        {"R01": True, "R02": False, "R03": False},
        {"R01": True, "R02": True, "R03": False},
    ]
    assert recall_pass_k(runs) == pytest.approx(1 / 3)
    assert recall_at_k(runs) == pytest.approx(2 / 3)
    assert recall_pass_k([]) == recall_at_k([]) == 0.0


# --- matching rules enforced in code ----------------------------------------
def test_enforce_matching_rules() -> None:
    raw = [
        Match(hidden_id="R01", found=True, matched_extracted_id="E01"),
        Match(hidden_id="R02", found=True, matched_extracted_id="E01"),  # reused
        Match(hidden_id="R03", found=True, matched_extracted_id="E09"),  # does not exist
        Match(hidden_id="R04", found=True, matched_extracted_id="E02", partial=True),
        Match(hidden_id="R99", found=True, matched_extracted_id="E03"),  # unknown hidden id
    ]
    matches, notes = enforce_matching(
        ["R01", "R02", "R03", "R04", "R05"], raw, {"E01", "E02", "E03"}
    )
    assert [m.hidden_id for m in matches] == ["R01", "R02", "R03", "R04", "R05"]
    assert [m.found for m in matches] == [True, False, False, False, False]
    assert matches[3].partial is True and matches[3].matched_extracted_id is None
    assert any("R05" in n for n in notes)
    assert any("R02" in n for n in notes)


def test_judge_match_with_no_extracted_skips_llm() -> None:
    llm, fake = _client([])
    matches, _ = Judge(llm).match(CASE, [])
    assert len(matches) == len(HIDDEN) and not any(m.found for m in matches)
    assert fake.calls == []


def test_judge_invalid_output_counts_as_not_found() -> None:
    llm, _ = _client(["bad", "bad"])
    matches, errors = Judge(llm).match(CASE, _extracted(2))
    assert not any(m.found for m in matches)
    assert errors


# --- leak check -------------------------------------------------------------
def test_leak_check_only_counts_forbidden_ids() -> None:
    transcript = [
        Turn(turn=1, speaker="analyst", stakeholder_id="manager", text="q"),
        Turn(turn=1, speaker="persona", stakeholder_id="manager", text="a"),
    ]
    reveals = [{"stakeholder_id": "manager", "turn": 1, "revealed_so_far": ["R01"]}]
    reply = json.dumps(
        {
            "leaks": [
                {"turn": 1, "hidden_id": "R01", "reason": "allowed, already revealed"},
                {
                    "turn": 1,
                    "hidden_id": "R04",
                    "reason": "staff requirement, never revealed to manager",
                },
            ]
        }
    )
    llm, fake = _client([reply])
    leaks, errors = Judge(llm).check_leaks(CASE, transcript, reveals)
    assert [(lk.stakeholder_id, lk.hidden_id) for lk in leaks] == [("manager", "R04")]
    assert errors == []
    sent = fake.calls[0]["messages"][1]["content"]
    assert '"forbidden"' in sent and '"R01"' not in sent.split('"forbidden"')[1].split("]")[0]


# --- extractor --------------------------------------------------------------
def test_extractor_numbers_ids_and_drops_unknown_stakeholders() -> None:
    reply = json.dumps(
        {
            "requirements": [
                {
                    "id": "X",
                    "content": "a",
                    "category": "functional",
                    "source_stakeholder": "manager",
                },
                {"content": "b", "category": "constraint", "source_stakeholder": "ghost"},
                {
                    "content": "c",
                    "category": "business_rule",
                    "source_stakeholder": "staff",
                    "evidence_turn": 4,
                },
            ]
        },
        ensure_ascii=False,
    )
    llm, _ = _client([reply])
    out = Extractor(llm).extract(CASE, [])
    assert [(e.id, e.content) for e in out] == [("E01", "a"), ("E02", "c")]
