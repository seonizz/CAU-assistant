"""로컬 LLM(Ollama)으로 비교과·공지의 '나에게 중요한 정도'를 판단하고, 정리 메일 요약을 쓴다.

- 학사정보가 외부 AI 서비스로 나가지 않도록 로컬 Ollama(기본 http://localhost:11434)만 사용한다.
- 속도를 위해 여러 건을 한 번에 묶어서 판단한다(공지 5건, 비교과 5건씩).
- 모델은 분류(kind)·이유·점수를 답하고, 글에서 확인할 수 있는 조건(대상 캠퍼스, 재입학·전과 같은 신분,
  진로 낱말이 실제로 적혀 있는지)은 코드가 다시 확인해 점수를 바로잡는다.
- Ollama가 꺼져 있으면 키워드 점수로 대신한다. 답 형식이 틀리면 묶음을 반으로 나눠 다시 묻는다.
"""
from __future__ import annotations

import json
import logging
import re

import requests

from .models import Notice, Program

log = logging.getLogger(__name__)

PROGRAM_BATCH = 5
NOTICE_BATCH = 5
# 2026-12-07 사용자 PC(qwen3.5:4b)에서 확인: 기본 문맥 4096에서는 '생각'이 토큰을 다 써서 답이 비어 온다.
NUM_CTX = 8192
NUM_PREDICT = 2048

NOTICE_KINDS = ["해당없음", "수강과목", "학사필수", "진로직결", "일반"]
PROGRAM_KINDS = ["해당없음", "진로직결", "도움", "일반"]


def _batch_schema(with_eligible: bool) -> dict:
    """답 형식. 속성 순서(분류 → 이유 → 점수)대로 생성되므로, 모델이 분류와 이유를 먼저 쓰고 점수를 정한다."""
    item: dict = {"i": {"type": "integer"}}
    req = ["i"]
    if with_eligible:
        item["eligible"] = {"type": "boolean"}
        req.append("eligible")
    item["kind"] = {"type": "string", "enum": PROGRAM_KINDS if with_eligible else NOTICE_KINDS}
    item["reason"] = {"type": "string"}
    item["score"] = {"type": "integer", "minimum": 0, "maximum": 10}
    req += ["kind", "reason", "score"]
    return {"type": "object",
            "properties": {"results": {"type": "array", "items": {"type": "object", "properties": item, "required": req}}},
            "required": ["results"]}


PROGRAM_SYSTEM = """너는 대학생의 비교과 프로그램 추천 도우미다. 학생 정보와 번호가 붙은 프로그램 목록을 읽고, 프로그램마다 이 학생에게 추천할 만한 정도를 판단한다.
모든 프로그램에 대해 {"results": [{"i": 번호, "eligible": 참/거짓, "kind": 분류, "reason": 이유, "score": 점수}, ...]} JSON으로만 답한다.

eligible: 학생이 신청할 수 있는 대상이면 true. 대상이 대학원생 전용이거나, 학생의 소속 캠퍼스가 아닌 캠퍼스 전용이거나, 다른 단과대·학과 소속 전용이거나, 졸업 예정자 전용이면 false. 대상 정보가 없으면 true.

kind는 아래 네 가지 중 하나다. 위에서부터 차례로 보고 처음 맞는 것을 고른다. 제목과 상세에 적힌 내용만 근거로 삼고, 적혀 있지 않은 내용은 추측하지 않는다.
1. "해당없음" (score 0~1): eligible이 false인 프로그램.
2. "진로직결" (score 7~10): 학생 정보에 적힌 진로 분야의 기술이나 직무를 직접 다루는 교육·실습·대회·인턴, 또는 학생 정보에 적힌 관심 활동에 해당하는 프로그램.
3. "도움" (score 4~6): 진로 분야는 아니지만 취업 준비·학습·일반 역량에 도움이 되는 프로그램(직무 아카데미, 취업 컨설팅, 학습 상담, 다른 분야 자격증).
4. "일반" (score 0~3): 건강·봉사·심리·단순 행사·시설 대여처럼 진로와 관계없는 프로그램.

reason은 한국어 한 문장(40자 이내)으로, 글에 적힌 사실만 쓴다."""

