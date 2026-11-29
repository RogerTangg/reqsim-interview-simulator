"""ReqSim command-line interface."""

from __future__ import annotations

from pathlib import Path

import typer

from reqsim import __version__
from reqsim.case_loader import validate_file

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
