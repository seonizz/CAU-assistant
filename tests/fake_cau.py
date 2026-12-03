"""통합 테스트용 가짜 학교 서버: e-Advisor, 레인보우, 소프트웨어학부, 예술공학부.

실제 사이트에서 확인한 응답 구조(경로, JSON 키, HTML 구조, 로그인 리다이렉트)를 그대로 흉내 낸다.
로그인 화면은 사람이 로그인하는 것처럼 1.5초 뒤 스스로 로그인 폼을 제출한다.
"""
from __future__ import annotations

import json
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HITS: Counter = Counter()

SCHED = {"memPreschedList": [
    {"schedTodo": "Lab Results Submission", "doneYn": "N", "schedDetailTypeNm": "과제", "source": "ECLASS",
     "schedFrDate2": "2026-12-01T1500Z", "schedToDate2": "2026-12-06T1459Z", "sbjtNoNm": "피지컬컴퓨팅과제어", "sbjtNo": "55403"},
    {"schedTodo": "Midterm Quiz", "doneYn": "Y", "schedDetailTypeNm": "퀴즈 및 설문",
     "schedFrDate2": "2026-10-26T0530Z", "schedToDate2": "2026-10-26T0700Z", "sbjtNoNm": "피지컬컴퓨팅과제어", "sbjtNo": "55403"},
    {"schedTodo": "[과제 4] 현재 개발 상황과 피드백 질문", "doneYn": "N", "schedDetailTypeNm": "과제",
     "schedFrDate2": "2026-11-29T1500Z", "schedToDate2": "2026-12-07T1459Z", "sbjtNoNm": "게임엔진I", "sbjtNo": "54598"},
    {"schedTodo": "연구실안전 수료증 업로드", "doneYn": "N", "schedDetailTypeNm": "과제",
     "schedFrDate2": "TZ", "schedToDate2": "TZ", "sbjtNoNm": "컴퓨터그래픽스", "sbjtNo": "21449"},
]}
ACAD = {"memAcademicCalendar": [
    {"menuNm": "2026년 2학기 강의평가 실시", "frDt": 1796050800000, "toDt": 1798469999000, "frDt2": "12.01", "toDt2": "12.28", "year": "2026"},
    {"menuNm": "2027년 1학기 전공개방모집 희망전공 신청 ...", "frDt": 1796050800000, "toDt": 1799074799000, "frDt2": "12.01", "toDt2": "01.04", "year": "2026"},
    {"menuNm": "[2027-1]초청학생 지원", "frDt": 1792368000000, "toDt": 1796914740000, "frDt2": "10.19", "toDt2": "12.10", "year": "2027"},
]}
COURSES = [("21449", "컴퓨터그래픽스", "01"), ("55403", "피지컬컴퓨팅과제어", "02")]


def _attitude(late: int) -> str:
    return (f'<form id="subjectForm"></form><div class="attitude"><div class="row row-sm">'
            f'<div class="col"><span> 전자출결<a href="javascript:;"><strong class="sr-only">바로가기</strong></a> </span>'
            f'<ul><li>결석<strong>0</strong></li><li>지각<strong>{late}</strong></li></ul></div>'
            f'<div class="col"><span> 이클래스<a href="javascript:;"><strong class="sr-only">바로가기</strong></a> </span>'
            f'<ul><li>결석<strong>0</strong></li><li>지각<strong>0</strong></li></ul></div></div></div>')


def _enotice(code: str) -> str:
    items = {
        "02": [("https://www.cau.ac.kr/cms/FR_CON/BoardView.do?BBS_SEQ=30391", "[모집] 2026년 CAU ICAN-LABs 예비창업탐색팀 모집", "2026.12.03"),
               ("https://www.cau.ac.kr/cms/FR_CON/BoardView.do?BBS_SEQ=30390", "2027학년도 1학기 재입학 신청 안내", "2026.12.03"),
               ("https://www.cau.ac.kr/cms/FR_CON/BoardView.do?BBS_SEQ=30100", "2026 여름 캠퍼스 행사", "2026.08.01")],
        "07": [("https://eclass3.cau.ac.kr/courses/148591/discussion_topics/495010", "[컴퓨터그래픽스][기말고사 예정 공지] => 12월 17일 (목요일) 야간", "2026.11.30")],
        "01": [("javascript:common.doBoardPop('10000460');", "2026학년도 생성형 AI X CAU e-Advisor 활용 사례 공모전", "2026.11.12")],
    }.get(code, [])
    return "".join(f'<li class="row"><a class="col" href="{h}">{t}</a><span class="date col">{d}</span></li>' for h, t, d in items)


