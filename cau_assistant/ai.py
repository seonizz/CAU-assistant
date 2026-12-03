"""로컬 LLM(Ollama)으로 비교과·공지의 '나에게 중요한 정도'를 판단하고, 정리 메일 요약을 쓴다.

- 학사정보가 외부 AI 서비스로 나가지 않도록 로컬 Ollama(기본 http://localhost:11434)만 사용한다.
- 속도를 위해 여러 건을 한 번에 묶어서 판단한다(공지 10건, 비교과 5건씩).
- Ollama가 꺼져 있거나 답이 이상하면 그 건만 키워드 점수로 대신한다.
"""
from __future__ import annotations

import json
import logging
import re

import requests

from .models import Notice, Program

log = logging.getLogger(__name__)

PROGRAM_BATCH = 5
NOTICE_BATCH = 10


def _batch_schema(with_eligible: bool) -> dict:
    item = {"i": {"type": "integer"}, "score": {"type": "integer", "minimum": 0, "maximum": 10},
            "reason": {"type": "string"}}
    req = ["i", "score", "reason"]
    if with_eligible:
        item["eligible"] = {"type": "boolean"}
        req.append("eligible")
    return {"type": "object",
            "properties": {"results": {"type": "array", "items": {"type": "object", "properties": item, "required": req}}},
            "required": ["results"]}


PROGRAM_SYSTEM = """너는 대학생의 비교과 프로그램 추천 도우미다. 학생 정보와 번호가 붙은 프로그램 목록을 읽고,
모든 프로그램에 대해 {"results": [{"i": 번호, "score": 점수, "eligible": 참/거짓, "reason": 이유}, ...]} JSON으로만 답한다.
- score: 이 학생의 진로·관심과 관련된 정도 (0~10 정수). 진로와 직접 관련된 기술·직무·대회·인턴·연구 기회는 높게,
  단순 행사·상담·다른 전공 전용 프로그램은 낮게 준다.
- eligible: 학생이 신청할 수 있는 대상인지. 대상 캠퍼스·학년·과정(학부/대학원)·소속이 맞지 않으면 false. 정보가 없으면 true.
- reason: 판단 이유를 한국어 한 문장(40자 이내)으로."""

NOTICE_SYSTEM = """너는 대학생에게 꼭 필요한 공지를 골라 주는 도우미다. 학생 정보와 번호가 붙은 공지 목록을 읽고,
모든 공지에 대해 {"results": [{"i": 번호, "score": 점수, "reason": 이유}, ...]} JSON으로만 답한다.
- score: 이 학생이 놓치면 안 되는 정도 (0~10 정수).
  수강·등록·졸업요건·복수전공·휴학/복학 같은 학사 필수 안내, 듣는 과목의 공지, 진로와 직결된 모집(인턴·대회·연구·장학)은 높게.
  다른 캠퍼스 전용 시설 안내, 다른 전공 전용 행사, 단순 홍보는 낮게.
- reason: 판단 이유를 한국어 한 문장(40자 이내)으로."""

# Ollama를 쓸 수 없을 때 쓰는 간단한 키워드 점수
FALLBACK_KEYWORDS = {
    3: ["임베디드", "시스템", "운영체제", "커널", "리눅스", "반도체", "하드웨어", "보안", "컴퓨터구조", "펌웨어", "FPGA"],
    2: ["인턴", "현장실습", "해커톤", "공모전", "SW", "소프트웨어", "개발", "코딩", "AI", "인공지능", "자격증", "Claude"],
    1: ["직무", "취업", "프로젝트", "캠프", "아카데미"],
}
EXCLUDE_HINTS = ["대학원생", "서울캠퍼스", "인문대학", "외국인 유학생 전용"]
NOTICE_KEYWORDS_HIGH = ["수강", "등록", "졸업", "복수전공", "다전공", "휴학", "복학", "장학", "인턴", "현장실습",
                        "해커톤", "공모전", "연구생", "시험", "성적", "임베디드", "보안", "시스템", "SW", "소프트웨어"]


