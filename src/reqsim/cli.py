"""ReqSim command-line interface."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import typer

from reqsim import __version__
from reqsim.analyst_agent import available_strategies
from reqsim.audit import agreement_stats, collect_items, run_audit, sample_items
from reqsim.case_loader import load_cases, validate_file
from reqsim.config import Settings, load_settings
from reqsim.experiment import RunFn, completed_cells, estimate_cost_per_run, plan, run_experiment
from reqsim.interview import rejudge, run_single
from reqsim.llm import LLMClient
from reqsim.models import Case
from reqsim.report import generate_report

app = typer.Typer(help="ReqSim 需求訪談模擬器", no_args_is_help=True)


@app.callback()
def main() -> None:
    """ReqSim CLI."""


@app.command()
def version() -> None:
    """顯示版本。"""
    typer.echo(__version__)


@app.command()
def validate(
    paths: list[Path] = typer.Argument(..., help="個案 YAML 檔案"),  # noqa: B008
) -> None:
    """驗證個案 YAML 是否符合格式與撰寫規則（§5.2）。"""
    failed = False
    for path in paths:
        report = validate_file(path)
        status = "通過" if report.ok else "未通過"
        typer.echo(f"[{status}] {path}")
        for err in report.errors:
            typer.echo(f"  ✗ {err}")
        for warn in report.warnings:
            typer.echo(f"  ! {warn}")
        failed = failed or not report.ok
    if failed:
        raise typer.Exit(code=1)


def _single_run_fn(settings: Settings, out_dir: Path, echo: Callable[[str], None]) -> RunFn:
    def fn(case: Case, strategy: str, rep: int, llm: LLMClient) -> Path:
        return run_single(
            case,
            strategy,
            rep=rep,
            llm=llm,
            out_dir=out_dir,
            max_turns=settings.interview.max_turns_per_stakeholder,
            persona_max_chars=settings.interview.persona_max_chars,
            effort=settings.effort,
            judge_model=settings.judge_model,
            progress=echo,
        )

    return fn


def _print_judgement(run_dir: Path) -> None:
    j = json.loads((run_dir / "judgement.json").read_text(encoding="utf-8"))
    found = [m["hidden_id"] for m in j["matches"] if m["found"]]
    typer.echo(
        f"  Recall {j['recall']:.2f}，Precision {j['precision']:.2f}，"
        f"洩漏率 {j['leak_rate']:.2%}；找到 {found}"
    )
    for err in j.get("errors", []):
        typer.echo(f"  ! {err}")


def _resolve_list(value: str, available: list[str], what: str) -> list[str]:
    items = available if value == "all" else [v.strip() for v in value.split(",") if v.strip()]
    unknown = [i for i in items if i not in available]
    if unknown:
        typer.echo(f"未知的{what}：{unknown}；可用：{available}", err=True)
        raise typer.Exit(code=2)
    return items


@app.command()
def run(
    case: str = typer.Option(..., "--case", help="個案 id，例如 bubble-tea-pos"),
    strategy: str = typer.Option("S1", "--strategy", help="S1 / S2 / S3"),
    rep: int = typer.Option(1, "--rep", min=1, help="第幾次重複"),
    out: Path | None = typer.Option(None, "--out", help="輸出目錄，預設 runs/scratch"),  # noqa: B008
    config: Path = typer.Option(Path("config.yaml"), "--config"),  # noqa: B008
) -> None:
    """執行一次完整流程：訪談 → 整理需求 → 評分。"""
    settings = load_settings(config)
    cases = load_cases(settings.paths.cases_dir)
    (case_id,) = _resolve_list(case, list(cases), "個案")
    (strategy_id,) = _resolve_list(strategy, available_strategies(), "策略")
    llm = LLMClient(settings.model, budget_usd=settings.budget.per_run_usd)
    typer.echo(f"開始：{case_id} / {strategy_id} / rep {rep}（模型 {settings.model}）")
    out_dir = out or settings.paths.runs_dir / "scratch"
    run_dir = _single_run_fn(settings, out_dir, typer.echo)(cases[case_id], strategy_id, rep, llm)
    summary = llm.usage_summary()
    typer.echo(
        f"完成：{run_dir}\n  呼叫 {len(summary['calls'])} 次，"
        f"{summary['total_tokens']} tokens，US${summary['total_cost_usd']:.4f}"
    )
    _print_judgement(run_dir)


@app.command()
def judge(
    run_dir: Path = typer.Argument(..., help="執行紀錄目錄 runs/<run_id>"),  # noqa: B008
    config: Path = typer.Option(Path("config.yaml"), "--config"),  # noqa: B008
) -> None:
    """用既有的 extracted.json 重新評分一次執行。"""
    settings = load_settings(config)
    case_id = run_dir.name.split("__")[0]
    case_obj = load_cases(settings.paths.cases_dir)[case_id]
    llm = LLMClient(settings.judge_model, budget_usd=settings.budget.per_run_usd)
    rejudge(
        run_dir,
        case_obj,
        llm,
        judge_model=settings.judge_model,
        effort=settings.effort.get("judge"),
    )
    typer.echo(f"重新評分完成（US${llm.total_cost:.4f}）")
    _print_judgement(run_dir)


@app.command()
def experiment(
    cases_opt: str = typer.Option("all", "--cases", help="all 或逗號分隔的個案 id"),
    strategies: str = typer.Option("all", "--strategies", help="all 或例如 S1,S2"),
    reps: int = typer.Option(3, "--reps", min=1),
    yes: bool = typer.Option(False, "--yes", help="略過成本確認"),
    config: Path = typer.Option(Path("config.yaml"), "--config"),  # noqa: B008
) -> None:
    """批次執行實驗矩陣（預設 3 個案 × 3 策略 × 3 次），結果寫入 runs/。"""
    settings = load_settings(config)
    cases = load_cases(settings.paths.cases_dir)
    case_ids = _resolve_list(cases_opt, list(cases), "個案")
    strategy_ids = _resolve_list(strategies, available_strategies(), "策略")
    runs_dir = settings.paths.runs_dir
    cells = plan(case_ids, strategy_ids, reps)
    todo = [c for c in cells if c not in completed_cells(runs_dir)]
    estimate = estimate_cost_per_run(runs_dir / "scratch")
    if estimate is None:
        typer.echo("找不到已評分的試跑紀錄，請先執行一次 `reqsim run` 估算成本。", err=True)
        raise typer.Exit(code=2)
    typer.echo(
        f"共 {len(cells)} 次，待執行 {len(todo)} 次；試跑平均 US${estimate:.4f}/次，"
        f"預估 US${estimate * len(todo):.2f}（總預算 US${settings.budget.total_usd:.2f}）"
    )
    if not todo:
        return
    if not yes and not typer.confirm("確定開始？"):
        raise typer.Exit(code=1)
    result = run_experiment(
        cells,
        cases,
        runs_dir=runs_dir,
        total_budget_usd=settings.budget.total_usd,
        est_cost_per_run=estimate,
        make_llm=lambda: LLMClient(settings.model, budget_usd=settings.budget.per_run_usd),
        run_fn=_single_run_fn(settings, runs_dir, lambda _m: None),
        progress=typer.echo,
    )
    typer.echo(
        f"完成 {len(result.finished)} 次、略過 {len(result.skipped)} 次、"
        f"失敗 {len(result.failed)} 次，花費 US${result.spent_usd:.4f}"
    )
    for cell, reason in result.failed:
        typer.echo(f"  ✗ {cell.case_id}/{cell.strategy}/{cell.rep}：{reason}")
    if result.failed or result.stopped_for_budget:
        raise typer.Exit(code=1)


@app.command()
def report(
    runs_dir: Path | None = typer.Option(None, "--runs-dir", help="預設為 config 的 runs/"),  # noqa: B008
    config: Path = typer.Option(Path("config.yaml"), "--config"),  # noqa: B008
) -> None:
    """彙總 runs/，產生 results/ 下的 CSV、4 張圖與 summary.md。"""
    settings = load_settings(config, load_env=False)
    cases = load_cases(settings.paths.cases_dir)
    try:
        paths = generate_report(
            runs_dir or settings.paths.runs_dir, settings.paths.results_dir, cases
        )
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from exc
    for p in paths:
        typer.echo(f"  {p}")


@app.command()
def audit(
    sample: float = typer.Option(0.2, "--sample", min=0.01, max=1.0, help="抽查比例"),
    seed: int = typer.Option(42, "--seed", help="抽樣亂數種子（固定才能續做）"),
    runs_dir: Path | None = typer.Option(None, "--runs-dir"),  # noqa: B008
    config: Path = typer.Option(Path("config.yaml"), "--config"),  # noqa: B008
) -> None:
    """人工抽查 Judge 的配對判斷，結果存到 results/audit.csv。"""
    settings = load_settings(config, load_env=False)
    cases = load_cases(settings.paths.cases_dir)
    items = collect_items(runs_dir or settings.paths.runs_dir, cases)
    if not items:
        typer.echo("沒有可抽查的評分結果。", err=True)
        raise typer.Exit(code=2)
    chosen = sample_items(items, sample, seed)
    typer.echo(f"共 {len(items)} 筆配對判斷，抽查 {len(chosen)} 筆（seed={seed}）。")
    out = settings.paths.results_dir / "audit.csv"
    rows = run_audit(chosen, out, ask=input, echo=typer.echo)
    st = agreement_stats(rows)
    typer.echo(
        f"\n已抽查 {int(st['n'])} 筆：一致率 {st['agreement']:.1%}，Cohen's κ = {st['kappa']:.2f}"
        f"（結果：{out}）"
    )


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8000, "--port"),
) -> None:
    """啟動教學模式的網頁伺服器（API＋已 build 的前端 web/dist）。"""
    import uvicorn

    from reqsim.api import create_app

    typer.echo(f"ReqSim 教學模式：http://{host}:{port}")
    uvicorn.run(create_app(), host=host, port=port)


if __name__ == "__main__":
    app()
