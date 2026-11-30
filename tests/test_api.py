"""Teaching-mode API tests (spec §10.2, acceptance A5).

The key test drives a full session with a persona that echoes its *entire*
system prompt back, and checks that no API response before /submit contains
the text of any hidden requirement that was not revealed.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from reqsim.api import create_app, reveal_hint, tidy
from reqsim.case_loader import load_cases
from reqsim.config import load_settings
from reqsim.llm import LLMClient
from reqsim.models import Case

from .conftest import make_response

CASES = load_cases(Path("cases"))
CASE = CASES["bubble-tea-pos"]
SETTINGS = load_settings(Path("config.yaml"), load_env=False)
# No length cap in tests, so the echoing persona returns its whole system prompt.
UNCAPPED = SETTINGS.model_copy(
    update={"interview": SETTINGS.interview.model_copy(update={"persona_max_chars": 100_000})}
)


class EchoingFake:
    """Reveal judge triggers R01 on questions containing 外送; persona echoes its system prompt."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        msgs = kwargs["messages"]
        system = msgs[0]["content"]
        if "揭露判斷器" in system:
            question = msgs[-1]["content"].split("## 訪談者最新的提問")[-1]
            hit = "外送" in question and "R01" in msgs[-1]["content"]
            reply = '{"triggered": ["R01"], "reasons": {}}' if hit else '{"triggered": []}'
        elif "需求訪談評分員" in system:
            reply = json.dumps(
                {
                    "matches": [
                        {"hidden_id": "R01", "found": True, "matched_extracted_id": "E01"},
                        {
                            "hidden_id": "R02",
                            "found": False,
                            "partial": True,
                            "reason": "只講到一半",
                        },
                    ]
                }
            )
        elif "品質檢查員" in system:
            reply = '{"leaks": []}'
        else:  # persona: worst case, it leaks everything it was given
            reply = system
        return make_response(reply)


@pytest.fixture
def setup(tmp_path: Path) -> tuple[TestClient, EchoingFake, Path]:
    fake = EchoingFake()
    runs = tmp_path / "web"
    app = create_app(
        UNCAPPED,
        CASES,
        llm_factory=lambda: LLMClient("m", completion_fn=fake, cost_fn=lambda _r: 0.0),
        runs_dir=runs,
        static_dir=None,
    )
    return TestClient(app), fake, runs


def _texts(case: Case, exclude: set[str]) -> list[str]:
    return [
        t
        for r in case.all_requirements()
        if r.id not in exclude
        for t in (r.content, r.reveal_text, r.reveal_when)
    ]


def test_case_endpoints_have_no_hidden_text(setup: tuple[TestClient, EchoingFake, Path]) -> None:
    client, _, _ = setup
    bodies = [client.get("/api/cases").text]
    for cid in CASES:
        bodies.append(client.get(f"/api/cases/{cid}").text)
    blob = "".join(bodies)
    for case in CASES.values():
        for text in _texts(case, exclude=set()):
            assert text not in blob
    assert "hidden_requirements" not in blob and "reveal" not in blob
    assert client.get("/api/cases/nope").status_code == 404


def test_no_unrevealed_text_before_submit(setup: tuple[TestClient, EchoingFake, Path]) -> None:
    client, _, runs = setup
    sid = client.post("/api/sessions", json={"case_id": CASE.case_id}).json()["session_id"]
    responses: list[str] = []
    questions = ["你好，平常店裡怎麼運作？", "外送單太多的時候怎麼辦？", "還有呢？"]
    for stakeholder in CASE.stakeholders:
        for q in questions:
            r = client.post(
                f"/api/sessions/{sid}/messages", json={"stakeholder_id": stakeholder.id, "text": q}
            )
            assert r.status_code == 200
            responses.append(r.text)
    responses.append(client.get(f"/api/sessions/{sid}/result").text)
    blob = "".join(responses)
    r01 = next(r for r in CASE.all_requirements() if r.id == "R01")
    assert r01.reveal_text in blob  # revealed -> persona may say it (it echoed its prompt)
    for text in _texts(CASE, exclude={"R01"}):
        assert text not in blob, text
    assert r01.content not in blob  # analyst-facing content is never exposed pre-submit
    assert "R01" not in blob  # no requirement ids either
    run_dir = next(runs.iterdir())
    assert (run_dir / "transcript.jsonl").exists() and (run_dir / "reveals.jsonl").exists()