class Ollama:
    def __init__(self, host: str, model: str, timeout: int = 300):
        self.host, self.model, self.timeout = host, model, timeout

    # 설정한 모델이 없을 때 대신 쓸 모델 우선순위(이름에 이 글자가 들어간 것)
    PREFERRED = ("qwen3.5", "qwen3", "qwen2.5", "gemma", "llama", "exaone", "mistral")

    def available(self) -> bool:
        """Ollama가 켜져 있고 쓸 모델이 있으면 True. 설정한 모델이 없으면 설치된 다른 모델로 자동 대체."""
        try:
            r = requests.get(f"{self.host}/api/tags", timeout=3)
            names = [m.get("name", "") for m in r.json().get("models", [])]
        except Exception:  # noqa: BLE001
            return False
        if any(n == self.model or n == f"{self.model}:latest" for n in names):
            return True
        chat_models = [n for n in names if "embed" not in n.lower()]
        for pref in self.PREFERRED:
            for n in chat_models:
                if pref in n.lower():
                    log.warning("설정한 모델 %s가 없어 설치된 %s를 대신 씁니다. (config.toml의 model을 바꾸면 이 경고가 사라집니다)",
                                self.model, n)
                    self.model = n
                    return True
        if chat_models:
            log.warning("설정한 모델 %s가 없어 설치된 %s를 대신 씁니다.", self.model, chat_models[0])
            self.model = chat_models[0]
            return True
        log.warning("Ollama에 설치된 모델이 없습니다  →  ollama pull %s", self.model)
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
        # Qwen3 계열처럼 '생각'을 하는 모델은 <think>…</think>가 답에 섞일 수 있어 제거한다
        return strip_thinking(r.json().get("message", {}).get("content", ""))


