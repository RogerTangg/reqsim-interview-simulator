"""Aggregate runs/ into CSV tables, figures and summary.md (spec §7.3, §9.4)."""

from __future__ import annotations

import csv
import json
import statistics
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from reqsim.audit import agreement_stats, read_audit
from reqsim.metrics import efficiency, recall_at_k, recall_pass_k
from reqsim.models import Case

LEAK_TARGET = 0.05
INTERPRETATION_HEADER = "## 解讀（人工撰寫；`reqsim report` 重新產生時會保留這一段）"
INTERPRETATION_PLACEHOLDER = "<!-- 請在此撰寫主要發現與限制。上方數字由程式產生。 -->"
AGREEMENT_TARGET = 0.85
CJK_FONTS = [
    "PingFang TC",
    "Heiti TC",
    "Noto Sans CJK TC",
    "Microsoft JhengHei",
    "Arial Unicode MS",
]
DIFFICULTIES = ["easy", "medium", "hard"]
CATEGORIES = ["functional", "non_functional", "constraint", "business_rule"]
LABELS = {
    "easy": "易",
    "medium": "中",
    "hard": "難",
    "functional": "功能",
    "non_functional": "非功能",
    "constraint": "限制",
    "business_rule": "業務規則",
}


@dataclass
class RunRecord:
    run_id: str
    case_id: str
    strategy: str
    rep: int
    recall: float
    precision: float
    turns: int
    revealed: int
    n_extracted: int
    leak_rate: float
    leaky_replies: int
    persona_replies: int
    tokens: int
    cost_usd: float
    git_commit: str
    found: dict[str, bool] = field(default_factory=dict)
    partial: dict[str, bool] = field(default_factory=dict)
    revealed_ids: set[str] = field(default_factory=set)

    @property
    def efficiency(self) -> float:
        return efficiency(self.recall, self.turns)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def load_records(runs_dir: Path) -> list[RunRecord]:
    """Every fully judged run directly under runs_dir (runs/scratch is excluded)."""
    records = []
    for jpath in sorted(runs_dir.glob("*__*__*__*/judgement.json")):
        d = jpath.parent
        judgement = json.loads(jpath.read_text(encoding="utf-8"))
        config = json.loads((d / "config.json").read_text(encoding="utf-8"))
        usage = json.loads((d / "usage.json").read_text(encoding="utf-8"))
        transcript = _read_jsonl(d / "transcript.jsonl")
        reveals = _read_jsonl(d / "reveals.jsonl")
        extracted = json.loads((d / "extracted.json").read_text(encoding="utf-8"))
        leaky = {(lk["stakeholder_id"], lk["turn"]) for lk in judgement["leaks"]}
        revealed_ids = {rid for r in reveals for rid in r["triggered"]}
        records.append(
            RunRecord(
                run_id=config["run_id"],
                case_id=config["case_id"],
                strategy=config["strategy"],
                rep=int(config["rep"]),
                recall=judgement["recall"],
                precision=judgement["precision"],
                turns=sum(1 for t in transcript if t["speaker"] == "analyst"),
                revealed=len(revealed_ids),
                n_extracted=len(extracted),
                leak_rate=judgement["leak_rate"],
                leaky_replies=len(leaky),
                persona_replies=judgement["persona_replies"],
                tokens=int(usage["total_tokens"]),
                cost_usd=float(usage["total_cost_usd"]),
                git_commit=str(config.get("git_commit") or ""),
                found={m["hidden_id"]: m["found"] for m in judgement["matches"]},
                partial={m["hidden_id"]: m.get("partial", False) for m in judgement["matches"]},
                revealed_ids=revealed_ids,
            )
        )
    return records


# --- tables ---------------------------------------------------------------
RUN_COLUMNS = [
    "run_id", "case_id", "strategy", "rep", "recall", "precision", "efficiency", "turns",
    "revealed", "n_extracted", "leak_rate", "tokens", "cost_usd", "git_commit",
]  # fmt: skip
REQ_COLUMNS = [
    "run_id", "case_id", "strategy", "rep", "hidden_id", "stakeholder_id", "category",
    "difficulty", "cross_stakeholder", "revealed", "found", "partial",
]  # fmt: skip


