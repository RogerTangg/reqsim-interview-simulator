"""Experiment-mode interview loop and run-directory bookkeeping (spec §6.4, §7.1)."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from reqsim import __version__
from reqsim.analyst_agent import AnalystAgent
from reqsim.extractor import ExtractedRequirement, Extractor
from reqsim.judge import Judge, Judgement
from reqsim.llm import LLMClient
from reqsim.models import Case, Stakeholder
from reqsim.persona_agent import PersonaAgent
from reqsim.reveal_judge import RevealJudge
from reqsim.session import InterviewSession, Turn

Progress = Callable[[str], None]


def make_run_id(case_id: str, strategy: str, rep: int, now: datetime | None = None) -> str:
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    return f"{case_id}__{strategy}__{rep}__{stamp}"


def git_info() -> dict[str, Any]:
    def run(*args: str) -> str:
        try:
            return subprocess.run(
                ["git", *args], capture_output=True, text=True, check=True
            ).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return ""

    return {
        "git_commit": run("rev-parse", "HEAD") or None,
        "git_dirty": bool(run("status", "--porcelain", "--untracked-files=no")),
    }


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def interview_round(
    case: Case,
    session: InterviewSession,
    stakeholder: Stakeholder,
    question: str,
    persona: PersonaAgent,
    judge: RevealJudge,
) -> tuple[str, list[str]]:
    """One question/answer round; shared by experiment mode and the web API.

    Order is fixed: record question -> RevealJudge -> code updates revealed set
    -> persona answers with only the revealed requirements in its prompt.
    """
    sid = stakeholder.id
    history = session.turns_for(sid)
    session.add_turn("analyst", sid, question)
    result, error = judge.judge(stakeholder, question, history, session.unrevealed(sid))
    new = session.apply_reveal(sid, question, result, error)
    answer = persona.reply(case, stakeholder, session.revealed(sid), set(new), history, question)
    session.add_turn("persona", sid, answer)
    return answer, new


def run_interview(
    case: Case,
    session: InterviewSession,
    analyst: AnalystAgent,
    persona: PersonaAgent,
    judge: RevealJudge,
    *,
    max_turns: int,
    progress: Progress | None = None,
) -> InterviewSession:
    """Interview every stakeholder in order; each round = judge reveal, then persona reply."""
    say = progress or (lambda _msg: None)
    for stakeholder in case.stakeholders:
        sid = stakeholder.id
        previous = [t for t in session.transcript if t.stakeholder_id != sid]
        for _ in range(max_turns):
            history = session.turns_for(sid)
            question = analyst.next_question(case, stakeholder, history, previous)
            if question is None:
                say(f"  {stakeholder.name}：分析師結束訪談")
                break
            _, new = interview_round(case, session, stakeholder, question, persona, judge)
            say(
                f"  {stakeholder.name} 第 {session.question_count(sid)} 題"
                + (f"，揭露 {new}" if new else "")
            )
    return session


def run_single(
    case: Case,
    strategy: str,
    *,
    rep: int,
    llm: LLMClient,
    out_dir: Path,
    max_turns: int,
    persona_max_chars: int,
    effort: dict[str, str],
    judge_model: str | None = None,
    extra_config: dict[str, Any] | None = None,
    progress: Progress | None = None,
) -> Path:
    """Run interview -> extract -> judge, writing every file listed in spec §7.1."""
    run_id = make_run_id(case.case_id, strategy, rep)
    run_dir = out_dir / run_id
    session = InterviewSession(case, run_dir)
    config = {
        "run_id": run_id,
        "case_id": case.case_id,
        "strategy": strategy,
        "rep": rep,
        "model": llm.model,
        "judge_model": judge_model or llm.model,
        "temperature": "provider default (not sent; DECISIONS D2)",
        "effort": effort,
        "max_turns_per_stakeholder": max_turns,
        "persona_max_chars": persona_max_chars,
        "reqsim_version": __version__,
        "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
        **git_info(),
        **(extra_config or {}),
    }
    write_json(run_dir / "config.json", config)
    try:
        run_interview(
            case,
            session,
            AnalystAgent(llm, strategy, max_turns=max_turns, effort=effort.get("analyst")),
            PersonaAgent(llm, max_chars=persona_max_chars, effort=effort.get("persona")),
            RevealJudge(llm, effort=effort.get("reveal_judge")),
            max_turns=max_turns,
            progress=progress,
        )
        say = progress or (lambda _msg: None)
        say("  整理需求清單（Extractor）")
        extracted = Extractor(llm, effort=effort.get("extractor")).extract(case, session.transcript)
        write_json(run_dir / "extracted.json", [e.model_dump() for e in extracted])
        say(f"  評分（Judge），整理出 {len(extracted)} 條")
        judge = Judge(llm, model=judge_model, effort=effort.get("judge"))
        judgement = judge.evaluate(run_id, case, extracted, session.transcript, session.reveal_log)
        write_json(run_dir / "judgement.json", judgement.model_dump())
    finally:
        write_json(run_dir / "usage.json", llm.usage_summary())
    return run_dir


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def load_run(run_dir: Path) -> tuple[dict[str, Any], list[Turn], list[dict[str, Any]]]:
    config = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
    transcript = [Turn.model_validate(t) for t in read_jsonl(run_dir / "transcript.jsonl")]
    return config, transcript, read_jsonl(run_dir / "reveals.jsonl")


def rejudge(
    run_dir: Path,
    case: Case,
    llm: LLMClient,
    *,
    judge_model: str | None = None,
    effort: str | None = None,
) -> Judgement:
    """Re-score an existing run from its extracted.json (`reqsim judge`)."""
    config, transcript, reveals = load_run(run_dir)
    raw = json.loads((run_dir / "extracted.json").read_text(encoding="utf-8"))
    extracted = [ExtractedRequirement.model_validate(e) for e in raw]
    judgement = Judge(llm, model=judge_model, effort=effort).evaluate(
        config["run_id"], case, extracted, transcript, reveals
    )
    write_json(run_dir / "judgement.json", judgement.model_dump())
    usage_path = run_dir / "usage.json"
    usage = json.loads(usage_path.read_text(encoding="utf-8")) if usage_path.exists() else {}
    usage.setdefault("rejudge", []).append(llm.usage_summary())
    write_json(usage_path, usage)
    return judgement