def _rainbow_rows(page: int) -> str:
    rows = []
    titles = ["[SW중심대학] 임베디드 리눅스 시스템 해커톤", "[건강센터] 체성분 분석", "2026학년도 동계방학 Claude 집중 실습 과정",
              "[인재개발센터] 금융권 직무아카데미", "생활관 힐링카우 영화이야기"]
    for i in range(10):
        gid = 9000 - (page - 1) * 10 - i
        t = titles[i % len(titles)] + f" #{gid}"
        rows.append(f'<tr><td> {gid} </td><td class="tal"><a href="/site/reservation/lecture/lectureDetail?reservegroupid=1&amp;'
                    f'menuid=001002002&amp;lecturegroupid={gid}" class="line">{t}</a></td>'
                    f'<td class="tal">2026-12-01 ~<br>2027-01-1{i % 9}</td><td class="tal">2027-01-10 ~<br>2027-01-20</td>'
                    f'<td><span class="ico_s"><img alt="도전역량" src="x.png"></span></td><td> 100점 </td>'
                    f'<td><span class="color12 u_line">신청가능</span></td></tr><tr><td colspan="7"></td></tr>')
    return f"<html><body><table><tbody>{''.join(rows)}</tbody></table></body></html>"


AUTO_LOGIN = """<script>setTimeout(function(){{ document.getElementById('f').submit(); }}, 1500);</script>"""


