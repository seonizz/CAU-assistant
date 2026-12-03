"""로컬 LLM(Ollama)으로 비교과 프로그램 관련도를 판단하고, 알림 메일용 브리핑을 쓴다.

학사정보가 외부 AI 서비스로 나가지 않도록 http://localhost:11434 의 Ollama만 사용한다.
Ollama가 꺼져 있으면 키워드 점수로 대신 판단한다.
"""
from __future__ import annotations

import json
import logging
import re

import requests

from .models import Program

log = logging.getLogger(__name__)

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "score": {"type": "integer", "minimum": 0, "maximum": 10},
        "eligible": {"type": "boolean"},
        "reason": {"type": "string"},
    },
    "required": ["score", "eligible", "reason"],
}

JUDGE_SYSTEM = """너는 대학생의 비교과 프로그램 추천 도우미다.
학생 정보와 프로그램 정보를 읽고 다음을 JSON으로만 답한다.
- score: 이 학생의 진로·관심과 관련된 정도 (0~10 정수). 진로와 직접 관련된 기술·직무·대회·인턴·연구 기회는 높게,
  단순 행사·상담·다른 전공 전용 프로그램은 낮게 준다.
- eligible: 학생이 신청할 수 있는 대상인지. 대상 캠퍼스·학년·과정(학부/대학원)·소속이 맞지 않으면 false.
  정보가 없으면 true.
- reason: 판단 이유를 한국어 한 문장(40자 이내)으로.
"""

# Ollama를 쓸 수 없을 때 쓰는 간단한 키워드 점수
FALLBACK_KEYWORDS = {
    3: ["임베디드", "시스템", "운영체제", "커널", "리눅스", "반도체", "하드웨어", "보안", "컴퓨터구조", "펌웨어", "FPGA"],
    2: ["인턴", "현장실습", "해커톤", "공모전", "SW", "소프트웨어", "개발", "코딩", "AI", "인공지능", "자격증", "Claude"],
    1: ["직무", "취업", "프로젝트", "캠프", "아카데미"],
}
EXCLUDE_HINTS = ["대학원생", "서울캠퍼스", "인문대학", "외국인 유학생 전용"]


class Ollama:
    def __init__(self, host: str, model: str, timeout: int = 120):
        self.host, self.model, self.timeout = host, model, timeout

    def available(self) -> bool:
        try:
            r = requests.get(f"{self.host}/api/tags", timeout=3)
            names = [m.get("name", "") for m in r.json().get("models", [])]
            if not any(n == self.model or n.split(":")[0] == self.model.split(":")[0] for n in names):
                log.warning("Ollama에 모델 %s가 없습니다. 설치된 모델: %s", self.model, names)
                return False
            return True
        except Exception:  # noqa: BLE001
            return False

    def chat(self, system: str, user: str, schema: dict | None = None) -> str:
        body = {
            "model": self.model,
            "stream": False,
            "options": {"temperature": 0},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if schema:
            body["format"] = schema
        r = requests.post(f"{self.host}/api/chat", json=body, timeout=self.timeout)
        r.raise_for_status()
        return r.json()["message"]["content"]


def _program_prompt(profile: str, campus: str, p: Program) -> str:
    return (
        f"[학생 정보]\n{profile}\n소속 캠퍼스: {campus}\n\n"
        f"[프로그램]\n제목: {p.title}\n신청기간: {p.apply_start} ~ {p.apply_end}\n"
        f"운영기간: {p.course_start} ~ {p.course_end}\n연관역량: {', '.join(p.competencies) or '-'}\n"
        f"상세: {p.detail or '(상세 없음)'}"
    )


def keyword_judge(p: Program) -> None:
    text = f"{p.title} {p.detail}"
    score = 0
    hits = []
    for w, words in FALLBACK_KEYWORDS.items():
        for kw in words:
            if kw.lower() in text.lower():
                score += w
                hits.append(kw)
    p.score = min(10, score)
    p.eligible = not any(h in text for h in EXCLUDE_HINTS)
    p.reason = f"키워드: {', '.join(hits[:4])}" if hits else "관련 키워드 없음"
    p.judged_by = "keyword"


def judge_programs(llm: Ollama | None, profile: str, campus: str, programs: list[Program]) -> None:
    for p in programs:
        if llm is None:
            keyword_judge(p)
            continue
        try:
            raw = llm.chat(JUDGE_SYSTEM, _program_prompt(profile, campus, p), JUDGE_SCHEMA)
            data = json.loads(raw)
            p.score = max(0, min(10, int(data.get("score", 0))))
            p.eligible = bool(data.get("eligible", True))
            p.reason = str(data.get("reason", "")).strip()[:80]
            p.judged_by = f"ollama:{llm.model}"
        except Exception as e:  # noqa: BLE001
            log.warning("Ollama 판단 실패(%s) → 키워드로 대체: %s", p.title, e)
            keyword_judge(p)


BRIEF_SYSTEM = """너는 대학생의 학사 비서다. 주어진 목록만 근거로, 오늘 챙길 일을 한국어 3~4문장으로 요약한다.
마감이 가까운 순서로, 과목명과 마감 날짜를 정확히 쓴다. 목록에 없는 내용은 지어내지 않는다. 인사말은 쓰지 않는다."""


def write_briefing(llm: Ollama | None, facts: str) -> str:
    if llm is None or not facts.strip():
        return ""
    try:
        text = llm.chat(BRIEF_SYSTEM, facts).strip()
        return re.sub(r"\n{3,}", "\n\n", text)[:800]
    except Exception as e:  # noqa: BLE001
        log.warning("브리핑 생성 실패: %s", e)
        return ""
