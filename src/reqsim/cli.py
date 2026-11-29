"""ReqSim command-line interface."""

from __future__ import annotations

from pathlib import Path

import typer

from reqsim import __version__
from reqsim.analyst_agent import available_strategies
from reqsim.case_loader import load_cases, validate_file
from reqsim.config import load_settings
from reqsim.interview import run_single
from reqsim.llm import LLMClient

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


if __name__ == "__main__":
    app()


@app.command()
def run(
    case: str = typer.Option(..., "--case", help="個案 id，例如 bubble-tea-pos"),
    strategy: str = typer.Option("S1", "--strategy", help="S1 / S2 / S3"),
    rep: int = typer.Option(1, "--rep", min=1, help="第幾次重複"),
    out: Path | None = typer.Option(None, "--out", help="輸出目錄，預設 runs/scratch"),  # noqa: B008
    config: Path = typer.Option(Path("config.yaml"), "--config"),  # noqa: B008
) -> None:
    """執行一次實驗模式的訪談。"""
    settings = load_settings(config)
    cases = load_cases(settings.paths.cases_dir)
    if case not in cases:
        typer.echo(f"找不到個案 {case}；可用：{', '.join(cases)}", err=True)
        raise typer.Exit(code=2)
    if strategy not in available_strategies():
        typer.echo(f"策略 {strategy} 尚未提供；可用：{', '.join(available_strategies())}", err=True)
        raise typer.Exit(code=2)
    llm = LLMClient(settings.model, budget_usd=settings.budget.per_run_usd)
    typer.echo(f"開始訪談：{case} / {strategy} / rep {rep}（模型 {settings.model}）")
    run_dir = run_single(
        cases[case],
        strategy,
        rep=rep,
        llm=llm,
        out_dir=out or settings.paths.runs_dir / "scratch",
        max_turns=settings.interview.max_turns_per_stakeholder,
        persona_max_chars=settings.interview.persona_max_chars,
        effort=settings.effort,
        progress=typer.echo,
    )
    summary = llm.usage_summary()
    typer.echo(
        f"完成：{run_dir}\n  呼叫 {len(summary['calls'])} 次，"
        f"{summary['total_tokens']} tokens，US${summary['total_cost_usd']:.4f}"
    )
