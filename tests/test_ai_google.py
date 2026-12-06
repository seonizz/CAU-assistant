"""AI 묶음 판단(가짜 Ollama 서버)과 구글 캘린더·Gmail 처리(가짜 HTTP 응답) 테스트."""
import base64
import email
import json
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer

from googleapiclient.http import HttpMockSequence

from cau_assistant import ai, events
from cau_assistant.google_api import Calendar, send_mail
from cau_assistant.models import Notice, Program
from cau_assistant.parse import parse_assignments
from tests.test_parse import SCHED

CALLS = []


class FakeOllama(BaseHTTPRequestHandler):
    mode = "good"

    def log_message(self, *a):
        pass

    def _send(self, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._send({"models": [{"name": "qwen2.5:7b"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        CALLS.append(body)
        user = body["messages"][1]["content"]
        n = user.count("\n\n[") + (1 if "\n[0]" in user or "[0]" in user else 0)
        if self.mode == "garbage":
            return self._send({"message": {"content": "이건 JSON이 아님"}})
        items = []
        for i in range(n):
            if self.mode == "partial" and i == 1:
                continue        # 한 건 빠뜨림 → 그 건만 키워드로 대체돼야 함
            r = {"i": i, "score": 8, "reason": f"테스트 {i}"}
            if "eligible" in json.dumps(body.get("format", {})):
                r["eligible"] = True
            items.append(r)
        self._send({"message": {"content": json.dumps({"results": items}, ensure_ascii=False)}})


def _server(mode):
    h = type("H", (FakeOllama,), {"mode": mode})
    srv = HTTPServer(("127.0.0.1", 0), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, ai.Ollama(f"http://127.0.0.1:{srv.server_port}", "qwen2.5:7b")


def _programs(k):
    return [Program(id=str(i), no=str(i), title=f"임베디드 캠프 {i}", url="", apply_start=None, apply_end=None,
                    course_start=None, course_end=None) for i in range(k)]


def _notices(k):
    return [Notice(id=f"n{i}", source="학교 홈페이지", title=f"공지 {i}", url="", date=date(2026, 12, 3)) for i in range(k)]


def test_batches_reduce_calls():
    CALLS.clear()
    srv, llm = _server("good")
    assert llm.available()
    ps, ns = _programs(12), _notices(23)
    ai.judge_programs(llm, "프로필", "다빈치", ps)
    ai.judge_notices(llm, "프로필", "다빈치", ns)
    srv.shutdown()
    assert len(CALLS) == 3 + 5                               # 12건 → 5·5·2, 23건 → 5·5·5·5·3
    assert all(p.judged_by == "ollama:qwen2.5:7b" and p.score == 8 and p.eligible for p in ps)
    assert all(n.judged_by == "ollama:qwen2.5:7b" for n in ns)
    assert ns[22].reason == "테스트 2"                        # 세 번째 묶음의 2번 = 전체 22번


def test_partial_is_asked_again_and_garbage_falls_back_to_keywords():
    srv, llm = _server("partial")
    ps = _programs(3)
    ai.judge_programs(llm, "프로필", "다빈치", ps)
    srv.shutdown()
    # 한 건이 빠진 답: 빠진 건만 한 번 더 물어서 채운다 (예전에는 키워드로 대체)
    assert [p.judged_by for p in ps] == ["ollama:qwen2.5:7b"] * 3
    srv, llm = _server("garbage")
    ns = _notices(2)
    ai.judge_notices(llm, "프로필", "다빈치", ns)
    srv.shutdown()
    assert all(n.judged_by == "keyword" and n.score is not None for n in ns)


def test_calendar_sync_create_update_skip():
    evs = [e for e in (events.from_assignment(a) for a in parse_assignments(SCHED)) if e][:2]
    state = {}
    http = HttpMockSequence([
        ({"status": "200"}, json.dumps({"id": "cal123"})),                       # calendars.insert (처음)
        ({"status": "200"}, json.dumps({"id": evs[0].id})),                      # 1번 일정 새로 만들기
        ({"status": "409"}, json.dumps({"error": {"code": 409, "message": "duplicate"}})),  # 2번은 이미 있음
        ({"status": "200"}, json.dumps({"id": evs[1].id})),                      # → update
    ])
    stats = Calendar(None, "CAU 학사 (자동)", state, http=http).sync(evs)
    assert stats == {"created": 1, "updated": 1, "unchanged": 0, "failed": 0}
    assert state["calendar_id"] == "cal123" and len(state["fingerprints"]) == 2

    # 내용이 그대로면 구글에 아무 요청도 보내지 않음(캘린더 존재 확인 1번만)
    http2 = HttpMockSequence([({"status": "200"}, json.dumps({"id": "cal123"}))])
    stats2 = Calendar(None, "CAU 학사 (자동)", state, http=http2).sync(evs)
    assert stats2 == {"created": 0, "updated": 0, "unchanged": 2, "failed": 0}


class RecordingHttp(HttpMockSequence):
    """가짜 응답을 돌려주면서, 보낸 요청 본문을 기록한다."""
    def __init__(self, iterable):
        super().__init__(iterable)
        self.bodies = []

    def request(self, uri, method="GET", body=None, headers=None, redirections=1, connection_type=None):
        self.bodies.append(body)
        return super().request(uri, method, body, headers, redirections, connection_type)


def test_gmail_message_is_utf8_html():
    from email.header import decode_header, make_header
    http = RecordingHttp([({"status": "200"}, json.dumps({"id": "m1"}))])
    send_mail(None, "me@gmail.com", "[CAU 학사 비서] 12/06(일) 정리 · 꼭 볼 공지 2", "<b>한글 본문</b>", http=http)
    raw = json.loads(http.bodies[-1])["raw"]
    msg = email.message_from_bytes(base64.urlsafe_b64decode(raw))
    assert msg["To"] == "me@gmail.com"
    assert str(make_header(decode_header(msg["Subject"]))) == "[CAU 학사 비서] 12/06(일) 정리 · 꼭 볼 공지 2"
    assert msg.get_content_type() == "text/html" and "한글 본문" in msg.get_payload(decode=True).decode("utf-8")


class FakeQwen35(FakeOllama):
    """설치된 모델이 qwen3.5:4b뿐이고, 답에 <think> 블록과 ```json 표시가 섞여 오는 경우."""
    def do_GET(self):
        self._send({"models": [{"name": "nomic-embed-text:latest"}, {"name": "qwen3.5:4b"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        CALLS.append(body)
        n = body["messages"][1]["content"].count("\n\n[") + 1
        items = [{"i": i, "score": 7, "reason": "관련"} for i in range(n)]
        txt = "<think>\n음, 학생 정보를 보면...\n</think>\n\n```json\n" + json.dumps({"results": items}, ensure_ascii=False) + "\n```"
        self._send({"message": {"content": txt}})


def test_auto_model_and_thinking_output():
    CALLS.clear()
    srv = HTTPServer(("127.0.0.1", 0), FakeQwen35)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    llm = ai.Ollama(f"http://127.0.0.1:{srv.server_port}", "qwen2.5:7b")   # 설정은 2.5인데 설치된 건 3.5
    assert llm.available() and llm.model == "qwen3.5:4b"
    ns = _notices(3)
    ai.judge_notices(llm, "프로필", "다빈치", ns)
    srv.shutdown()
    assert CALLS[-1]["model"] == "qwen3.5:4b"
    assert all(n.judged_by == "ollama:qwen3.5:4b" and n.score == 7 for n in ns)
    assert ai.strip_thinking("<think>x</think>\n요약입니다") == "요약입니다"