NOTICE_SYSTEM = """너는 대학생의 학사 비서다. 학생 정보와 번호가 붙은 공지 목록을 읽고, 공지마다 이 학생이 놓치면 안 되는 정도를 판단한다.
모든 공지에 대해 {"results": [{"i": 번호, "kind": 분류, "reason": 이유, "score": 점수}, ...]} JSON으로만 답한다.

kind는 아래 다섯 가지 중 하나다. 위에서부터 차례로 맞는지 보고, 처음 맞는 것을 고른다. 제목과 본문에 적힌 내용만 근거로 삼고, 적혀 있지 않은 내용은 추측하지 않는다.
1. "해당없음" (score 0~2): 이 학생이 대상이 아닌 글.
   - 재입학(제적·자퇴한 사람이 다시 입학하는 절차), 편입, 전과, 신입생·입학생, 대학원, 졸업 예정자·졸업 대상자 전용 안내
   - 학생의 소속 캠퍼스가 아닌 다른 캠퍼스의 시설·행사
   - 다른 전공 준비반, 특정 지역 출신·특정 가정 형편 같은 조건이 붙은 선발
   - 신착 도서·베스트셀러 같은 단순 홍보
2. "수강과목" (score 8~10): 출처가 "e-Class 과목공지"인 글. 학생이 듣는 과목의 공지다.
3. "학사필수" (score 8~10): 수강신청, 계절학기, 등록금, 성적, 시험, 강의평가, 복수전공, 휴학·복학에 관한 글. 이 주제가 아니면 학사필수가 아니다.
4. "진로직결" (score 7~9): 학생 정보에 적힌 진로 분야나 관심 활동이 글에 직접 적혀 있는 모집·특강·대회.
5. "일반" (score 3~5): 나머지. 재학생이면 참여할 수 있는 행사·특강·장학·건강·시설·도서관 이용 안내.

주의:
- 기업 이름이나 "모집", "선발", "특강"이라는 말만으로 진로직결로 보지 않는다.
- reason은 한국어 한 문장(40자 이내)으로, 글에 적힌 사실만 쓴다. 학생 정보를 길게 되풀이하지 않는다."""

# 진로 낱말. Ollama를 쓸 수 없을 때의 키워드 점수와, 모델이 '진로직결'이라고 답했을 때의 확인에 함께 쓴다.
FALLBACK_KEYWORDS = {
    3: ["임베디드", "시스템", "운영체제", "커널", "리눅스", "반도체", "하드웨어", "보안", "컴퓨터구조", "펌웨어", "FPGA"],
    2: ["인턴", "현장실습", "해커톤", "공모전", "SW", "소프트웨어", "개발", "코딩", "AI", "인공지능", "자격증", "Claude",
        "학부연구생", "연구생", "경진대회"],
    1: ["직무", "취업", "프로젝트", "캠프", "아카데미"],
}
CAREER_WORDS = FALLBACK_KEYWORDS[3] + FALLBACK_KEYWORDS[2]
EXCLUDE_HINTS = ["대학원생", "서울캠퍼스", "인문대학", "외국인 유학생 전용"]
NOTICE_KEYWORDS_HIGH = ["수강", "등록", "졸업", "복수전공", "다전공", "휴학", "복학", "장학", "인턴", "현장실습",
                        "해커톤", "공모전", "연구생", "시험", "성적", "임베디드", "보안", "시스템", "SW", "소프트웨어"]
# '학사필수'라고 답한 글에 실제로 있어야 하는 낱말
ACADEMIC_WORDS = ["수강", "계절학기", "등록", "성적", "시험", "고사", "강의평가", "복수전공", "다전공", "휴학", "복학",
                  "학점", "졸업", "학사", "개강", "종강"]
# 제목에 있으면 재학생에게 해당하지 않는 안내 (학생 정보에 같은 낱말이 있으면 건너뜀)
NOT_FOR_ME = [("재입학", r"재입학"), ("편입", r"편입"), ("전과", r"전과\s*\(부\)|전과\s*(모집|시행|안내|신청)"),
              ("신입생", r"신입생|입학생"), ("졸업", r"졸업\s*(대상자|예정)")]
CAMPUS_NAMES = ("다빈치", "안성", "서울")


def has_keyword(kw: str, text: str) -> bool:
    """낱말이 글에 있는지. 영문 낱말(AI, SW)은 다른 영어 단어의 일부(email, answer)와 구분한다."""
    if kw.isascii():
        return re.search(rf"(?<![A-Za-z]){re.escape(kw)}(?![A-Za-z])", text, flags=re.I) is not None
    return kw in text


