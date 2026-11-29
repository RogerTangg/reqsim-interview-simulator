from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from reqsim.analyst_agent import END_MARKER, AnalystAgent
from reqsim.case_loader import load_case
from reqsim.interview import make_run_id, rejudge, run_interview, run_single
from reqsim.judge import Judgement
from reqsim.llm import LLMClient
from reqsim.models import Case
from reqsim.persona_agent import PersonaAgent, clean_reply, truncate_reply
from reqsim.reveal_judge import RevealJudge
from reqsim.session import InterviewSession, RevealResult

from .conftest import make_response

CASE_PATH = Path("cases/bubble-tea-pos.yaml")


@pytest.fixture
def case() -> Case:
    return load_case(CASE_PATH)


EXTRACT_REPLY = (
    '{"requirements": [{"content": "尖峰時能暫停外送", "category": "functional",'
    ' "source_stakeholder": "manager", "evidence_turn": 1}]}'
)
MATCH_REPLY = '{"matches": [{"hidden_id": "R01", "found": true, "matched_extracted_id": "E01"}]}'


def component_of(call: dict[str, Any]) -> str:
    system = call["messages"][0]["content"]
    for marker, name in (
        ("揭露判斷器", "judge"),
        ("資深系統分析師", "analyst"),
        ("整理出需求清單", "extractor"),
        ("需求訪談評分員", "match"),
        ("品質檢查員", "leak"),
    ):
        if marker in system:
            return name
    return "persona"


class RoutingFake:
    """Fake LiteLLM completion that answers by component (detected from the system prompt)."""

    def __init__(
        self,
        judge_replies: list[str],
        analyst_end_after: int = 2,
        leak_reply: str = '{"leaks": []}',
    ) -> None:
        self.judge_replies = list(judge_replies)
        self.analyst_end_after = analyst_end_after
        self.leak_reply = leak_reply
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        kind = component_of(kwargs)
        if kind == "judge":
            reply = self.judge_replies.pop(0) if self.judge_replies else '{"triggered": []}'
        elif kind == "analyst":
            asked = sum(1 for m in kwargs["messages"] if m["role"] == "assistant")
            reply = END_MARKER if asked >= self.analyst_end_after else f"問題 {asked + 1}？"
        elif kind == "extractor":
            reply = EXTRACT_REPLY
        elif kind == "match":
            reply = MATCH_REPLY
        elif kind == "leak":
            reply = self.leak_reply
        else:
            reply = "嗯，我想想。"
        return make_response(reply)


def _components(fake: RoutingFake) -> list[str]:
    return [component_of(c) for c in fake.calls]


def _client(fake: RoutingFake) -> LLMClient:
    return LLMClient("test-model", completion_fn=fake, cost_fn=lambda _r: 0.001)


def _hidden_texts(case: Case, exclude: set[str]) -> list[str]:
    return [
        text
        for r in case.all_requirements()
        if r.id not in exclude
        for text in (r.content, r.reveal_text)
    ]


# --- session --------------------------------------------------------------
def test_session_ignores_unknown_and_repeated_ids(case: Case) -> None:
    session = InterviewSession(case)
    session.add_turn("analyst", "manager", "q")
    new = session.apply_reveal("manager", "q", RevealResult(triggered=["R01", "R04", "R99"]))
    assert new == ["R01"]  # R04 belongs to staff, R99 does not exist
    assert session.apply_reveal("manager", "q", RevealResult(triggered=["R01"])) == []
    assert session.revealed_ids("manager") == ["R01"]
    assert session.reveal_log[0]["ignored"] == ["R04", "R99"]