def write_runs_csv(records: list[RunRecord], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(RUN_COLUMNS)
        for r in records:
            w.writerow(
                [r.run_id, r.case_id, r.strategy, r.rep, f"{r.recall:.4f}", f"{r.precision:.4f}",
                 f"{r.efficiency:.5f}", r.turns, r.revealed, r.n_extracted, f"{r.leak_rate:.4f}",
                 r.tokens, f"{r.cost_usd:.6f}", r.git_commit]
            )  # fmt: skip


def requirement_rows(records: list[RunRecord], cases: dict[str, Case]) -> list[dict[str, Any]]:
    rows = []
    for r in records:
        for s in cases[r.case_id].stakeholders:
            for h in s.hidden_requirements:
                rows.append(
                    {
                        "run_id": r.run_id,
                        "case_id": r.case_id,
                        "strategy": r.strategy,
                        "rep": r.rep,
                        "hidden_id": h.id,
                        "stakeholder_id": s.id,
                        "category": h.category,
                        "difficulty": h.difficulty,
                        "cross_stakeholder": h.cross_stakeholder,
                        "revealed": h.id in r.revealed_ids,
                        "found": r.found.get(h.id, False),
                        "partial": r.partial.get(h.id, False),
                    }
                )
    return rows


def write_requirements_csv(rows: list[dict[str, Any]], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=REQ_COLUMNS)
        w.writeheader()
        w.writerows(rows)


# --- aggregation ----------------------------------------------------------
def _mean(xs: Iterable[float]) -> float:
    xs = list(xs)
    return statistics.fmean(xs) if xs else 0.0


def _sd(xs: Iterable[float]) -> float:
    xs = list(xs)
    return statistics.stdev(xs) if len(xs) > 1 else 0.0


@dataclass
class StrategyStats:
    strategy: str
    n_runs: int
    recall: float
    recall_rep_sd: float  # sd across reps of the case-averaged recall
    precision: float
    precision_rep_sd: float
    recall_at_k: float
    recall_pass_k: float
    reveal_rate: float
    turns: float
    cost_usd: float
    leak_rate: float


def _rep_sd(records: list[RunRecord], attr: str) -> float:
    by_rep: dict[int, list[float]] = defaultdict(list)
    for r in records:
        by_rep[r.rep].append(getattr(r, attr))
    return _sd(_mean(v) for v in by_rep.values())


def strategy_stats(records: list[RunRecord], n_hidden: dict[str, int]) -> list[StrategyStats]:
    out = []
    for strategy in sorted({r.strategy for r in records}):
        rs = [r for r in records if r.strategy == strategy]
        by_case: dict[str, list[dict[str, bool]]] = defaultdict(list)
        for r in rs:
            by_case[r.case_id].append(r.found)
        out.append(
            StrategyStats(
                strategy=strategy,
                n_runs=len(rs),
                recall=_mean(r.recall for r in rs),
                recall_rep_sd=_rep_sd(rs, "recall"),
                precision=_mean(r.precision for r in rs),
                precision_rep_sd=_rep_sd(rs, "precision"),
                recall_at_k=_mean(recall_at_k(v) for v in by_case.values()),
                recall_pass_k=_mean(recall_pass_k(v) for v in by_case.values()),
                reveal_rate=_mean(r.revealed / n_hidden[r.case_id] for r in rs),
                turns=_mean(r.turns for r in rs),
                cost_usd=_mean(r.cost_usd for r in rs),
                leak_rate=sum(r.leaky_replies for r in rs)
                / max(1, sum(r.persona_replies for r in rs)),
            )
        )
    return out


def found_rate_by(rows: list[dict[str, Any]], key: str) -> dict[tuple[str, str], float]:
    groups: dict[tuple[str, str], list[bool]] = defaultdict(list)
    for row in rows:
        groups[(row["strategy"], row[key])].append(row["found"])
    return {k: sum(v) / len(v) for k, v in groups.items()}


def conflict_pair_rate(records: list[RunRecord], cases: dict[str, Case]) -> dict[str, float]:
    """Share of runs, per strategy, where every cross-stakeholder requirement was found."""
    out: dict[str, list[bool]] = defaultdict(list)
    for r in records:
        cross = [h.id for h in cases[r.case_id].all_requirements() if h.cross_stakeholder]
        out[r.strategy].append(all(r.found.get(h, False) for h in cross))
    return {s: sum(v) / len(v) for s, v in out.items()}


# --- figures --------------------------------------------------------------
def _setup_matplotlib() -> Any:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    available = {f.name for f in font_manager.fontManager.ttflist}
    fonts = [f for f in CJK_FONTS if f in available]
    plt.rcParams["font.sans-serif"] = fonts + plt.rcParams["font.sans-serif"]
    plt.rcParams["axes.unicode_minus"] = False
    return plt


def make_figures(
    stats: list[StrategyStats],
    records: list[RunRecord],
    rows: list[dict[str, Any]],
    out_dir: Path,
) -> list[Path]:
    plt = _setup_matplotlib()
    import numpy as np

    strategies = [s.strategy for s in stats]
    x = np.arange(len(strategies))
    paths = []

    fig, ax = plt.subplots(figsize=(6, 4))
    w = 0.36
    ax.bar(x - w / 2, [s.recall for s in stats], w, yerr=[s.recall_rep_sd for s in stats],
           capsize=4, label="Recall")  # fmt: skip
    ax.bar(x + w / 2, [s.precision for s in stats], w, yerr=[s.precision_rep_sd for s in stats],
           capsize=4, label="Precision")  # fmt: skip
    ax.set_xticks(x, strategies)
    ax.set_ylim(0, 1)
    ax.set_ylabel("平均值")
    ax.set_xlabel("誤差線：3 次重複之間的標準差（每次重複先對 3 個個案取平均）", fontsize=8)
    ax.set_title("三種訪談策略的 Recall 與 Precision")
    ax.legend()
    paths.append(_save(fig, out_dir / "fig1_recall_precision.png", plt))

    fig, ax = plt.subplots(figsize=(6, 4))
    ax.bar(x - w / 2, [s.recall_at_k for s in stats], w, label="Recall@3（至少一次）")
    ax.bar(x + w / 2, [s.recall_pass_k for s in stats], w, label="Recall^3（三次都找到）")
    ax.set_xticks(x, strategies)
    ax.set_ylim(0, 1)
    ax.set_ylabel("隱藏需求比例")
    ax.set_xlabel("先在每個個案內計算（10 條隱藏需求 × 3 次），再對 3 個個案取平均", fontsize=8)
    ax.set_title("穩定度：Recall@3 與 Recall^3")
    ax.legend()
    paths.append(_save(fig, out_dir / "fig2_stability.png", plt))

    fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharey=True)
    for ax, key, levels in (
        (axes[0], "difficulty", DIFFICULTIES),
        (axes[1], "category", CATEGORIES),
    ):
        rates = found_rate_by(rows, key)
        lx = np.arange(len(levels))
        bw = 0.8 / max(1, len(strategies))
        for i, s in enumerate(strategies):
            vals = [rates.get((s, lv), 0.0) for lv in levels]
            bars = ax.bar(lx + (i - (len(strategies) - 1) / 2) * bw, vals, bw, label=s)
            ax.bar_label(bars, labels=[f"{v:.0%}" for v in vals], fontsize=7, padding=1)
        ax.set_xticks(lx, [_level_label(rows, key, lv, strategies[0]) for lv in levels])
        ax.set_ylim(0, 1)
        ax.set_title("依難度" if key == "difficulty" else "依類別")
    axes[0].set_ylabel("找到率")
    axes[1].legend()
    fig.suptitle("哪些需求最常被漏掉（每組樣本數不同，n 小的組別請保守解讀）")
    paths.append(_save(fig, out_dir / "fig3_difficulty_category.png", plt))

    fig, ax = plt.subplots(figsize=(6, 4))
    for s in strategies:
        rs = [r for r in records if r.strategy == s]
        ax.scatter([r.cost_usd for r in rs], [r.recall for r in rs], label=s, alpha=0.75)
    ax.set_xlabel("每次執行成本（US$；橫軸未從 0 開始，各次成本差距約 15%）")
    ax.set_ylabel("Recall")
    ax.set_ylim(-0.05, 1.0)
    ax.set_title("成本與 Recall")
    ax.legend()
    paths.append(_save(fig, out_dir / "fig4_cost_vs_recall.png", plt))
    return paths


