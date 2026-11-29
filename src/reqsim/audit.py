"""Human audit of Judge decisions: agreement rate and Cohen's kappa (spec §6.7)."""

from __future__ import annotations

import csv
import json
import random
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from reqsim.models import Case

AUDIT_COLUMNS = [
    "run_id",
    "hidden_id",
    "judge_found",
    "judge_partial",
    "human_agree",
    "human_found",
]


@dataclass
class AuditItem:
    run_id: str
    hidden_id: str
    hidden_content: str
    judge_found: bool
    judge_partial: bool
    matched_content: str
    reason: str


@dataclass
class AuditRow:
    run_id: str
    hidden_id: str
    judge_found: bool
    judge_partial: bool
    human_agree: bool
    human_found: bool


def collect_items(runs_dir: Path, cases: dict[str, Case]) -> list[AuditItem]:
    items = []
    for jpath in sorted(runs_dir.glob("*__*__*__*/judgement.json")):
        judgement = json.loads(jpath.read_text(encoding="utf-8"))
        extracted = {
            e["id"]: e["content"]
            for e in json.loads((jpath.parent / "extracted.json").read_text(encoding="utf-8"))
        }
        case = cases[jpath.parent.name.split("__")[0]]
        hidden = {h.id: h.content for h in case.all_requirements()}
        for m in judgement["matches"]:
            eid = m.get("matched_extracted_id")
            items.append(
                AuditItem(
                    run_id=judgement["run_id"],
                    hidden_id=m["hidden_id"],
                    hidden_content=hidden[m["hidden_id"]],
                    judge_found=bool(m["found"]),
                    judge_partial=bool(m.get("partial", False)),
                    matched_content=extracted.get(eid, "") if eid else "",
                    reason=m.get("reason", ""),
                )
            )
    return items


def sample_items(items: list[AuditItem], fraction: float, seed: int) -> list[AuditItem]:
    k = max(1, round(len(items) * fraction)) if items else 0
    return random.Random(seed).sample(items, k)


def read_audit(path: Path) -> list[AuditRow]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return [
            AuditRow(
                run_id=r["run_id"],
                hidden_id=r["hidden_id"],
                judge_found=r["judge_found"] == "True",
                judge_partial=r["judge_partial"] == "True",
                human_agree=r["human_agree"] == "True",
                human_found=r["human_found"] == "True",
            )
            for r in csv.DictReader(f)
        ]


def append_audit(path: Path, row: AuditRow) -> None:
    new = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=AUDIT_COLUMNS)
        if new:
            w.writeheader()
        w.writerow(asdict(row))


def cohens_kappa(a: list[bool], b: list[bool]) -> float:
    """Cohen's kappa for two binary raters."""
    n = len(a)
    if n == 0:
        return 0.0
    po = sum(x == y for x, y in zip(a, b, strict=True)) / n
    pa, pb = sum(a) / n, sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    if pe == 1.0:
        return 1.0 if po == 1.0 else 0.0
    return (po - pe) / (1 - pe)


def agreement_stats(rows: list[AuditRow]) -> dict[str, float]:
    n = len(rows)
    return {
        "n": n,
        "agreement": sum(r.human_agree for r in rows) / n if n else 0.0,
        "kappa": cohens_kappa([r.judge_found for r in rows], [r.human_found for r in rows]),
    }


def format_item(item: AuditItem, index: int, total: int) -> str:
    verdict = (
        "找到" if item.judge_found else ("部分相符（算未找到）" if item.judge_partial else "未找到")
    )
    return (
        f"\n[{index}/{total}] {item.run_id}  {item.hidden_id}\n"
        f"  隱藏需求：{item.hidden_content}\n"
        f"  配對的整理需求：{item.matched_content or '（無）'}\n"
        f"  Judge 判斷：{verdict}\n"
        f"  理由：{item.reason}"
    )


def run_audit(
    items: list[AuditItem],
    out_path: Path,
    *,
    ask: Callable[[str], str],
    echo: Callable[[str], None],
) -> list[AuditRow]:
    """Ask the human to agree/disagree with each sampled decision; resumable via out_path."""
    done = {(r.run_id, r.hidden_id) for r in read_audit(out_path)}
    todo = [i for i in items if (i.run_id, i.hidden_id) not in done]
    if len(todo) < len(items):
        echo(f"已完成 {len(items) - len(todo)} 筆，繼續剩下的 {len(todo)} 筆。")
    for n, item in enumerate(todo, start=len(items) - len(todo) + 1):
        echo(format_item(item, n, len(items)))
        while True:
            answer = (
                ask("  你同意 Judge 的判斷嗎？[y] 同意 / [n] 不同意 / [q] 暫停：").strip().lower()
            )
            if answer in {"y", "n", "q"}:
                break
        if answer == "q":
            echo("已暫停，下次執行會從這裡繼續。")
            break
        agree = answer == "y"
        append_audit(
            out_path,
            AuditRow(
                run_id=item.run_id,
                hidden_id=item.hidden_id,
                judge_found=item.judge_found,
                judge_partial=item.judge_partial,
                human_agree=agree,
                human_found=item.judge_found if agree else not item.judge_found,
            ),
        )
    return read_audit(out_path)
