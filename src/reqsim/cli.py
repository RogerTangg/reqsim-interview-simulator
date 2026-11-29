"""ReqSim command-line interface."""

from __future__ import annotations

import typer

from reqsim import __version__

app = typer.Typer(help="ReqSim 需求訪談模擬器", no_args_is_help=True)


@app.callback()
def main() -> None:
    """ReqSim CLI."""


@app.command()
def version() -> None:
    """顯示版本。"""
    typer.echo(__version__)


if __name__ == "__main__":
    app()
