"""실제 e-Advisor·레인보우 응답 구조를 본뜬 샘플(학번 등은 가림)로 파서와 핵심 로직을 검증한다."""
from datetime import date, datetime, timedelta
from types import SimpleNamespace

from cau_assistant import events, ics, notify, pipeline
from cau_assistant.parse import (KST, attendance_changes, parse_course_buttons, parse_academic, parse_artech_list,
                                 parse_assignments, parse_attendance, parse_cse_detail, parse_cse_list,
                                 parse_enotice_list, parse_rainbow_detail, parse_rainbow_list,
                                 parse_utc_stamp)

SCHED = {"memPreschedList": [
    {"schedTodo": "Lab Results Submission (Last Week + This Week)", "doneYn": "N",
     "schedDetailTypeNm": "과제", "source": "ECLASS", "stdNo": "2025xxxx",
     "schedFrDate2": "2026-12-01T1500Z", "schedToDate2": "2026-12-06T1459Z",
     "sbjtNoNm": "피지컬컴퓨팅과제어", "sbjtNo": "55403"},
    {"schedTodo": "Midterm Quiz", "doneYn": "Y", "schedDetailTypeNm": "퀴즈 및 설문",
     "schedFrDate2": "2026-10-26T0530Z", "schedToDate2": "2026-10-26T0700Z",
     "sbjtNoNm": "피지컬컴퓨팅과제어", "sbjtNo": "55403"},
    {"schedTodo": "Assignment 2: Fridge Chef Agent", "doneYn": "Y", "schedDetailTypeNm": "과제",
     "schedFrDate2": "TZ", "schedToDate2": "TZ", "sbjtNoNm": "인터랙티브 지능형 시스템 설계", "sbjtNo": "59887"},
    {"schedTodo": "[과제 4] 현재 개발 상황과 피드백 질문", "doneYn": "N", "schedDetailTypeNm": "과제",
     "schedFrDate2": "2026-11-29T1500Z", "schedToDate2": "2026-12-07T1459Z",
     "sbjtNoNm": "게임엔진I", "sbjtNo": "54598"},
]}

# 실제 응답: frDt/toDt는 밀리초 타임스탬프
ACAD = {"memAcademicCalendar": [
    {"menuNm": "2026년 2학기 강의평가 실시", "frDt2": "12.01", "toDt2": "12.28", "year": "2026",
     "frDt": 1796050800000, "toDt": 1798469999000},
    {"menuNm": "2027년 1학기 전공개방모집 희망전공 신청 ...", "frDt2": "12.01", "toDt2": "01.04", "year": "2026",
     "frDt": None, "toDt": None},
    {"menuNm": "[2027-1]초청학생 지원", "frDt2": "10.19", "toDt2": "12.10", "year": "2027",
     "frDt": 1792368000000, "toDt": 1796914740000},
]}

ATT_HTML = """<div class="attitude"><div class="row row-sm">
<div class="col"><span>전자출결<a href="#"><strong class="sr-only">바로가기</strong></a></span>
<ul><li>결석<strong>0</strong></li><li>지각<strong>1</strong></li></ul></div>
<div class="col"><span>이클래스<a href="#"><strong class="sr-only">바로가기</strong></a></span>
<ul><li>결석<strong>2</strong></li><li>지각<strong>0</strong></li></ul></div></div></div>"""

ROW = """<tr> <td> 6874 </td> <td class="tal"> <a href="/site/reservation/lecture/lectureDetail?reservegroupid=1&amp;menuid=001002002&amp;submode=lecture&amp;reserveprogramid=L&amp;currentpage=1&amp;lecturegroupid=8754" class="line">[인재개발센터] 2026학년도 동계방학 디지털 직무아카데미</a> </td> <td class="tal">2026-12-03 ~<br>2027-01-15</td> <td class="tal">2026-12-28 ~<br>2027-01-20</td> <td> <span class="ico_s"><img alt="도전역량" src="x.png"></span> <span class="ico_s"><img alt="문제해결 능력" src="y.png"></span> </td> <td> 100점 </td> <td><span class="color12 u_line">신청가능</span></td> </tr>"""
LIST_HTML = f"<table><thead><tr><th>No</th></tr></thead><tbody>{ROW}</tbody></table>"

