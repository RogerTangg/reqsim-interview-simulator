from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml
from typer.testing import CliRunner

from reqsim.case_loader import CaseLoadError, check_rules, load_case, load_cases, validate_file
from reqsim.cli import app
from reqsim.models import Case

CASES_DIR = Path("cases")
FIXTURE = Path("tests/fixtures/invalid_case.yaml")


def _req(i: int, difficulty: str, cross: bool = False) -> dict[str, Any]:
    return {
        "id": f"R{i:02d}",
        "content": f"需求內容 {i}",
        "category": "functional",
        "reveal_when": f"被問到第 {i} 個主題的工作流程",
        "difficulty": difficulty,
        "reveal_text": f"這是第 {i} 條需求的口語說法。",
        "cross_stakeholder": cross,
    }


def _stakeholder(sid: str, reqs: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "id": sid,
        "name": sid,
        "role": "角色",
        "persona": {"personality": "直接", "tech_literacy": "low", "attitude": "支持"},
        "public_info": "公開資訊。",
        "hidden_requirements": reqs,
    }


@pytest.fixture
def valid_data() -> dict[str, Any]:
    levels = ["easy", "medium", "hard"] * 3
    reqs = [_req(i + 1, d, cross=(i == 0)) for i, d in enumerate(levels)]
    return {
        "case_id": "demo-case",
        "title": "示範",
        "background": "背景說明。",
        "interview_goal": "目標",
        "stakeholders": [_stakeholder("a", reqs[:5]), _stakeholder("b", reqs[5:])],
    }


def _errors(data: dict[str, Any]) -> list[str]:
    return check_rules(Case.model_validate(data)).errors


@pytest.mark.parametrize("path", sorted(CASES_DIR.glob("*.yaml")), ids=lambda p: p.stem)
def test_project_cases_pass(path: Path) -> None:
    report = validate_file(path)
    assert report.ok, report.errors


def test_load_cases_indexes_by_id() -> None:
    cases = load_cases(CASES_DIR)
    assert set(cases) == {"bubble-tea-pos", "club-event-signup", "clinic-booking"}


def test_valid_base_passes(valid_data: dict[str, Any]) -> None:
    assert _errors(valid_data) == []


def test_requirement_count(valid_data: dict[str, Any]) -> None:
    valid_data["stakeholders"][1]["hidden_requirements"] = []
    errors = _errors(valid_data)
    assert any("隱藏需求應為" in e for e in errors)
    assert any("沒有任何隱藏需求" in e for e in errors)


def test_stakeholder_count(valid_data: dict[str, Any]) -> None:
    valid_data["stakeholders"] = valid_data["stakeholders"][:1]
    assert any("利害關係人應為" in e for e in _errors(valid_data))


def test_duplicate_ids(valid_data: dict[str, Any]) -> None:
    valid_data["stakeholders"][1]["hidden_requirements"][0]["id"] = "R01"
    valid_data["stakeholders"].append(copy.deepcopy(valid_data["stakeholders"][0]))
    valid_data["stakeholders"][2]["hidden_requirements"] = [_req(20, "easy")]
    errors = _errors(valid_data)
    assert any("需求 id 重複：R01" in e for e in errors)
    assert any("利害關係人 id 重複：a" in e for e in errors)


def test_difficulty_distribution(valid_data: dict[str, Any]) -> None:
    for s in valid_data["stakeholders"]:
        for r in s["hidden_requirements"]:
            r["difficulty"] = "easy"
    assert any("難度分布不均" in e for e in _errors(valid_data))


def test_cross_stakeholder_required(valid_data: dict[str, Any]) -> None:
    valid_data["stakeholders"][0]["hidden_requirements"][0]["cross_stakeholder"] = False
    assert any("cross_stakeholder" in e for e in _errors(valid_data))


@pytest.mark.parametrize("vague", ["被問到時", "被問到的時候", "問到相關問題時"])
def test_vague_reveal_when(valid_data: dict[str, Any], vague: str) -> None:
    valid_data["stakeholders"][0]["hidden_requirements"][1]["reveal_when"] = vague
    assert any("reveal_when 太籠統" in e for e in _errors(valid_data))


def test_leak_in_background_is_error(valid_data: dict[str, Any]) -> None:
    valid_data["background"] = "背景：需求內容 3，以及其他。"
    assert any("background 直接包含隱藏需求 R03" in e for e in _errors(valid_data))


def test_keyword_in_public_info_is_warning(valid_data: dict[str, Any]) -> None:
    valid_data["stakeholders"][0]["hidden_requirements"][0]["reveal_keywords"] = ["公開"]
    report = check_rules(Case.model_validate(valid_data))
    assert report.ok
    assert any("關鍵詞" in w for w in report.warnings)


def test_schema_errors_are_reported(tmp_path: Path, valid_data: dict[str, Any]) -> None:
    valid_data["stakeholders"][0]["hidden_requirements"][0]["category"] = "nice_to_have"
    valid_data["case_id"] = "Bad_ID"
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump(valid_data, allow_unicode=True), encoding="utf-8")
    with pytest.raises(CaseLoadError) as exc:
        load_case(path)
    assert "category" in str(exc.value)
    assert "case_id" in str(exc.value)


def test_invalid_fixture_lists_all_reasons() -> None:
    errors = validate_file(FIXTURE).errors
    expected = [
        "利害關係人應為",
        "隱藏需求應為",
        "需求 id 重複",
        "reveal_when 太籠統",
        "background 直接包含",
        "cross_stakeholder",
    ]
    for fragment in expected:
        assert any(fragment in e for e in errors), fragment


def test_cli_validate_exit_codes() -> None:
    runner = CliRunner()
    ok = runner.invoke(app, ["validate", *map(str, sorted(CASES_DIR.glob("*.yaml")))])
    assert ok.exit_code == 0, ok.output
    bad = runner.invoke(app, ["validate", str(FIXTURE)])
    assert bad.exit_code == 1
    assert "未通過" in bad.output