def test_session_writes_jsonl(tmp_path: Path, case: Case) -> None:
    session = InterviewSession(case, tmp_path)
    session.add_turn("analyst", "manager", "你好")
    session.apply_reveal("manager", "你好", RevealResult())
    session.add_turn("persona", "manager", "你好")
    lines = (tmp_path / "transcript.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(x)["speaker"] for x in lines] == ["analyst", "persona"]
    assert [json.loads(x)["turn"] for x in lines] == [1, 1]
    assert (tmp_path / "reveals.jsonl").exists()


# --- persona: the core no-leak guarantee ----------------------------------
def test_persona_messages_exclude_unrevealed(case: Case) -> None:
    session = InterviewSession(case)
    session.add_turn("analyst", "manager", "q")
    session.apply_reveal("manager", "q", RevealResult(triggered=["R02"]))
    manager = case.stakeholders[0]
    agent = PersonaAgent(LLMClient("m", completion_fn=lambda **_: None))
    messages = agent.build_messages(
        case, manager, session.revealed("manager"), {"R02"}, [], "請問新人怎麼訓練？"
    )
    blob = json.dumps(messages, ensure_ascii=False)
    r02 = next(r for r in case.all_requirements() if r.id == "R02")
    assert r02.reveal_text in blob
    system = messages[0]["content"]
    new_section = system.split("## 這次被問到、你剛好想起來的事")[1].split("## 規則")[0]
    assert r02.reveal_text in new_section
    for text in _hidden_texts(case, exclude={"R02"}):
        assert text not in blob, text
    assert r02.content not in blob  # persona gets reveal_text, never the analyst-facing content


def test_clean_reply_strips_stage_directions() -> None:
    raw = "陳店長（一邊封杯子）：\n\n（想了想）就下午最忙。\n\n\n外送很多。"
    assert clean_reply(raw, "陳店長") == "就下午最忙。\n外送很多。"


def test_truncate_reply_prefers_sentence_end() -> None:
    assert truncate_reply("短句。", 120) == "短句。"
    assert truncate_reply("第一句。第二句很長很長", 8) == "第一句。"
    assert truncate_reply("沒有句號的長句子", 4) == "沒有句號"


# --- reveal judge ---------------------------------------------------------
def test_reveal_judge_skips_when_nothing_left(case: Case) -> None:
    fake = RoutingFake([])
    judge = RevealJudge(_client(fake))
    result, error = judge.judge(case.stakeholders[0], "q", [], [])
    assert result.triggered == [] and error is None
    assert fake.calls == []


def test_reveal_judge_invalid_output_means_not_triggered(case: Case) -> None:
    fake = RoutingFake(["nope", "still nope"])
    judge = RevealJudge(_client(fake))
    result, error = judge.judge(
        case.stakeholders[0], "q", [], case.stakeholders[0].hidden_requirements
    )
    assert result.triggered == []
    assert error is not None
    assert len(fake.calls) == 2  # one retry


# --- analyst --------------------------------------------------------------
def test_analyst_rejects_unknown_strategy() -> None:
    with pytest.raises(ValueError):
        AnalystAgent(LLMClient("m"), "S9")


def test_analyst_sees_public_info_only(case: Case) -> None:
    agent = AnalystAgent(LLMClient("m"), "S1")
    blob = json.dumps(agent.build_messages(case, case.stakeholders[0], [], []), ensure_ascii=False)
    for s in case.stakeholders:
        assert s.public_info in blob
    for text in _hidden_texts(case, exclude=set()):
        assert text not in blob


# --- full loop ------------------------------------------------------------
def test_run_interview_flow_and_reveal_order(case: Case) -> None:
    fake = RoutingFake(['{"triggered": ["R01"], "reasons": {"R01": "x"}}'], analyst_end_after=2)
    llm = _client(fake)
    session = InterviewSession(case)
    run_interview(
        case,
        session,
        AnalystAgent(llm, "S1", max_turns=5),
        PersonaAgent(llm),
        RevealJudge(llm),
        max_turns=5,
    )
    # Each stakeholder: 2 questions then END -> 3 stakeholders x 2 rounds.
    assert sum(1 for t in session.transcript if t.speaker == "analyst") == 6
    assert session.revealed_ids("manager") == ["R01"]
    # Order within a round: analyst -> judge -> persona.
    assert _components(fake)[:3] == ["analyst", "judge", "persona"]
    # R01 reaches the persona only after it was triggered.
    persona_calls = [
        c for c, k in zip(fake.calls, _components(fake), strict=True) if k == "persona"
    ]
    r01 = next(r for r in case.all_requirements() if r.id == "R01")
    assert r01.reveal_text in persona_calls[0]["messages"][0]["content"]
    staff_blob = json.dumps(persona_calls[2]["messages"], ensure_ascii=False)
    assert r01.reveal_text not in staff_blob  # other stakeholders never see it


def test_run_interview_respects_max_turns(case: Case) -> None:
    fake = RoutingFake([], analyst_end_after=99)
    llm = _client(fake)
    session = InterviewSession(case)
    run_interview(
        case, session, AnalystAgent(llm, "S1"), PersonaAgent(llm), RevealJudge(llm), max_turns=3
    )
    for s in case.stakeholders:
        assert session.question_count(s.id) == 3


def test_run_single_writes_run_dir(tmp_path: Path, case: Case) -> None:
    fake = RoutingFake([], analyst_end_after=1)
    run_dir = run_single(
        case,
        "S1",
        rep=1,
        llm=_client(fake),
        out_dir=tmp_path,
        max_turns=3,
        persona_max_chars=120,
        effort={"persona": "low"},
    )
    for name in (
        "config.json",
        "transcript.jsonl",
        "reveals.jsonl",
        "extracted.json",
        "judgement.json",
        "usage.json",
    ):
        assert (run_dir / name).exists(), name
    judgement = Judgement.model_validate_json((run_dir / "judgement.json").read_text("utf-8"))
    assert judgement.recall == pytest.approx(0.1)  # 1 of 10 hidden requirements
    assert judgement.precision == 1.0
    assert judgement.unmatched_extracted == []
    usage = json.loads((run_dir / "usage.json").read_text(encoding="utf-8"))
    assert {"analyst", "persona", "extractor", "judge", "leak_check"} <= set(usage["by_component"])
    config = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
    assert config["strategy"] == "S1" and "git_commit" in config
    assert run_dir.name.startswith("bubble-tea-pos__S1__1__")
    assert all("temperature" not in c for c in fake.calls)


def test_make_run_id_format() -> None:
    from datetime import UTC, datetime

    now = datetime(2026, 12, 2, 8, 30, tzinfo=UTC)
    assert make_run_id("c", "S2", 3, now) == "c__S2__3__20261202T083000Z"


def test_rejudge_rewrites_judgement(tmp_path: Path, case: Case) -> None:
    fake = RoutingFake([], analyst_end_after=1)
    run_dir = run_single(
        case,
        "S1",
        rep=1,
        llm=_client(fake),
        out_dir=tmp_path,
        max_turns=2,
        persona_max_chars=120,
        effort={},
    )
    (run_dir / "judgement.json").unlink()
    judgement = rejudge(run_dir, case, _client(RoutingFake([])))
    assert judgement.recall == pytest.approx(0.1)
    assert (run_dir / "judgement.json").exists()
    usage = json.loads((run_dir / "usage.json").read_text(encoding="utf-8"))
    assert len(usage["rejudge"]) == 1


@pytest.mark.parametrize("strategy", ["S1", "S2", "S3"])
def test_all_strategies_have_prompts(case: Case, strategy: str) -> None:
    agent = AnalystAgent(LLMClient("m"), strategy)
    system = agent.build_messages(case, case.stakeholders[0], [], [])[0]["content"]
    assert f"（{strategy}）" in system