DETAIL_HTML = """<div id="container">진로설정 역량개발 >역량개발 >비교과프로그램 비교과프로그램 힐링카우 영화이야기
과정유형 기타 > 기타 신청기간 2026-12-03 09:00:00 ~ 2026-12-03 23:59:59 대상 다빈치캠퍼스 > 모든 대학
강좌내용 프로그램명 : 생활관 힐링카우 영화이야기 회차 보기 회차 날짜 교육시간 신청 목록 검색 진로설정</div>"""


def test_utc_stamp_to_kst():
    dt = parse_utc_stamp("2026-12-06T1459Z")
    assert (dt.year, dt.month, dt.day, dt.hour, dt.minute) == (2026, 12, 6, 23, 59)
    assert dt.utcoffset().total_seconds() == 9 * 3600
    assert parse_utc_stamp("TZ") is None and parse_utc_stamp(None) is None


def test_assignments():
    a = parse_assignments(SCHED)
    assert len(a) == 4
    assert a[0].title.startswith("Midterm") and a[0].done
    lab = next(x for x in a if x.course_no == "55403" and not x.done)
    assert lab.due.hour == 23 and lab.due.day == 6
    assert a[-1].due is None  # 날짜 없는 항목은 맨 뒤
    assert parse_assignments(SCHED)[1].key == a[1].key  # 키가 실행마다 같아야 함


def test_academic_dates():
    ev = parse_academic(ACAD, today=date(2026, 12, 3))
    assert ev[0].start == date(2026, 12, 1) and ev[0].end == date(2026, 12, 28)   # 타임스탬프
    assert ev[1].start == date(2026, 12, 1) and ev[1].end == date(2027, 1, 4)     # MM.DD, 해 넘김
    assert ev[2].start == date(2026, 10, 19) and ev[2].end == date(2026, 12, 10)  # year 필드(2027)에 속지 않음


def test_attendance_and_changes():
    att = parse_attendance(ATT_HTML, "컴퓨터그래픽스", "21449")
    assert att.counts == {"전자출결": {"결석": 0, "지각": 1}, "이클래스": {"결석": 2, "지각": 0}}
    prev = {"21449": {"전자출결": {"결석": 0, "지각": 0}, "이클래스": {"결석": 2, "지각": 0}}}
    assert attendance_changes(prev, [att]) == ["컴퓨터그래픽스 — 전자출결 지각 0회 → 1회"]


def test_rainbow_list_and_detail():
    progs = parse_rainbow_list(LIST_HTML)
    assert len(progs) == 1
    p = progs[0]
    assert p.id == "8754" and p.status == "신청가능" and p.mileage == "100점"
    assert p.apply_end == date(2027, 1, 15) and p.course_start == date(2026, 12, 28)
    assert p.competencies == ["도전역량", "문제해결 능력"]
    assert p.url.startswith("https://rainbow.cau.ac.kr/site/reservation/lecture/lectureDetail")
    d = parse_rainbow_detail(DETAIL_HTML)
    assert d.startswith("과정유형") and "회차" not in d and "다빈치캠퍼스" in d


def test_event_ids_valid_for_google():
    eid = events.event_id("assignment", "abc")
    assert 5 <= len(eid) <= 1024 and all(c in "0123456789abcdefghijklmnopqrstuv" for c in eid)


ENOTICE_HTML = """<li class="row"><a class="col" href="https://www.cau.ac.kr/cms/FR_CON/BoardView.do?SITE_NO=2&amp;BBS_SEQ=30391&amp;BOARD_SEQ=4&amp;MENU_ID=100">[모집] 2026년 CAU ICAN-LABs 예비창업탐색팀 모집 안내(~12/9(수))</a><span class="date col">2026.12.03</span></li>
<li class="row"><a class="col" href="javascript:common.doBoardPop('10000460');">2026학년도 생성형 AI X CAU e-Advisor 활용 사례 공모전</a><span class="date col">2026.11.12</span></li>"""

