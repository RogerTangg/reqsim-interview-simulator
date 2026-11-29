"""Load case YAML files and check the authoring rules in spec §5.2."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from pydantic import ValidationError

from reqsim.models import Case

MIN_STAKEHOLDERS, MAX_STAKEHOLDERS = 2, 3
MIN_REQUIREMENTS, MAX_REQUIREMENTS = 8, 10
# Each difficulty level must be within this distance of n/3 (≈ "about one third").
DIFFICULTY_TOLERANCE = 1.5
# Words that carry no information about *what* to ask; stripped before
# checking that reveal_when still says something concrete.
_VAGUE_WORDS = re.compile(r"被問到|問到|被問|的時候|時候|時|相關|問題|或|、|，|,|。|\s")
MIN_REVEAL_WHEN_CHARS = 4


class CaseLoadError(Exception):
    """The file is not valid YAML or does not match the case schema."""


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def load_case(path: Path) -> Case:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise CaseLoadError(f"YAML 格式錯誤：{exc}") from exc
    try:
        return Case.model_validate(data)
    except ValidationError as exc:
        lines = [
            f"欄位 {'.'.join(str(p) for p in err['loc'])}：{err['msg']}" for err in exc.errors()
        ]
        raise CaseLoadError("\n".join(lines)) from exc


def load_cases(cases_dir: Path) -> dict[str, Case]:
    cases = {}
    for path in sorted(cases_dir.glob("*.yaml")):
        case = load_case(path)
        cases[case.case_id] = case
    return cases


def check_rules(case: Case) -> ValidationReport:
    """Apply the §5.2 authoring rules on top of the schema."""
    report = ValidationReport()
    reqs = case.all_requirements()
    n = len(reqs)

    n_stakeholders = len(case.stakeholders)
    if not MIN_STAKEHOLDERS <= n_stakeholders <= MAX_STAKEHOLDERS:
        report.errors.append(
            f"利害關係人應為 {MIN_STAKEHOLDERS}～{MAX_STAKEHOLDERS} 位，目前 {n_stakeholders} 位"
        )
    for sid, count in Counter(s.id for s in case.stakeholders).items():
        if count > 1:
            report.errors.append(f"利害關係人 id 重複：{sid}")
    for s in case.stakeholders:
        if not s.hidden_requirements:
            report.errors.append(f"利害關係人 {s.id} 沒有任何隱藏需求")

    if not MIN_REQUIREMENTS <= n <= MAX_REQUIREMENTS:
        report.errors.append(f"隱藏需求應為 {MIN_REQUIREMENTS}～{MAX_REQUIREMENTS} 條，目前 {n} 條")
    for rid, count in Counter(r.id for r in reqs).items():
        if count > 1:
            report.errors.append(f"需求 id 重複：{rid}")

    if n:
        dist = Counter(r.difficulty for r in reqs)
        for level in ("easy", "medium", "hard"):
            if abs(dist[level] - n / 3) > DIFFICULTY_TOLERANCE:
                report.errors.append(
                    f"難度分布不均：{level} 有 {dist[level]} 條（應約為 {n / 3:.1f} 條）"
                )

    if not any(r.cross_stakeholder for r in reqs):
        report.errors.append("至少要有 1 條需求標記 cross_stakeholder: true")

    for r in reqs:
        if len(_VAGUE_WORDS.sub("", r.reveal_when)) < MIN_REVEAL_WHEN_CHARS:
            report.errors.append(f"{r.id} 的 reveal_when 太籠統，必須描述「要問到什麼」")

    # Everything the persona or interviewer sees before any reveal (DECISIONS D19).
    public_texts = {"background": case.background}
    for s in case.stakeholders:
        public_texts[f"{s.id}.public_info"] = s.public_info
        public_texts[f"{s.id}.persona.personality"] = s.persona.personality
        public_texts[f"{s.id}.persona.attitude"] = s.persona.attitude
    for r in reqs:
        for where, text in public_texts.items():
            if r.content in text or r.reveal_text in text:
                report.errors.append(f"{where} 直接包含隱藏需求 {r.id} 的內容")
            hits = [kw for kw in r.reveal_keywords if kw and kw in text]
            if hits:
                report.warnings.append(f"{where} 出現 {r.id} 的關鍵詞 {hits}，請確認沒有洩漏需求")
    return report


def validate_file(path: Path) -> ValidationReport:
    try:
        case = load_case(path)
    except CaseLoadError as exc:
        return ValidationReport(errors=str(exc).splitlines())
    return check_rules(case)