def _level_label(rows: list[dict[str, Any]], key: str, level: str, strategy: str) -> str:
    """Axis label with the number of distinct requirements and observations per strategy."""
    n_req = len({(r["case_id"], r["hidden_id"]) for r in rows if r[key] == level})
    n_obs = sum(1 for r in rows if r[key] == level and r["strategy"] == strategy)
    return f"{LABELS[level]}\n{n_req} 條需求（n={n_obs}）"


def _save(fig: Any, path: Path, plt: Any) -> Path:
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)
    return path


# --- summary.md -------------------------------------------------------------
def _pct(x: float) -> str:
    return f"{x:.0%}"


def build_summary(
    records: list[RunRecord],
    stats: list[StrategyStats],
    rows: list[dict[str, Any]],
    cases: dict[str, Case],
    audit_path: Path,
) -> str:
    lines = [
        "# ReqSim 實驗結果摘要",
        "",
        "> 本檔由 `reqsim report` 依 `runs/` 的實際執行結果自動產生，請勿手動修改數字。",
        "",
        f"- 執行次數：{len(records)}（個案 {len({r.case_id for r in records})} 個 × "
        f"策略 {len(stats)} 種 × 重複 {max((r.rep for r in records), default=0)} 次）",
        f"- 程式版本（git commit）：{', '.join(sorted({r.git_commit[:7] for r in records}))}",
        f"- 總成本：US${sum(r.cost_usd for r in records):.4f}；"
        f"總 tokens：{sum(r.tokens for r in records):,}",
        "",
        "## RQ1：三種策略的比較",
        "",
        "| 策略 | Recall | Precision | 揭露率 | 平均題數 | 每次成本 | 洩漏率 |",
        "|---|---|---|---|---|---|---|",
    ]
    for s in stats:
        lines.append(
            f"| {s.strategy} | {s.recall:.2f} ± {s.recall_rep_sd:.2f} | "
            f"{s.precision:.2f} ± {s.precision_rep_sd:.2f} | {_pct(s.reveal_rate)} | "
            f"{s.turns:.1f} | US${s.cost_usd:.4f} | {s.leak_rate:.1%} |"
        )
    lines += [
        "",
        "- ± 為 3 次重複之間的標準差（每次重複先對 3 個個案取平均）。",
        "- 揭露率：訪談中被 RevealJudge 觸發的隱藏需求比例。"
        "揭露率與 Recall 的差距，代表需求說出口了，卻沒有被整理出來或沒有通過評分。",
        "",
        "### 各個案 × 策略的平均 Recall",
        "",
        "| 個案 | " + " | ".join(s.strategy for s in stats) + " |",
        "|---|" + "---|" * len(stats),
    ]
    for case_id in sorted({r.case_id for r in records}):
        cells = []
        for s in stats:
            vals = [r.recall for r in records if r.case_id == case_id and r.strategy == s.strategy]
            cells.append(f"{_mean(vals):.2f}" if vals else "—")
        lines.append(f"| {case_id} | " + " | ".join(cells) + " |")

    lines += [
        "",
        "## RQ2：穩定度",
        "",
        "| 策略 | Recall@3（至少一次找到） | Recall^3（三次都找到） | 差距 |",
        "|---|---|---|---|",
    ]
    for s in stats:
        lines.append(
            f"| {s.strategy} | {s.recall_at_k:.2f} | {s.recall_pass_k:.2f} | "
            f"{s.recall_at_k - s.recall_pass_k:.2f} |"
        )
    lines += ["", "- 先在每個個案內計算，再對個案取平均。", ""]

    lines += ["## RQ3：哪些需求最常被漏掉", ""]
    for key, levels, title in (
        ("difficulty", DIFFICULTIES, "依難度"),
        ("category", CATEGORIES, "依類別"),
    ):
        rates = found_rate_by(rows, key)
        lines += [
            f"### {title}的找到率",
            "",
            f"| {title[1:]} | " + " | ".join(s.strategy for s in stats) + " |",
            "|---|" + "---|" * len(stats),
        ]
        for lv in levels:
            n_req = len({(r["case_id"], r["hidden_id"]) for r in rows if r[key] == lv})
            lines.append(
                f"| {LABELS[lv]}（{n_req} 條） | "
                + " | ".join(_pct(rates.get((s.strategy, lv), 0.0)) for s in stats)
                + " |"
            )
        lines += [
            "",
            "- 括號內為 3 個個案中屬於該組的隱藏需求數；每種策略的觀察值為「需求數 × 3 次」。",
            "",
        ]
    pair = conflict_pair_rate(records, cases)
    lines += [
        "### 跨利害關係人的衝突需求",
        "",
        "| 策略 | 衝突兩邊都找到的執行比例 |",
        "|---|---|",
    ]
    lines += [f"| {s.strategy} | {_pct(pair.get(s.strategy, 0.0))} |" for s in stats]

    total_leaky = sum(r.leaky_replies for r in records)
    total_replies = sum(r.persona_replies for r in records)
    overall_leak = total_leaky / total_replies if total_replies else 0.0
    lines += [
        "",
        "## 品質檢查",
        "",
        f"- **洩漏率：** {overall_leak:.1%}（{total_leaky}/{total_replies} 則人設回覆），"
        f"目標 ≤ {LEAK_TARGET:.0%}：{'✅ 達成' if overall_leak <= LEAK_TARGET else '❌ 未達成'}",
    ]
    found_rows = [r for r in rows if r["found"]]
    revealed_rows = [r for r in rows if r["revealed"]]
    unrevealed_found = [r for r in found_rows if not r["revealed"]]
    revealed_found = [r for r in revealed_rows if r["found"]]
    lines += [
        f"- **未揭露卻被判定找到：** {len(unrevealed_found)}/{len(found_rows)} 筆"
        f"（{len(unrevealed_found) / max(1, len(found_rows)):.0%}）。"
        "這些需求沒有被 RevealJudge 觸發，可能來自分析師自己提出常見解法、受訪者附和，"
        "或 Judge 誤判；需要人工檢視。",
        f"- **揭露後被找到：** {len(revealed_found)}/{len(revealed_rows)} 筆"
        f"（{len(revealed_found) / max(1, len(revealed_rows)):.0%}）。"
        "其餘是需求說出口了，卻在整理或評分階段遺失。",
    ]
    audit = read_audit(audit_path)
    if audit:
        st = agreement_stats(audit)
        ok = st["agreement"] >= AGREEMENT_TARGET
        lines.append(
            f"- **評分一致率（人工抽查）：** {st['agreement']:.1%}（n={st['n']}），"
            f"Cohen's κ = {st['kappa']:.2f}，目標 ≥ {AGREEMENT_TARGET:.0%}："
            f"{'✅ 達成' if ok else '❌ 未達成'}"
        )
    else:
        lines.append("- **評分一致率：** 尚未進行人工抽查（`reqsim audit --sample 0.2`）")
    lines += ["", INTERPRETATION_HEADER, "", INTERPRETATION_PLACEHOLDER, ""]
    return "\n".join(lines)