CSE_HTML = """<table><tbody>
<tr><td><span class="tag blue">공지</span></td><td class="pc-only"></td><td class="aleft"><a href="?nmode=view&amp;code=oktomato_bbs05&amp;uid=3505&amp;offset=1"> [산업체 핸즈온 프로젝트 특강 신청] 실리콘밸리 AI 트렌드.. </a></td><td class="pc-only">학부사무실</td><td class="pc-only">2026.11.30</td><td class="pc-only">2,536</td></tr>
<tr><td>3496</td><td class="pc-only"></td><td class="aleft"><a href="?nmode=view&amp;code=oktomato_bbs05&amp;uid=3496&amp;offset=2">[대학혁신지원사업] 2026학년도 \\'디지털 배지 체험 이벤트\\'</a></td><td class="pc-only">학부사무실</td><td class="pc-only">2026.11.20</td><td class="pc-only">300</td></tr>
</tbody></table>"""

CSE_DETAIL = """<div class="board"><style>.PageList A {padding:3px}</style> 공지사항&뉴스 HOME > 열린광장 [산업체 핸즈온] 2026-11-30 | 학부사무실 | 조회수: 2,536 신청 구글폼 응답 : 12월 7일 마감 (선착순 45명)</div>"""

ARTECH_JSON = {"data": {"newsList": [
    {"createdAt": "2026-11-24T00:51:48.516Z", "id": 827, "isNotice": False, "title": "2026년 UP Pre TeX-Corps 예비창업탐색팀 모집 안내(~11/26)", "type": "GUIDE"},
    {"createdAt": "2026-12-02T16:30:00.000Z", "id": 842, "isNotice": True, "title": "2027학년도 1학기 재입학 안내", "type": "GUIDE"}]}}


def test_notice_parsers():
    en = parse_enotice_list(ENOTICE_HTML, "학교 홈페이지")
    assert [n.date for n in en] == [date(2026, 12, 3), date(2026, 11, 12)]
    assert en[0].url.startswith("https://www.cau.ac.kr/") and en[1].url.startswith("https://eadvisor.cau.ac.kr/")
    assert en[0].id == parse_enotice_list(ENOTICE_HTML, "학교 홈페이지")[0].id
    cse = parse_cse_list(CSE_HTML)
    assert [n.id for n in cse] == ["cse-3505", "cse-3496"] and cse[0].pinned and not cse[1].pinned
    assert cse[0].date == date(2026, 11, 30) and cse[0].url.startswith("https://cse.cau.ac.kr/sub05/sub0501.php?nmode=view")
    assert "'디지털 배지 체험 이벤트'" in cse[1].title
    det = parse_cse_detail(CSE_DETAIL)
    assert det.startswith("신청 구글폼") and "PageList" not in det
    art = parse_artech_list(ARTECH_JSON)
    assert art[1].date == date(2026, 12, 3)   # UTC 16:30 → KST 다음날 01:30
    assert art[1].pinned and art[0].url == "https://artech.cau.ac.kr/news/827"


def _cfg(**kw):
    base = dict(profile="임베디드", campus="다빈치", rainbow_threshold=7, notice_threshold=7, due_soon_hours=72,
                digest_hour=8, digest_interval_days=3, instant_attendance_alert=True)
    base.update(kw)
    return SimpleNamespace(**base)


def _empty_state():
    return {"seen_programs": {}, "seen_notices": {}, "known_assignments": [], "attendance": {}, "last_digest_at": ""}


def test_calendar_includes_every_dated_assignment():
    evs = events.build_events(parse_assignments(SCHED), parse_academic(ACAD, date(2026, 12, 3)))
    # 날짜 있는 과제 3건(완료·미완료·두 달 전 것 모두) + 학사일정 3건, 날짜 없는 1건은 제외
    assert sum(e.kind == "assignment" for e in evs) == 3 and sum(e.kind == "academic" for e in evs) == 3
    assert any(e.summary.startswith("✅") for e in evs) and any(e.summary.startswith("📌") for e in evs)