def strip_thinking(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    return re.sub(r"^.*?</think>", "", text, flags=re.S).strip()


def extract_json(text: str) -> dict:
    """답에서 JSON 객체만 꺼낸다. 앞뒤에 설명이나 ```json 표시가 붙어 있어도 처리."""
    text = strip_thinking(text)
    try:
        return json.loads(text)
    except ValueError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        return json.loads(text[start:end + 1])
    raise ValueError(f"JSON을 찾지 못함: {text[:80]!r}")


# ---------------------------------------------------------------- 키워드 대체 판단
def keyword_judge(p: Program) -> None:
    text = f"{p.title} {p.detail}"
    score, hits = 0, []
    for w, words in FALLBACK_KEYWORDS.items():
        for kw in words:
            if kw.lower() in text.lower():
                score += w
                hits.append(kw)
    p.score = min(10, score)
    p.eligible = not any(h in text for h in EXCLUDE_HINTS)
    p.reason = f"키워드: {', '.join(hits[:4])}" if hits else "관련 키워드 없음"
    p.judged_by = "keyword"


def keyword_judge_notice(n: Notice) -> None:
    hits = [k for k in NOTICE_KEYWORDS_HIGH if k.lower() in f"{n.title} {n.detail}".lower()]
    base = 6 if n.source in ("e-Class 과목공지", "소프트웨어학부", "예술공학부") else 3
    n.score = min(10, base + 2 * len(hits))
    n.reason = f"키워드: {', '.join(hits[:3])}" if hits else f"{n.source} 공지"
    n.judged_by = "keyword"


# ---------------------------------------------------------------- 묶음 판단
def _chunks(xs: list, n: int):
    for i in range(0, len(xs), n):
        yield xs[i:i + n]


def _run_batch(llm: Ollama, system: str, header: str, lines: list[str], schema: dict) -> dict[int, dict]:
    user = header + "\n\n" + "\n\n".join(f"[{i}] {t}" for i, t in enumerate(lines))
    data = extract_json(llm.chat(system, user, schema))
    out = {}
    for r in data.get("results", []):
        try:
            out[int(r["i"])] = r
        except (KeyError, TypeError, ValueError):
            continue
    return out


def judge_programs(llm: Ollama | None, profile: str, campus: str, programs: list[Program]) -> None:
    if not programs:
        return
    if llm is None:
        for p in programs:
            keyword_judge(p)
        return
    header = f"[학생 정보]\n{profile.strip()}\n소속 캠퍼스: {campus}\n\n[프로그램 목록]"
    batches = list(_chunks(programs, PROGRAM_BATCH))
    for bi, batch in enumerate(batches, 1):
        print(f"  AI 판단 중: 비교과 {bi}/{len(batches)}묶음", flush=True)
        lines = [f"제목: {p.title}\n신청기간: {p.apply_start} ~ {p.apply_end} / 운영기간: {p.course_start} ~ {p.course_end}"
                 f"\n연관역량: {', '.join(p.competencies) or '-'}\n상세: {(p.detail or '(상세 없음)')[:600]}" for p in batch]
        try:
            res = _run_batch(llm, PROGRAM_SYSTEM, header, lines, _batch_schema(True))
        except Exception as e:  # noqa: BLE001
            log.warning("Ollama 묶음 판단 실패 → 이 묶음은 키워드로 대체: %s", e)
            res = {}
        for i, p in enumerate(batch):
            r = res.get(i)
            if not r:
                keyword_judge(p)
                continue
            p.score = max(0, min(10, int(r.get("score", 0))))
            p.eligible = bool(r.get("eligible", True))
            p.reason = str(r.get("reason", "")).strip()[:80]
            p.judged_by = f"ollama:{llm.model}"


def judge_notices(llm: Ollama | None, profile: str, campus: str, notices: list[Notice]) -> None:
    if not notices:
        return
    if llm is None:
        for n in notices:
            keyword_judge_notice(n)
        return
    header = f"[학생 정보]\n{profile.strip()}\n소속 캠퍼스: {campus}\n\n[공지 목록]"
    batches = list(_chunks(notices, NOTICE_BATCH))
    for bi, batch in enumerate(batches, 1):
        print(f"  AI 판단 중: 공지 {bi}/{len(batches)}묶음", flush=True)
        lines = [f"출처: {n.source} / 게시일: {n.date}\n제목: {n.title}"
                 + (f"\n본문 일부: {n.detail[:300]}" if n.detail else "") for n in batch]
        try:
            res = _run_batch(llm, NOTICE_SYSTEM, header, lines, _batch_schema(False))
        except Exception as e:  # noqa: BLE001
            log.warning("Ollama 묶음 판단 실패 → 이 묶음은 키워드로 대체: %s", e)
            res = {}
        for i, n in enumerate(batch):
            r = res.get(i)
            if not r:
                keyword_judge_notice(n)
                continue
            n.score = max(0, min(10, int(r.get("score", 0))))
            n.reason = str(r.get("reason", "")).strip()[:80]
            n.judged_by = f"ollama:{llm.model}"


# ---------------------------------------------------------------- 정리 메일 요약
BRIEF_SYSTEM = """너는 대학생의 학사 비서다. 주어진 목록만 근거로, 지난 며칠의 소식과 앞으로 챙길 일을 한국어 4~5문장으로 정리한다.
가장 중요한 공지와 추천 비교과를 먼저, 그다음 마감이 가까운 과제를 쓴다. 날짜와 이름은 목록 그대로 정확히 쓴다.
목록에 없는 내용은 지어내지 않는다. 인사말은 쓰지 않는다."""


def write_briefing(llm: Ollama | None, facts: str) -> str:
    if llm is None or not facts.strip():
        return ""
    try:
        print("  AI 판단 중: 정리 메일 요약", flush=True)
        text = llm.chat(BRIEF_SYSTEM, facts).strip()
        return re.sub(r"\n{3,}", "\n\n", text)[:800]
    except Exception as e:  # noqa: BLE001
        log.warning("요약 생성 실패: %s", e)
        return ""
