"""FastAPI backend for teaching mode (spec §10.2).

Security property: before /submit, no response may contain the text of any
hidden requirement that was not revealed. Responses therefore use explicit
response models built only from public fields and persona replies.
"""

from __future__ import annotations

import re
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from reqsim import __version__
from reqsim.case_loader import load_cases
from reqsim.config import Settings, load_settings
from reqsim.extractor import ExtractedRequirement, number_requirements
from reqsim.interview import git_info, interview_round, make_run_id, write_json
from reqsim.judge import Judge, Judgement
from reqsim.llm import BudgetExceededError, LLMClient
from reqsim.models import Case, Stakeholder
from reqsim.persona_agent import PersonaAgent
from reqsim.reveal_judge import RevealJudge
from reqsim.session import InterviewSession

WEB_STRATEGY = "web"
MAX_QUESTION_CHARS = 300
MAX_STUDENT_REQUIREMENTS = 30

LLMFactory = Callable[[], LLMClient]


# --- response / request models (public fields only) -------------------------
class StakeholderPublic(BaseModel):
    id: str
    name: str
    role: str
    public_info: str


class CaseSummary(BaseModel):
    case_id: str
    title: str
    background: str
    interview_goal: str
    stakeholder_count: int


class CaseDetail(BaseModel):
    case_id: str
    title: str
    background: str
    interview_goal: str
    stakeholders: list[StakeholderPublic]


class CreateSessionRequest(BaseModel):
    case_id: str


class SessionCreated(BaseModel):
    session_id: str
    case_id: str
    max_turns_per_stakeholder: int


class MessageRequest(BaseModel):
    stakeholder_id: str
    text: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)


class MessageResponse(BaseModel):
    stakeholder_id: str
    reply: str
    turns_used: int
    turns_left: int


class SubmitRequest(BaseModel):
    requirements: list[str] = Field(min_length=1, max_length=MAX_STUDENT_REQUIREMENTS)


class SubmitResponse(BaseModel):
    recall: float
    precision: float


class FoundItem(BaseModel):
    hidden_id: str
    content: str
    stakeholder_name: str
    matched_text: str


class MissedItem(BaseModel):
    hidden_id: str
    content: str
    stakeholder_name: str
    hint: str
    partial: bool
    reason: str


class ResultResponse(BaseModel):
    recall: float
    precision: float
    found: list[FoundItem]
    missed: list[MissedItem]
    unmatched_submissions: list[str]
    turns_used: dict[str, int]


# --- helpers ----------------------------------------------------------------
_HINT_PREFIX = re.compile(r"^(被問到|問到|被問)")
_CJK = r"\u3000-\u303f\u4e00-\u9fff\uff00-\uffef"
# YAML folded blocks join lines with a space, which looks wrong between Chinese characters.
_CJK_GAP = re.compile(rf"(?<=[{_CJK}])\s+(?=[{_CJK}])")


def tidy(text: str) -> str:
    """Remove whitespace between CJK characters for display (case files stay unchanged)."""
    return _CJK_GAP.sub("", text.strip())


def reveal_hint(stakeholder: Stakeholder, reveal_when: str) -> str:
    """Turn a reveal condition into a deterministic hint for the result page."""
    topic = _HINT_PREFIX.sub("", reveal_when).strip()
    return f"可以問問{stakeholder.name}：{topic}"


def public_case(case: Case) -> CaseDetail:
    return CaseDetail(
        case_id=case.case_id,
        title=case.title,
        background=tidy(case.background),
        interview_goal=case.interview_goal,
        stakeholders=[
            StakeholderPublic(id=s.id, name=s.name, role=s.role, public_info=tidy(s.public_info))
            for s in case.stakeholders
        ],
    )


@dataclass
class WebSession:
    session_id: str
    case: Case
    interview: InterviewSession
    llm: LLMClient
    run_dir: Path
    lock: threading.Lock = field(default_factory=threading.Lock)
    submitted: list[ExtractedRequirement] | None = None
    judgement: Judgement | None = None