class Ollama:
    def __init__(self, host: str, model: str, timeout: int = 180):
        self.host, self.model, self.timeout = host, model, timeout
        self._send_think = True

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
            # 생각(thinking)을 끈다: Qwen3 계열은 켜 두면 생각에 토큰을 다 쓰고 답이 비어 온다(실제 확인).
            "think": False,
            "options": {"temperature": 0, "num_ctx": NUM_CTX, "num_predict": NUM_PREDICT},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if schema:
            body["format"] = schema
        if not self._send_think:
            body.pop("think")
        r = requests.post(f"{self.host}/api/chat", json=body, timeout=self.timeout)
        if r.status_code == 400 and "think" in body and "think" in r.text.lower():
            # think 항목을 받지 않는 모델·예전 Ollama: 빼고 다시 보낸다
            self._send_think = False
            body.pop("think")
            r = requests.post(f"{self.host}/api/chat", json=body, timeout=self.timeout)
        r.raise_for_status()
        data = r.json()
        msg = data.get("message", {}) or {}
        # 생각을 하는 모델은 <think>…</think>가 답에 섞일 수 있어 제거한다
        text = strip_thinking(msg.get("content", ""))
        if not text:
            raise ValueError(f"빈 답 (done_reason={data.get('done_reason')}, 생각 {len(msg.get('thinking') or '')}자, "
                             f"입력 {data.get('prompt_eval_count')}·생성 {data.get('eval_count')} 토큰)")
        return text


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
            if has_keyword(kw, text):
                score += w
                hits.append(kw)
    p.score = min(10, score)
    p.eligible = not any(h in text for h in EXCLUDE_HINTS)
    p.reason = f"키워드: {', '.join(hits[:4])}" if hits else "관련 키워드 없음"
    p.judged_by = "keyword"


def keyword_judge_notice(n: Notice, profile: str = "") -> None:
    text = f"{n.title} {n.detail}"
    hits = [k for k in NOTICE_KEYWORDS_HIGH if has_keyword(k, text)]
    base = 6 if n.source in ("e-Class 과목공지", "소프트웨어학부", "예술공학부") else 3
    n.score = min(10, base + 2 * len(hits))
    n.reason = f"키워드: {', '.join(hits[:3])}" if hits else f"{n.source} 공지"
    n.judged_by = "keyword"
    word = _not_for_me(n.title, profile)
    if word:
        n.score, n.reason = min(n.score, 2), f"{word} 대상 안내라 해당 없음"


# ---------------------------------------------------------------- 모델 답을 글과 대조해 바로잡기
def _not_for_me(title: str, profile: str) -> str:
    for word, pattern in NOT_FOR_ME:
        if word in profile or (word == "졸업" and "4학년" in profile):
            continue
        if re.search(pattern, title):
            return word
    return ""


def apply_notice_result(n: Notice, r: dict, profile: str, model: str) -> None:
    """모델 답(kind, score, reason)을 공지에 적용한다. 글에서 확인되는 조건과 어긋나면 점수를 고치고 이유를 바꿔 적는다."""
    kind = str(r.get("kind", ""))
    n.score = max(0, min(10, int(r.get("score", 0))))
    n.reason = str(r.get("reason", "")).strip()[:80]
    n.judged_by = f"ollama:{model}"
    text = f"{n.title} {n.detail}"
    fixed = ""
    word = _not_for_me(n.title, profile)
    if word and n.score > 2:
        n.score, fixed = 2, f"{word} 대상 안내라 해당 없음"
    elif n.source == "e-Class 과목공지" and n.score < 8:
        n.score, fixed = 8, "듣는 과목의 공지"
    elif kind == "학사필수" and n.score > 5 and not any(has_keyword(k, text) for k in ACADEMIC_WORDS):
        n.score, fixed = 5, "학사 절차에 관한 글이 아니어서 일반 안내로 분류"
    elif kind == "진로직결" and n.score > 5 and not any(has_keyword(k, text) for k in CAREER_WORDS):
        n.score, fixed = 5, "진로 분야가 글에 적혀 있지 않아 일반 안내로 분류"
    if fixed:
        n.reason, n.judged_by = fixed, f"ollama:{model}+규칙"


def _target_campus(p: Program) -> str:
    """레인보우 상세의 '대상 캠퍼스 > 대학 > 학부 > 학년 > 대상' 줄에서 캠퍼스 부분. 없으면 빈 문자열."""
    m = re.search(r"대상\s+([^>]{2,20}?)\s*>", p.detail or "")
    return m.group(1).strip() if m else ""