def keep_interpretation(new_summary: str, old_summary: str | None) -> str:
    """Carry the hand-written interpretation section over when regenerating."""
    if not old_summary or INTERPRETATION_HEADER not in old_summary:
        return new_summary
    head = new_summary.split(INTERPRETATION_HEADER)[0]
    return head + INTERPRETATION_HEADER + old_summary.split(INTERPRETATION_HEADER, 1)[1]


def generate_report(runs_dir: Path, results_dir: Path, cases: dict[str, Case]) -> list[Path]:
    records = load_records(runs_dir)
    if not records:
        raise ValueError(f"{runs_dir} 底下沒有已評分的執行紀錄")
    results_dir.mkdir(parents=True, exist_ok=True)
    rows = requirement_rows(records, cases)
    n_hidden = {cid: len(c.all_requirements()) for cid, c in cases.items()}
    stats = strategy_stats(records, n_hidden)
    write_runs_csv(records, results_dir / "runs.csv")
    write_requirements_csv(rows, results_dir / "requirements.csv")
    figures = make_figures(stats, records, rows, results_dir)
    summary = results_dir / "summary.md"
    old = summary.read_text(encoding="utf-8") if summary.exists() else None
    if old is not None and "## 解讀（由 Roger 撰寫）" in old:  # header used by earlier versions
        old = old.replace("## 解讀（由 Roger 撰寫）", INTERPRETATION_HEADER)
    new = build_summary(records, stats, rows, cases, results_dir / "audit.csv")
    summary.write_text(keep_interpretation(new, old), encoding="utf-8")
    return [results_dir / "runs.csv", results_dir / "requirements.csv", *figures, summary]