class Handler(BaseHTTPRequestHandler):
    site = ""

    def log_message(self, *a):
        pass

    # ---------------------------------------------------------------- helpers
    def _cookie(self, name):
        return f"{name}=ok" in (self.headers.get("Cookie") or "")

    def _send(self, body, ctype="text/html; charset=utf-8", status=200, headers=None):
        b = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _redirect(self, loc, cookie=None):
        h = {"Location": loc}
        if cookie:
            h["Set-Cookie"] = f"{cookie}=ok; Path=/"
        self._send("", status=302, headers=h)

    def _form(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n).decode("utf-8") if n else ""
        return raw

    # ---------------------------------------------------------------- routing
    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def _route(self, method):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        HITS[f"{self.site} {method} {u.path}"] += 1
        getattr(self, f"_{self.site}")(method, u.path, q)

    # e-Advisor (쿠키 EADV)
    def _eadv(self, m, path, q):
        logged = self._cookie("EADV")
        if path == "/login/loginForm.do":
            return self._send(f'<form id="f" method="post" action="/login/doLogin"><input name="userId"></form>{AUTO_LOGIN}')
        if path == "/login/doLogin":
            return self._redirect("/main/main.do", cookie="EADV")
        if not logged:   # 실제 사이트처럼 로그인 화면으로 리다이렉트
            return self._redirect("/login/loginForm.do")
        body = self._form() if m == "POST" else ""
        if path == "/main/main.do":
            return self._send("<html><body>e-Advisor main</body></html>")
        if path == "/learningSupport/schedule/totalScheduleInfo.do":
            return self._send('<html><script>var pStdNo ="";</script><body>schedule</body></html>')
        if path.endswith("selectPresSchedList.do"):
            return self._send(json.dumps(SCHED, ensure_ascii=False), "application/json; charset=utf-8")
        if path.endswith("selectAcademicCalendarList.do"):
            return self._send(json.dumps(ACAD, ensure_ascii=False), "application/json; charset=utf-8")
        if path == "/learningSupport/currentstate/main.do":
            btns = "".join(f'<li><button type="button" onclick="setSubjectInfo(this);" data-year="2026" data-shtm="2" '
                           f'data-campcd="2" data-sust="3E720" data-sbjtno="{no}" data-clssno="{cl}"><h6>{nm}</h6></button></li>'
                           for no, nm, cl in COURSES)
            return self._send(f'<html><body><ul class="subject-list">{btns}</ul></body></html>')
        if path.endswith("getSubjectInfo.do"):
            late = 1 if "sbjtNo=21449" in body else 0
            return self._send(_attitude(late))
        if path == "/enotice/notice/noticeMain.do":
            return self._send("<html>notice</html>")
        if path.endswith("getNoticePageList.do"):
            code = parse_qs(body).get("alarmSubType", [""])[0]
            return self._send(_enotice(code))
        return self._send("not found", status=404)

    # 레인보우 (쿠키 RB, e-Advisor와 다른 호스트)
    def _rainbow(self, m, path, q):
        logged = self._cookie("RB")
        if path == "/site/inc/message/autherror":
            return self._send(f'<form id="f" method="get" action="/site/member/dologin"></form>로그인이 필요합니다{AUTO_LOGIN}')
        if path == "/site/member/dologin":
            return self._redirect("/site/reservation/lecture/lectureList?menuid=001002002", cookie="RB")
        if path == "/index.jsp":
            return self._redirect("/site/inc/message/autherror" if not logged else "/")
        if not logged:
            return self._redirect("/site/inc/message/autherror?prevurl=/site/member/loginnew")
        if path == "/site/reservation/lecture/lectureList":
            page = int((q.get("currentpage") or ["1"])[0])
            return self._send(_rainbow_rows(page))
        if path == "/site/reservation/lecture/lectureDetail":
            return self._send('<div id="container">메뉴 메뉴 과정유형 기타 신청기간 2026-12-01 대상 다빈치캠퍼스 > 모든 학부 '
                              '강좌내용 라즈베리파이 GPIO 실습 회차 보기 목록</div>')
        return self._send("not found", status=404)

    # 소프트웨어학부 (공개)
    def _cse(self, m, path, q):
        if (q.get("nmode") or [""])[0] == "view":
            return self._send('<div class="board"><style>.x{}</style>공지사항&뉴스 제목 | 조회수: 10 동계 인턴십 모집 안내 본문</div>')
        off = (q.get("offset") or ["1"])[0]
        rows = [("3508", "2027학년도 1학기 재입학 시행 안내", "2026.12.01"), ("3501", "2026학년도 동계 인턴십 모집", "2026.11.25")] \
            if off == "1" else [("3498", "의료 인공지능 산업체 전문가 강연", "2026.11.20")]
        trs = "".join(f'<tr><td><span class="tag blue">공지</span></td><td class="aleft"><a href="?nmode=view&amp;code=oktomato_bbs05'
                      f'&amp;uid={u}&amp;offset=1">{t}</a></td><td>학부사무실</td><td>{d}</td><td>1</td></tr>' for u, t, d in rows)
        return self._send(f"<table><tbody>{trs}</tbody></table>")

    # 예술공학부 (공개 GraphQL)
    def _artech(self, m, path, q):
        req = json.loads(self._form() or "{}")
        if "newsList" in req.get("query", ""):
            pinned = req.get("variables", {}).get("queryNotice")
            lst = [{"id": 842, "createdAt": "2026-12-02T16:30:00.000Z", "isNotice": True, "type": "GUIDE", "title": "2027학년도 1학기 재입학 안내"}] \
                if pinned else [{"id": 820, "createdAt": "2026-11-17T02:32:43.335Z", "isNotice": False, "type": "GUIDE",
                                 "title": "[특강 안내] 온디바이스 AI와 Unity로 만드는 실시간 인터랙티브 아트"}]
            return self._send(json.dumps({"data": {"newsList": lst}}, ensure_ascii=False), "application/json")
        return self._send(json.dumps({"data": {"news": {"id": 842, "content": "<p>재입학 <b>안내</b></p>"}}}), "application/json")


def start(site: str, host: str = "127.0.0.1") -> tuple[ThreadingHTTPServer, str]:
    h = type(f"H_{site}", (Handler,), {"site": site})
    srv = ThreadingHTTPServer((host, 0), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://{host}:{srv.server_port}"