def create_app(
    settings: Settings | None = None,
    cases: dict[str, Case] | None = None,
    llm_factory: LLMFactory | None = None,
    runs_dir: Path | None = None,
    static_dir: Path | None = Path("web/dist"),
) -> FastAPI:
    settings = settings or load_settings()
    cases = cases if cases is not None else load_cases(settings.paths.cases_dir)
    out_dir = runs_dir or settings.paths.runs_dir / WEB_STRATEGY
    make_llm = llm_factory or (
        lambda: LLMClient(settings.model, budget_usd=settings.budget.per_run_usd)
    )
    max_turns = settings.interview.max_turns_per_stakeholder
    sessions: dict[str, WebSession] = {}

    app = FastAPI(title="ReqSim 需求訪談模擬器", version=__version__)

    def get_case(case_id: str) -> Case:
        if case_id not in cases:
            raise HTTPException(404, f"找不到個案 {case_id}")
        return cases[case_id]

    def get_session(session_id: str) -> WebSession:
        if session_id not in sessions:
            raise HTTPException(404, "找不到這個訪談，可能伺服器已重新啟動")
        return sessions[session_id]

    @app.get("/api/cases", response_model=list[CaseSummary])
    def list_cases() -> list[CaseSummary]:
        return [
            CaseSummary(
                case_id=c.case_id,
                title=c.title,
                background=tidy(c.background),
                interview_goal=c.interview_goal,
                stakeholder_count=len(c.stakeholders),
            )
            for c in cases.values()
        ]

    @app.get("/api/cases/{case_id}", response_model=CaseDetail)
    def case_detail(case_id: str) -> CaseDetail:
        return public_case(get_case(case_id))

    @app.post("/api/sessions", response_model=SessionCreated)
    def create_session(req: CreateSessionRequest) -> SessionCreated:
        case = get_case(req.case_id)
        session_id = uuid.uuid4().hex
        run_id = make_run_id(case.case_id, WEB_STRATEGY, 1)
        run_dir = out_dir / f"{run_id}__{session_id[:8]}"
        llm = make_llm()
        interview = InterviewSession(case, run_dir)  # creates run_dir
        write_json(
            run_dir / "config.json",
            {
                "run_id": run_dir.name,
                "case_id": case.case_id,
                "strategy": WEB_STRATEGY,
                "rep": 1,
                "model": llm.model,
                "judge_model": settings.judge_model,
                "effort": settings.effort,
                "max_turns_per_stakeholder": max_turns,
                "persona_max_chars": settings.interview.persona_max_chars,
                "reqsim_version": __version__,
                "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
                **git_info(),
            },
        )
        sessions[session_id] = WebSession(session_id, case, interview, llm, run_dir)
        return SessionCreated(
            session_id=session_id, case_id=case.case_id, max_turns_per_stakeholder=max_turns
        )

    @app.post("/api/sessions/{session_id}/messages", response_model=MessageResponse)
    def send_message(session_id: str, req: MessageRequest) -> MessageResponse:
        ws = get_session(session_id)
        stakeholder = next((s for s in ws.case.stakeholders if s.id == req.stakeholder_id), None)
        if stakeholder is None:
            raise HTTPException(404, f"找不到受訪者 {req.stakeholder_id}")
        with ws.lock:
            if ws.judgement is not None:
                raise HTTPException(409, "訪談已經結束")
            if ws.interview.question_count(stakeholder.id) >= max_turns:
                raise HTTPException(409, "這位受訪者的提問次數已經用完")
            persona = PersonaAgent(
                ws.llm,
                max_chars=settings.interview.persona_max_chars,
                effort=settings.effort.get("persona"),
            )
            judge = RevealJudge(ws.llm, effort=settings.effort.get("reveal_judge"))
            try:
                reply, _ = interview_round(
                    ws.case, ws.interview, stakeholder, req.text.strip(), persona, judge
                )
            except BudgetExceededError as exc:
                raise HTTPException(429, "這次訪談的費用已達上限") from exc
            finally:
                write_json(ws.run_dir / "usage.json", ws.llm.usage_summary())
            used = ws.interview.question_count(stakeholder.id)
        return MessageResponse(
            stakeholder_id=stakeholder.id,
            reply=reply,
            turns_used=used,
            turns_left=max_turns - used,
        )

    @app.post("/api/sessions/{session_id}/submit", response_model=SubmitResponse)
    def submit(session_id: str, req: SubmitRequest) -> SubmitResponse:
        ws = get_session(session_id)
        texts = [t.strip() for t in req.requirements if t.strip()]
        if not texts:
            raise HTTPException(422, "請至少填寫一條需求")
        with ws.lock:
            if ws.judgement is not None:
                raise HTTPException(409, "已經提交過了")
            submitted = number_requirements(
                [
                    ExtractedRequirement(
                        content=t, category="functional", source_stakeholder="student"
                    )
                    for t in texts
                ]
            )
            judge = Judge(ws.llm, model=settings.judge_model, effort=settings.effort.get("judge"))
            judgement = judge.evaluate(
                ws.run_dir.name,
                ws.case,
                submitted,
                ws.interview.transcript,
                ws.interview.reveal_log,
            )
            ws.submitted, ws.judgement = submitted, judgement
            write_json(ws.run_dir / "extracted.json", [e.model_dump() for e in submitted])
            write_json(ws.run_dir / "judgement.json", judgement.model_dump())
            write_json(ws.run_dir / "usage.json", ws.llm.usage_summary())
        return SubmitResponse(recall=judgement.recall, precision=judgement.precision)

    @app.get("/api/sessions/{session_id}/result", response_model=ResultResponse)
    def result(session_id: str) -> ResultResponse:
        ws = get_session(session_id)
        if ws.judgement is None or ws.submitted is None:
            raise HTTPException(409, "請先提交需求清單")
        owner = {r.id: s for s in ws.case.stakeholders for r in s.hidden_requirements}
        hidden = {r.id: r for r in ws.case.all_requirements()}
        submitted = {e.id: e.content for e in ws.submitted}
        found, missed = [], []
        for m in ws.judgement.matches:
            h, s = hidden[m.hidden_id], owner[m.hidden_id]
            if m.found and m.matched_extracted_id:
                found.append(
                    FoundItem(
                        hidden_id=h.id,
                        content=h.content,
                        stakeholder_name=s.name,
                        matched_text=submitted.get(m.matched_extracted_id, ""),
                    )
                )
            else:
                missed.append(
                    MissedItem(
                        hidden_id=h.id,
                        content=h.content,
                        stakeholder_name=s.name,
                        hint=reveal_hint(s, h.reveal_when),
                        partial=m.partial,
                        reason=m.reason,
                    )
                )
        return ResultResponse(
            recall=ws.judgement.recall,
            precision=ws.judgement.precision,
            found=found,
            missed=missed,
            unmatched_submissions=[submitted[i] for i in ws.judgement.unmatched_extracted],
            turns_used={s.id: ws.interview.question_count(s.id) for s in ws.case.stakeholders},
        )

    if static_dir is not None and static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="web")

    return app
