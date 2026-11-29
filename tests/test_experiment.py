from __future__ import annotations

import json
from pathlib import Path

from reqsim.case_loader import load_cases
from reqsim.experiment import (
    Cell,
    completed_cells,
    estimate_cost_per_run,
    plan,
    run_experiment,
)
from reqsim.llm import BudgetExceededError, LLMClient
from reqsim.models import Case

CASES = load_cases(Path("cases"))


def _fake_run_dir(root: Path, cell: Cell, cost: float = 0.05) -> Path:
    d = root / f"{cell.case_id}__{cell.strategy}__{cell.rep}__20261201T000000Z"
    d.mkdir(parents=True)
    (d / "judgement.json").write_text("{}", encoding="utf-8")
    (d / "usage.json").write_text(json.dumps({"total_cost_usd": cost}), encoding="utf-8")
    return d


class SpendingLLM(LLMClient):
    def __init__(self, cost: float) -> None:
        super().__init__("m")
        self._fixed = cost

    @property
    def total_cost(self) -> float:
        return self._fixed


def test_plan_size() -> None:
    assert len(plan(["a", "b", "c"], ["S1", "S2", "S3"], 3)) == 27


def test_completed_and_estimate(tmp_path: Path) -> None:
    _fake_run_dir(tmp_path, Cell("bubble-tea-pos", "S1", 1), cost=0.02)
    _fake_run_dir(tmp_path, Cell("bubble-tea-pos", "S1", 2), cost=0.04)
    (tmp_path / "half__S1__1__x").mkdir()  # no judgement.json -> not completed
    assert completed_cells(tmp_path) == {
        Cell("bubble-tea-pos", "S1", 1),
        Cell("bubble-tea-pos", "S1", 2),
    }
    assert estimate_cost_per_run(tmp_path) == 0.03
    assert estimate_cost_per_run(tmp_path / "empty") is None


def test_run_experiment_skips_done_and_stops_on_budget(tmp_path: Path) -> None:
    cells = plan(["bubble-tea-pos"], ["S1"], 5)
    _fake_run_dir(tmp_path, cells[0])
    calls: list[Cell] = []

    def run_fn(case: Case, strategy: str, rep: int, llm: LLMClient) -> Path:
        cell = Cell(case.case_id, strategy, rep)
        calls.append(cell)
        return _fake_run_dir(tmp_path, cell)

    result = run_experiment(
        cells,
        CASES,
        runs_dir=tmp_path,
        total_budget_usd=0.25,
        est_cost_per_run=0.1,
        make_llm=lambda: SpendingLLM(0.1),
        run_fn=run_fn,
    )
    assert result.skipped == [cells[0]]
    assert len(calls) == 2  # 0.1 + 0.1, a third would exceed 0.25
    assert result.stopped_for_budget


def test_run_experiment_continues_after_failure(tmp_path: Path) -> None:
    cells = plan(["bubble-tea-pos"], ["S1"], 3)

    def run_fn(case: Case, strategy: str, rep: int, llm: LLMClient) -> Path:
        if rep == 1:
            raise BudgetExceededError("per-run cap")
        if rep == 2:
            raise RuntimeError("network")
        return _fake_run_dir(tmp_path, Cell(case.case_id, strategy, rep))

    result = run_experiment(
        cells,
        CASES,
        runs_dir=tmp_path,
        total_budget_usd=10,
        est_cost_per_run=0.1,
        make_llm=lambda: SpendingLLM(0.0),
        run_fn=run_fn,
    )
    assert [c.rep for c, _ in result.failed] == [1, 2]
    assert "單次預算" in result.failed[0][1]
    assert len(result.finished) == 1