def apply_program_result(p: Program, r: dict, campus: str, model: str) -> None:
    """모델 답을 비교과에 적용한다. 신청 대상은 상세의 '대상' 줄과 제목으로 다시 확인한다."""
    kind = str(r.get("kind", ""))
    p.score = max(0, min(10, int(r.get("score", 0))))
    p.eligible = bool(r.get("eligible", True))
    p.reason = str(r.get("reason", "")).strip()[:80]
    p.judged_by = f"ollama:{model}"
    text = f"{p.title} {p.detail}"
    mine = [c for c in CAMPUS_NAMES if c in campus]
    others = [c for c in CAMPUS_NAMES if c not in mine] if mine else []
    target = _target_campus(p)
    other_campus = next((c for c in others if c in target or p.title.startswith(f"[{c}]")), "")
    fixed = ""
    if other_campus:
        p.eligible, p.score, fixed = False, min(p.score, 1), f"대상이 {other_campus}캠퍼스 전용"
    elif not p.eligible and not any(w in text for w in ("대학원", "졸업", "수료", "전용", "소속")) \
            and (not target or "모든" in target or any(c in target for c in mine)):
        p.eligible, fixed = True, "대상 제한이 글에 없어 신청 가능으로 표시"
    elif kind == "진로직결" and p.score > 6 and not any(has_keyword(k, text) for k in CAREER_WORDS):
        p.score, fixed = 6, "진로 분야가 글에 적혀 있지 않아 한 단계 낮춤"
    if fixed:
        p.reason, p.judged_by = fixed, f"ollama:{model}+규칙"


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
            i = int(r["i"])
            int(r.get("score", 0))
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= i < len(lines):
            out[i] = r
    return out


def _ask(llm: Ollama, system: str, header: str, lines: list[str], schema: dict) -> dict[int, dict]:
    """묶음 하나를 묻는다. 답이 비었거나 형식이 틀리면 반으로 나눠 다시 묻고, 빠진 항목만 한 번 더 묻는다.
    연결 오류·시간 초과는 다시 묻지 않는다(꺼진 Ollama에 요청을 늘리지 않기 위해)."""
    try:
        res = _run_batch(llm, system, header, lines, schema)
    except requests.RequestException as e:
        log.warning("Ollama 요청 실패 → 이 묶음은 키워드로 대체: %s", e)
        return {}
    except Exception as e:  # noqa: BLE001  답 형식 문제
        if len(lines) == 1:
            log.warning("Ollama 답을 읽지 못함 → 이 항목은 키워드로 대체: %s", e)
            return {}
        log.info("Ollama 답을 읽지 못해 묶음(%d건)을 나눠 다시 묻습니다: %s", len(lines), e)
        mid = len(lines) // 2
        left = _ask(llm, system, header, lines[:mid], schema)
        right = _ask(llm, system, header, lines[mid:], schema)
        return {**left, **{mid + i: r for i, r in right.items()}}
    missing = [i for i in range(len(lines)) if i not in res]
    if missing and len(missing) < len(lines):
        again = _ask(llm, system, header, [lines[i] for i in missing], schema)
        res.update({missing[j]: r for j, r in again.items()})
    return res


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
        res = _ask(llm, PROGRAM_SYSTEM, header, lines, _batch_schema(True))
        for i, p in enumerate(batch):
            if i in res:
                apply_program_result(p, res[i], campus, llm.model)
            else:
                keyword_judge(p)


def judge_notices(llm: Ollama | None, profile: str, campus: str, notices: list[Notice]) -> None:
    if not notices:
        return
    if llm is None:
        for n in notices:
            keyword_judge_notice(n, profile)
        return
    header = f"[학생 정보]\n{profile.strip()}\n소속 캠퍼스: {campus}\n\n[공지 목록]"
    batches = list(_chunks(notices, NOTICE_BATCH))
    for bi, batch in enumerate(batches, 1):
        print(f"  AI 판단 중: 공지 {bi}/{len(batches)}묶음", flush=True)
        lines = [f"출처: {n.source} / 게시일: {n.date}\n제목: {n.title}"
                 + (f"\n본문 일부: {n.detail[:300]}" if n.detail else "") for n in batch]
        res = _ask(llm, NOTICE_SYSTEM, header, lines, _batch_schema(False))
        for i, n in enumerate(batch):
            if i in res:
                apply_notice_result(n, res[i], profile, llm.model)
            else:
                keyword_judge_notice(n, profile)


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
