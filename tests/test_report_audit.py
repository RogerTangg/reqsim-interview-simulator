"""Report/audit tests on synthetic run directories built in tmp_path (never in runs/)."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from reqsim.audit import (
    AuditRow,
    agreement_stats,
    cohens_kappa,
    collect_items,
    read_audit,
    run_audit,
    sample_items,
)
from reqsim.case_loader import load_cases
from reqsim.report import generate_report, load_records

CASES = load_cases(Path("cases"))


def _write_run(root: Path, case_id: str, strategy: str, rep: int, found: set[str]) -> Path:
    run_id = f"{case_id}__{strategy}__{rep}__20261201T00000{rep}Z"
    d = root / run_id
    d.mkdir(parents=True)
    hidden = [h.id for h in CASES[case_id].all_requirements()]
    sid = CASES[case_id].stakeholders[0].id
    matches = [
        {
            "hidden_id": h,
            "found": h in found,
            "matched_extracted_id": f"E{i:02d}" if h in found else None,
            "partial": False,
            "reason": "r",
        }
        for i, h in enumerate(hidden, start=1)
    ]
    extracted = [
        {
            "id": f"E{i:02d}",
            "content": f"c{i}",
            "category": "functional",
            "source_stakeholder": sid,
            "evidence_turn": 1,
        }
        for i in range(1, 6)
    ]
    judgement = {
        "run_id": run_id,
        "matches": matches,
        "unmatched_extracted": [],
        "recall": len(found) / len(hidden),
        "precision": len(found) / 5,
        "leak_rate": 0.1,
        "leaks": [{"turn": 1, "stakeholder_id": sid, "hidden_id": "R09", "reason": "x"}],
        "persona_replies": 10,
        "errors": [],
    }
    files = {
        "config.json": {
            "run_id": run_id,
            "case_id": case_id,
            "strategy": strategy,
            "rep": rep,
            "git_commit": "abc1234def",
        },
        "usage.json": {"total_cost_usd": 0.04, "total_tokens": 1000},
        "extracted.json": extracted,
        "judgement.json": judgement,
    }
    for name, data in files.items():
        (d / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    turns = [
        {"turn": 1, "speaker": sp, "stakeholder_id": sid, "text": "t"}
        for sp in ("analyst", "persona")
    ]
    (d / "transcript.jsonl").write_text("\n".join(json.dumps(t) for t in turns), encoding="utf-8")
    reveal = {"turn": 1, "stakeholder_id": sid, "triggered": sorted(found), "revealed_so_far": []}
    (d / "reveals.jsonl").write_text(json.dumps(reveal), encoding="utf-8")
    return d


@pytest.fixture
def runs(tmp_path: Path) -> Path:
    root = tmp_path / "runs"
    _write_run(root, "bubble-tea-pos", "S1", 1, {"R01", "R02"})
    _write_run(root, "bubble-tea-pos", "S1", 2, {"R01"})
    _write_run(root, "bubble-tea-pos", "S2", 1, {"R01", "R07", "R10"})
    _write_run(root, "bubble-tea-pos", "S2", 2, {"R01", "R07", "R10"})
    (root / "scratch" / "ignored__S1__1__x").mkdir(parents=True)
    return root


def test_load_records(runs: Path) -> None:
    records = load_records(runs)
    assert len(records) == 4
    assert records[0].turns == 1 and records[0].leaky_replies == 1


def test_generate_report_outputs(runs: Path, tmp_path: Path) -> None:
    results = tmp_path / "results"
    paths = generate_report(runs, results, CASES)
    names = {p.name for p in paths}
    assert {
        "runs.csv",
        "requirements.csv",
        "summary.md",
        "fig1_recall_precision.png",
        "fig2_stability.png",
        "fig3_difficulty_category.png",
        "fig4_cost_vs_recall.png",
    } == names
    for p in paths:
        assert p.stat().st_size > 0
    with (results / "runs.csv").open(encoding="utf-8") as f:
        assert len(list(csv.DictReader(f))) == 4
    with (results / "requirements.csv").open(encoding="utf-8") as f:
        assert len(list(csv.DictReader(f))) == 40  # 4 runs x 10 hidden requirements
    summary = (results / "summary.md").read_text(encoding="utf-8")
    # S1: R01 found in both reps, R02 once -> Recall@2 = 0.2, Recall^2 = 0.1
    assert "| S1 | 0.20 | 0.10 | 0.10 |" in summary
    # S2 found both cross-stakeholder requirements (R07, R10) in every run
    assert "| S2 | 100% |" in summary
    assert "尚未進行人工抽查" in summary
    assert "10.0%" in summary  # leak rate 4/40
    assert "未揭露卻被判定找到：** 0/9 筆" in summary  # synthetic runs reveal what they find


def test_generate_report_without_runs(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        generate_report(tmp_path / "none", tmp_path / "results", CASES)


def test_cohens_kappa() -> None:
    assert cohens_kappa([True, False, True, False], [True, False, True, False]) == 1.0
    assert cohens_kappa([True, True], [True, True]) == 1.0
    assert cohens_kappa([True, False, True, False], [False, True, False, True]) == -1.0
    assert cohens_kappa([], []) == 0.0


def test_audit_flow_resume_and_stats(runs: Path, tmp_path: Path) -> None:
    items = collect_items(runs, CASES)
    assert len(items) == 40
    chosen = sample_items(items, 0.2, seed=1)
    assert len(chosen) == 8 and chosen == sample_items(items, 0.2, seed=1)
    out = tmp_path / "audit.csv"
    answers = iter(["y", "x", "n", "q"])  # "x" is invalid and asked again
    run_audit(chosen, out, ask=lambda _p: next(answers), echo=lambda _m: None)
    rows = read_audit(out)
    assert [r.human_agree for r in rows] == [True, False]
    assert rows[1].human_found is (not rows[1].judge_found)
    rows = run_audit(chosen, out, ask=lambda _p: "y", echo=lambda _m: None)
    assert len(rows) == 8
    st = agreement_stats(rows)
    assert st["agreement"] == pytest.approx(7 / 8)


def test_summary_includes_audit(runs: Path, tmp_path: Path) -> None:
    results = tmp_path / "results"
    results.mkdir()
    rows = [AuditRow("r", f"R0{i}", True, False, i != 0, i != 0) for i in range(5)]
    from reqsim.audit import append_audit

    for r in rows:
        append_audit(results / "audit.csv", r)
    generate_report(runs, results, CASES)
    summary = (results / "summary.md").read_text(encoding="utf-8")
    assert "評分一致率（人工抽查）：** 80.0%（n=5）" in summary


def test_report_keeps_handwritten_interpretation(runs: Path, tmp_path: Path) -> None:
    results = tmp_path / "results"
    generate_report(runs, results, CASES)
    summary = results / "summary.md"
    text = summary.read_text(encoding="utf-8")
    summary.write_text(
        text.replace("<!-- 請在此撰寫", "我的解讀：S2 最好。\n<!-- 請在此撰寫"), "utf-8"
    )
    generate_report(runs, results, CASES)
    assert "我的解讀：S2 最好。" in summary.read_text(encoding="utf-8")