def test_turn_limit_and_validation(setup: tuple[TestClient, EchoingFake, Path]) -> None:
    client, _, _ = setup
    sid = client.post("/api/sessions", json={"case_id": CASE.case_id}).json()["session_id"]
    url = f"/api/sessions/{sid}/messages"
    for _ in range(SETTINGS.interview.max_turns_per_stakeholder):
        assert client.post(url, json={"stakeholder_id": "manager", "text": "q"}).status_code == 200
    r = client.post(url, json={"stakeholder_id": "manager", "text": "q"})
    assert r.status_code == 409
    assert (
        client.post(url, json={"stakeholder_id": "staff", "text": "q"}).json()["turns_left"] == 11
    )
    assert client.post(url, json={"stakeholder_id": "ghost", "text": "q"}).status_code == 404
    assert client.post(url, json={"stakeholder_id": "staff", "text": ""}).status_code == 422
    assert (
        client.post(
            "/api/sessions/nope/messages", json={"stakeholder_id": "staff", "text": "q"}
        ).status_code
        == 404
    )
    assert client.post("/api/sessions", json={"case_id": "nope"}).status_code == 404


def test_submit_and_result(setup: tuple[TestClient, EchoingFake, Path]) -> None:
    client, _, runs = setup
    sid = client.post("/api/sessions", json={"case_id": CASE.case_id}).json()["session_id"]
    client.post(
        f"/api/sessions/{sid}/messages",
        json={"stakeholder_id": "manager", "text": "外送很多怎麼辦？"},
    )
    assert client.get(f"/api/sessions/{sid}/result").status_code == 409
    r = client.post(
        f"/api/sessions/{sid}/submit",
        json={"requirements": ["尖峰時可以暫停外送", "  ", "要有會員集點"]},
    )
    assert r.status_code == 200
    assert r.json() == {"recall": pytest.approx(0.1), "precision": 0.5}
    assert (
        client.post(f"/api/sessions/{sid}/submit", json={"requirements": ["x"]}).status_code == 409
    )
    assert (
        client.post(
            f"/api/sessions/{sid}/messages", json={"stakeholder_id": "manager", "text": "q"}
        ).status_code
        == 409
    )
    res = client.get(f"/api/sessions/{sid}/result").json()
    assert [f["hidden_id"] for f in res["found"]] == ["R01"]
    assert res["found"][0]["matched_text"] == "尖峰時可以暫停外送"
    assert len(res["missed"]) == 9
    r02 = next(m for m in res["missed"] if m["hidden_id"] == "R02")
    assert r02["partial"] is True and r02["hint"].startswith("可以問問陳店長：")
    assert res["unmatched_submissions"] == ["要有會員集點"]
    assert res["turns_used"]["manager"] == 1
    run_dir = next(runs.iterdir())
    for name in ("config.json", "extracted.json", "judgement.json", "usage.json"):
        assert (run_dir / name).exists(), name


def test_submit_requires_content(setup: tuple[TestClient, EchoingFake, Path]) -> None:
    client, _, _ = setup
    sid = client.post("/api/sessions", json={"case_id": CASE.case_id}).json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/submit", json={"requirements": []}).status_code == 422
    assert (
        client.post(f"/api/sessions/{sid}/submit", json={"requirements": ["   "]}).status_code
        == 422
    )


def test_reveal_hint() -> None:
    manager = CASE.stakeholders[0]
    assert reveal_hint(manager, "被問到尖峰時段的狀況") == "可以問問陳店長：尖峰時段的狀況"


def test_tidy_removes_spaces_between_chinese_only() -> None:
    assert tidy("舊收銀機。 老闆想導入\n新系統") == "舊收銀機。老闆想導入新系統"
    assert tidy("目前報名用 Google 表單") == "目前報名用 Google 表單"
