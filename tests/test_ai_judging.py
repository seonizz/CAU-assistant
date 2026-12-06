"""2026-12-07에 사용자 PC의 Ollama(qwen3.5:4b)에서 실제로 확인한 문제를 재현하는 테스트.

- '생각(thinking)'이 켜진 채로 요청하면 생각에 토큰을 다 쓰고 답(content)이 빈 문자열로 온다
  (done_reason="length", prompt 842 + 생성 3254 = 기본 문맥 4096).
- 작은 모델은 재입학 안내를 '학사필수'로, 기업 이름만 있는 글을 '진로직결'로 분류하는 실수를 한다.
- 소프트웨어학부 상세 본문에 이전글/다음글/목록(다른 공지 제목)이 섞여 들어갔다.
"""
import json
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer

from cau_assistant import ai
from cau_assistant.models import Notice, Program
from cau_assistant.parse import parse_cse_detail

CALLS = []
PROFILE = "중앙대학교 예술공학부 2학년 학부생, 소프트웨어학부 복수전공. 진로: 시스템 프로그래밍, 임베디드."
CAMPUS = "다빈치캠퍼스(안성)"


class Handler(BaseHTTPRequestHandler):
    mode = "good"

    def log_message(self, *a):
        pass

    def _send(self, obj, status=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._send({"models": [{"name": "qwen3.5:4b"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        CALLS.append(body)
        n = body["messages"][1]["content"].count("\n\n[")
        if self.mode == "old" and "think" in body:
            return self._send({"error": 'registry.ollama.ai/library/x does not support thinking'}, 400)
        if self.mode == "length" and n > 2:
            # 생각에 토큰을 다 써서 답이 비어 오는 실제 응답 모양
            return self._send({"message": {"content": "", "thinking": "Let me think... " * 50},
                               "done_reason": "length", "prompt_eval_count": 842, "eval_count": 3254})
        items = [{"i": i, "kind": "일반", "reason": f"테스트 {i}", "score": 4, "eligible": True} for i in range(n)]
        self._send({"message": {"content": json.dumps({"results": items}, ensure_ascii=False)}, "done_reason": "stop"})


def _server(mode):
    CALLS.clear()
    srv = HTTPServer(("127.0.0.1", 0), type("H", (Handler,), {"mode": mode}))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, ai.Ollama(f"http://127.0.0.1:{srv.server_port}", "qwen3.5:4b")


def _notice(title, source="학교 홈페이지", detail=""):
    return Notice(id=title, source=source, title=title, url="", date=date(2026, 12, 3), detail=detail)


def _program(title, detail=""):
    return Program(id=title, no="1", title=title, url="", apply_start=None, apply_end=None,
                   course_start=None, course_end=None, detail=detail)


def test_request_turns_thinking_off_and_gives_room():
    srv, llm = _server("good")
    ai.judge_notices(llm, PROFILE, CAMPUS, [_notice("공지 1"), _notice("공지 2")])
    srv.shutdown()
    body = CALLS[-1]
    assert body["think"] is False
    assert body["options"]["num_ctx"] >= 8192


def test_empty_answer_splits_batch_instead_of_keywords():
    srv, llm = _server("length")
    ns = [_notice(f"공지 {i}") for i in range(5)]
    ai.judge_notices(llm, PROFILE, CAMPUS, ns)
    srv.shutdown()
    assert [n.judged_by for n in ns] == ["ollama:qwen3.5:4b"] * 5
    assert len(CALLS) > 1


def test_ollama_that_rejects_think_field_is_retried_without_it():
    srv, llm = _server("old")
    ns = [_notice("공지 1"), _notice("공지 2")]
    ai.judge_notices(llm, PROFILE, CAMPUS, ns)
    srv.shutdown()
    assert all(n.judged_by == "ollama:qwen3.5:4b" for n in ns)
    assert "think" not in CALLS[-1]


def test_connection_failure_does_not_multiply_calls(monkeypatch):
    calls = []

    class Down(ai.Ollama):
        def chat(self, *a, **k):
            calls.append(1)
            raise ai.requests.ConnectionError("down")

    ns = [_notice(f"공지 {i}") for i in range(5)]
    ai.judge_notices(Down("http://x", "m"), PROFILE, CAMPUS, ns)
    assert len(calls) == 1 and all(n.judged_by == "keyword" for n in ns)


# ---- 모델이 실제로 했던 실수를 코드가 바로잡는지 (2026-12-07 실제 답 기준)
def _apply_notice(title, kind, score, source="학교 홈페이지", detail="", profile=PROFILE):
    n = _notice(title, source, detail)
    ai.apply_notice_result(n, {"kind": kind, "score": score, "reason": "모델이 쓴 이유"}, profile, "m")
    return n


def test_notice_guards_fix_observed_mistakes():
    assert _apply_notice("2027학년도 1학기 재입학 신청 안내", "학사필수", 9).score <= 2
    assert _apply_notice("2027학년도 전과(부) 모집 일정 안내", "학사필수", 9).score <= 2
    assert _apply_notice("[중요] 2027년 2월 졸업대상자 졸업예정신고서 제출 안내", "학사필수", 10).score <= 2
    assert _apply_notice("2026학년도 12월 건강센터 (다빈치) 행사 안내 캘린더", "학사필수", 8).score <= 5
    assert _apply_notice("2027년 삼성드림클래스 대학생멘토 선발 공고", "진로직결", 8).score <= 5
    assert _apply_notice("[게임엔진I]14주차 면담 순서 공지", "일반", 3, source="e-Class 과목공지").score >= 8


def test_notice_guards_leave_correct_answers_alone():
    n = _apply_notice("2026-동계 계절학기 추가 수강신청 안내 (~12.15 (화))", "학사필수", 9)
    assert n.score == 9 and n.reason == "모델이 쓴 이유" and n.judged_by == "ollama:m"
    assert _apply_notice("임베디드 리눅스 학부연구생 모집", "진로직결", 9).score == 9
    # 4학년이라고 적은 학생에게는 졸업 안내를 낮추지 않는다
    senior = "예술공학부 4학년 학부생"
    assert _apply_notice("2027년 2월 졸업대상자 졸업예정신고서 제출 안내", "학사필수", 10, profile=senior).score == 10


def test_keyword_match_respects_english_word_boundaries():
    assert ai.has_keyword("AI", "생성형 AI 활용 공모전")
    assert not ai.has_keyword("AI", "문의처 mirim@cau.ac.kr detail email")
    assert not ai.has_keyword("SW", "answer the question")
    assert ai.has_keyword("임베디드", "임베디드시스템설계")


def _apply_program(title, detail, eligible, kind="도움", score=5):
    p = _program(title, detail)
    ai.apply_program_result(p, {"kind": kind, "score": score, "eligible": eligible, "reason": "모델이 쓴 이유"}, CAMPUS, "m")
    return p


def test_program_guards_use_the_target_line():
    seoul = "과정유형 학생활동 대상 서울캠퍼스 > 사범대학 > 영어교육과 > 모든 학년 > 학부생 선발방식 선착순"
    p = _apply_program("2026-2학기 영어교육과정 개발 발표회", seoul, eligible=True)
    assert p.eligible is False and p.score <= 1
    everyone = "대상 모든 캠퍼스 > 모든 대학 > 모든 학부(과) > 모든 학년 > 모든 대상 선발방식 선착순"
    p = _apply_program("2026학년도 다빈치캠퍼스 행정인턴 채용공고", everyone, eligible=False, kind="해당없음", score=0)
    assert p.eligible is True
    p = _apply_program("[서울] AI 면접 대비_화상면접실 대여 서비스", "", eligible=True)
    assert p.eligible is False
    p = _apply_program("동계방학 금융권 직무아카데미", everyone, eligible=True, kind="진로직결", score=9)
    assert p.score <= 6
    p = _apply_program("임베디드 리눅스 디바이스 드라이버 실습 캠프", everyone, eligible=True, kind="진로직결", score=9)
    assert p.score == 9 and p.eligible is True


# ---- 소프트웨어학부 상세 본문 (2026-12-07 실제 페이지 구조: .board > .header, .detail, table.prev-next-article, form#listpage_form)
CSE_DETAIL = """<div class="board"><div class="title"><h2>공지사항&뉴스</h2></div>
<div class="header"><h3>2027학년도 1학기 재입학 시행 안내</h3><div><span>2026-12-01</span><span>조회수: 3,866</span></div></div>
<div class="detail"><div class="files"><script>function goLocation(){}</script><span>붙임2. 재입학 원서.hwp</span></div>
<p>재입학 신청 기간은 1월 4일부터입니다.</p></div>
<table class="table-basic prev-next-article"><tfoot><tr><th>이전글</th><td>공학학술제 특강 안내(NC소프트 12/1)</td></tr></tfoot></table>
<div class="buttons"><button>목록</button></div>
<form id="listpage_form"><table><tbody><tr><td>2026학년도 2학기 기말시험 공정관리 지침 안내</td></tr></tbody></table></form></div>"""


def test_cse_detail_is_only_the_body():
    text = parse_cse_detail(CSE_DETAIL)
    assert "재입학 신청 기간은 1월 4일부터" in text
    assert "기말시험" not in text and "공학학술제" not in text and "goLocation" not in text
