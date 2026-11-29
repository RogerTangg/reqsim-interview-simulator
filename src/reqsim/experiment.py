"""Batch experiment: cases x strategies x reps, with cost estimate and budget stop (spec §9)."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from reqsim.llm import BudgetExceededError, LLMClient
from reqsim.models import Case

RunFn = Callable[[Case, str, int, LLMClient], Path]


@dataclass(frozen=True)
class Cell:
    case_id: str
    strategy: str
    rep: int


def plan(case_ids: list[str], strategies: list[str], reps: int) -> list[Cell]:
    return [Cell(c, s, r) for c in case_ids for s in strategies for r in range(1, reps + 1)]


def completed_cells(runs_dir: Path) -> set[Cell]:
    """Cells that already have a judged run in runs_dir (allows resuming)."""
    done: set[Cell] = set()
    for judgement in runs_dir.glob("*__*__*__*/judgement.json"):
        case_id, strategy, rep, _ = judgement.parent.name.split("__")
        done.add(Cell(case_id, strategy, int(rep)))
    return done


def run_cost(run_dir: Path) -> float:
    usage = json.loads((run_dir / "usage.json").read_text(encoding="utf-8"))
    return float(usage.get("total_cost_usd", 0.0))


def estimate_cost_per_run(sample_dir: Path) -> float | None:
    """Mean cost of fully judged runs under sample_dir (trial runs), or None if there are none."""
    costs = [run_cost(j.parent) for j in sample_dir.glob("*__*__*__*/judgement.json")]
    return sum(costs) / len(costs) if costs else None


@dataclass
class ExperimentResult:
    finished: list[Path]
    skipped: list[Cell]
    failed: list[tuple[Cell, str]]
    spent_usd: float
    stopped_for_budget: bool


def run_experiment(
    cells: list[Cell],
    cases: dict[str, Case],
    *,
    runs_dir: Path,
    total_budget_usd: float,
    est_cost_per_run: float,
    make_llm: Callable[[], LLMClient],
    run_fn: RunFn,
    progress: Callable[[str], None] = lambda _m: None,
) -> ExperimentResult:
    """Run every missing cell sequentially; stop before the total budget would be exceeded."""
    done = completed_cells(runs_dir)
    result = ExperimentResult([], [c for c in cells if c in done], [], 0.0, False)
    todo = [c for c in cells if c not in done]
    for i, cell in enumerate(todo, start=1):
        if result.spent_usd + est_cost_per_run > total_budget_usd:
            progress(f"預算即將超過上限（已花 US${result.spent_usd:.4f}），停止。")
            result.stopped_for_budget = True
            break
        progress(f"[{i}/{len(todo)}] {cell.case_id} / {cell.strategy} / rep {cell.rep}")
        llm = make_llm()
        try:
            run_dir = run_fn(cases[cell.case_id], cell.strategy, cell.rep, llm)
            result.finished.append(run_dir)
        except BudgetExceededError as exc:
            result.failed.append((cell, f"單次預算超過上限：{exc}"))
        except Exception as exc:  # keep finished runs; report and continue
            result.failed.append((cell, f"{type(exc).__name__}: {exc}"))
        result.spent_usd += llm.total_cost
        progress(f"    累計 US${result.spent_usd:.4f}")
    return result