def test_first_run_sends_digest_and_limits_backlog():
    now = datetime(2026, 12, 4, 9, 0, tzinfo=KST)   # 12/6 23:59 마감까지 63시간
    ead = {"assignments": parse_assignments(SCHED), "academic": [], "attendance": [parse_attendance(ATT_HTML, "컴퓨터그래픽스", "21449")]}
    progs = parse_rainbow_list(LIST_HTML)
    progs[0].title = "[SW중심대학] 임베디드 리눅스 시스템 해커톤"
    notices = parse_enotice_list(ENOTICE_HTML, "학교 홈페이지") + parse_cse_list(CSE_HTML)
    state = _empty_state()
    res = pipeline.process(_cfg(), state, ead, progs, notices, None, now)
    d = res.digest
    assert d is not None                                       # 첫 실행은 바로 정리 메일
    assert [p["title"] for p in d.recommended] == ["[SW중심대학] 임베디드 리눅스 시스템 해커톤"]
    # 첫 실행에는 최근 7일(11/27 이후) 공지만: 12/3·11/30 → 2건, 11/20·11/12는 제외
    titles = [n["title"] for n in d.important_notices] + [n["title"] for v in d.other_notices.values() for n in v]
    assert len(titles) + d.skipped_notices == 2
    assert [a.title for a in d.due_soon] == ["Lab Results Submission (Last Week + This Week)"]
    assert [a.title for a in d.no_due] == []                   # 날짜 없는 항목은 완료 상태
    assert res.instant_attendance == [] and d.attendance_changes == []
    html = notify.digest_html(now, d, {"created": 4})
    assert "임베디드 리눅스" in html and "새 일정 4건" in html
    pipeline.mark_digest_sent(state, now)
    assert state["pending"]["notices"] == [] and state["last_digest_at"] == now.isoformat()


def test_digest_every_three_days_and_accumulates():
    t0 = datetime(2026, 12, 3, 17, 0, tzinfo=KST)
    state = _empty_state()
    ead = {"assignments": parse_assignments(SCHED), "academic": [], "attendance": [parse_attendance(ATT_HTML, "컴퓨터그래픽스", "21449")]}
    notices = parse_cse_list(CSE_HTML)
    pipeline.process(_cfg(), state, ead, [], notices, None, t0)
    pipeline.mark_digest_sent(state, t0)

    # 하루 뒤: 새 공지 1건 + 지각 증가 → 메일은 아직, 출결은 즉시 알림, 공지는 대기 목록에 쌓임
    t1 = t0 + timedelta(days=1)
    ead1 = dict(ead, attendance=[parse_attendance(ATT_HTML.replace("<li>지각<strong>1</strong>", "<li>지각<strong>2</strong>"),
                                                  "컴퓨터그래픽스", "21449")])
    new_cse = parse_cse_list(CSE_HTML.replace("uid=3505", "uid=3510").replace("핸즈온", "복수전공 신청"))
    r1 = pipeline.process(_cfg(), state, ead1, [], notices + new_cse[:1], None, t1)
    assert r1.digest is None
    assert r1.instant_attendance == ["컴퓨터그래픽스 — 전자출결 지각 1회 → 2회"]
    assert state["pending"]["notices"] == ["cse-3510"]

    # 3일 뒤 아침 8시 이전: 아직 / 8시 이후: 발송, 대기 목록이 모두 들어감
    assert pipeline.process(_cfg(), state, ead1, [], [], None, t0 + timedelta(days=3, hours=-10)).digest is None
    r3 = pipeline.process(_cfg(), state, ead1, [], [], None, (t0 + timedelta(days=3)).replace(hour=8, minute=30))
    assert r3.digest is not None
    all_titles = [n["title"] for n in r3.digest.important_notices] + [n["title"] for v in r3.digest.other_notices.values() for n in v]
    assert any("복수전공 신청" in t for t in all_titles)
    assert r3.digest.attendance_changes[0].endswith("지각 1회 → 2회")


def test_no_digest_when_nothing_collected():
    # 로그인 실패 등으로 아무것도 못 모았으면 빈 정리 메일을 보내지 않고, 주기도 소모하지 않는다
    state = _empty_state()
    res = pipeline.process(_cfg(), state, None, None, None, None, datetime(2026, 12, 3, 17, 0, tzinfo=KST))
    assert res.digest is None and state["last_digest_at"] == ""


def test_course_buttons():
    html = """<ul class="subject-list"><li><button type="button" onclick="setSubjectInfo(this);" data-year="2026"
    data-shtm="2" data-campcd="2" data-sust="3E720" data-sbjtno="21449" data-clssno="01"><div class="face mix">
    <i class="ico subject">혼합형</i><h6 class="titLevel01">컴퓨터그래픽스</h6></div></button></li></ul>"""
    assert parse_course_buttons(html) == [{"name": "컴퓨터그래픽스", "year": "2026", "shtm": "2", "campcd": "2",
                                           "sust": "3E720", "sbjtno": "21449", "clssno": "01"}]
