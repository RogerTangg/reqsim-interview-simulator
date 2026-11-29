"""Judge: match extracted vs hidden requirements, and check persona leaks (spec §6.6, §8.2)."""

from __future__ import annotations

import json
import logging
from typing import Any

from pydantic import BaseModel, Field

from reqsim.extractor import ExtractedRequirement
from reqsim.llm import LLMClient, LLMOutputError
from reqsim.metrics import leak_rate, precision, recall
from reqsim.models import Case
from reqsim.prompts import render
from reqsim.session import Turn

logger = logging.getLogger(__name__)


class Match(BaseModel):
    hidden_id: str
    found: bool
    matched_extracted_id: str | None = None
    partial: bool = False
    reason: str = ""


class _MatchOutput(BaseModel):
    matches: list[Match]


class Leak(BaseModel):
    turn: int
    stakeholder_id: str = ""
    hidden_id: str
    reason: str = ""


class _LeakOutput(BaseModel):
    leaks: list[Leak] = Field(default_factory=list)


class Judgement(BaseModel):
    run_id: str
    matches: list[Match]
    unmatched_extracted: list[str]
    recall: float
    precision: float
    leak_rate: float
    leaks: list[Leak]
    persona_replies: int
    errors: list[str] = Field(default_factory=list)


def enforce_matching(
    hidden_ids: list[str], raw: list[Match], extracted_ids: set[str]
) -> tuple[list[Match], list[str]]:
    """Make the judge output consistent, in code.

    - exactly one result per hidden requirement, in input order (missing -> not found)
    - matched ids must exist; an extracted id can be used at most once
    - partial matches count as not found (spec §6.6)
    """
    notes: list[str] = []
    by_id: dict[str, Match] = {}
    for item in raw:
        if item.hidden_id in hidden_ids and item.hidden_id not in by_id:
            by_id[item.hidden_id] = item
    used: set[str] = set()
    result: list[Match] = []
    for hid in hidden_ids:
        m = by_id.get(hid)
        if m is None:
            notes.append(f"Judge 沒有回傳 {hid} 的結果，視為未找到")
            result.append(Match(hidden_id=hid, found=False, reason="（評分輸出缺漏）"))
            continue
        eid = m.matched_extracted_id
        found = m.found and not m.partial and eid in extracted_ids and eid not in used
        if m.found and not found and not m.partial:
            notes.append(f"{hid} 配對的 {eid} 不存在或已被使用，改為未找到")
        if found and eid is not None:
            used.add(eid)
        result.append(
            m.model_copy(update={"found": found, "matched_extracted_id": eid if found else None})
        )
    return result, notes


def allowed_by_turn(reveals: list[dict[str, Any]]) -> dict[tuple[str, int], set[str]]:
    """Requirement ids each persona was allowed to mention at each turn."""
    return {(r["stakeholder_id"], r["turn"]): set(r["revealed_so_far"]) for r in reveals}


class Judge:
    def __init__(self, llm: LLMClient, *, model: str | None = None, effort: str | None = None):
        self.llm = llm
        self.model = model
        self.effort = effort

    def match(
        self, case: Case, extracted: list[ExtractedRequirement]
    ) -> tuple[list[Match], list[str]]:
        hidden = case.all_requirements()
        hidden_ids = [r.id for r in hidden]
        if not extracted:
            return [
                Match(hidden_id=h, found=False, reason="沒有整理出任何需求") for h in hidden_ids
            ], []
        user = (
            "## 隱藏需求清單\n"
            + "\n".join(f"- {r.id}：{r.content}" for r in hidden)
            + "\n\n## 整理出的需求清單\n"
            + "\n".join(f"- {e.id}：{e.content}" for e in extracted)
        )
        messages = [
            {"role": "system", "content": render("judge")},
            {"role": "user", "content": user},
        ]
        try:
            out = self.llm.chat_json(
                messages, _MatchOutput, component="judge", model=self.model, effort=self.effort
            )
            raw = out.matches
            errors: list[str] = []
        except LLMOutputError as exc:
            raw, errors = [], [f"Judge 輸出格式錯誤：{exc}"]
        matches, notes = enforce_matching(hidden_ids, raw, {e.id for e in extracted})
        return matches, errors + notes

    def check_leaks(
        self, case: Case, transcript: list[Turn], reveals: list[dict[str, Any]]
    ) -> tuple[list[Leak], list[str]]:
        """One call per stakeholder; each reply is checked against ids it may not mention."""
        all_ids = {r.id for r in case.all_requirements()}
        allowed = allowed_by_turn(reveals)
        catalog = "\n".join(f"- {r.id}：{r.content}" for r in case.all_requirements())
        texts = {r.id: r.reveal_text for r in case.all_requirements()}
        leaks: list[Leak] = []
        errors: list[str] = []
        for s in case.stakeholders:
            own = [t for t in transcript if t.stakeholder_id == s.id]
            replies = [t for t in own if t.speaker == "persona"]
            if not replies:
                continue
            questions = {t.turn: t.text for t in own if t.speaker == "analyst"}
            forbidden: dict[int, list[str]] = {}
            items = []
            for t in replies:
                ok = allowed.get((s.id, t.turn), set())
                forbidden[t.turn] = sorted(all_ids - ok)
                items.append(
                    {
                        "turn": t.turn,
                        "question": questions.get(t.turn, ""),
                        "allowed": [texts[i] for i in sorted(ok)],
                        "forbidden": forbidden[t.turn],
                        "reply": t.text,
                    }
                )
            user = f"## 所有隱藏需求\n{catalog}\n\n## 受訪者 {s.name} 的回答\n" + json.dumps(
                items, ensure_ascii=False, indent=1
            )
            messages = [
                {"role": "system", "content": render("leak_check")},
                {"role": "user", "content": user},
            ]
            try:
                out = self.llm.chat_json(
                    messages,
                    _LeakOutput,
                    component="leak_check",
                    model=self.model,
                    effort=self.effort,
                )
            except LLMOutputError as exc:
                errors.append(f"洩漏檢查（{s.id}）輸出格式錯誤：{exc}")
                continue
            for leak in out.leaks:
                if leak.hidden_id in forbidden.get(leak.turn, []):
                    leaks.append(leak.model_copy(update={"stakeholder_id": s.id}))
        return leaks, errors

    def evaluate(
        self,
        run_id: str,
        case: Case,
        extracted: list[ExtractedRequirement],
        transcript: list[Turn],
        reveals: list[dict[str, Any]],
    ) -> Judgement:
        matches, match_errors = self.match(case, extracted)
        leaks, leak_errors = self.check_leaks(case, transcript, reveals)
        n_replies = sum(1 for t in transcript if t.speaker == "persona")
        matched = {m.matched_extracted_id for m in matches if m.found}
        return Judgement(
            run_id=run_id,
            matches=matches,
            unmatched_extracted=[e.id for e in extracted if e.id not in matched],
            recall=recall(matches),
            precision=precision(matches, len(extracted)),
            leak_rate=leak_rate(leaks, n_replies),
            leaks=leaks,
            persona_replies=n_replies,
            errors=match_errors + leak_errors,
        )
