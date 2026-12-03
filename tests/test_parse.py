"""실제 e-Advisor·레인보우 응답 구조를 본뜬 샘플(학번 등은 가림)로 파서와 핵심 로직을 검증한다."""
from datetime import date, datetime
from types import SimpleNamespace

from cau_assistant import events, ics, notify, pipeline
from cau_assistant.models import Program
from cau_assistant.parse import (KST, attendance_changes, parse_academic, parse_assignments,
                                 parse_attendance, parse_rainbow_detail, parse_rainbow_list,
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

ACAD = {"memAcademicCalendar": [
    {"menuNm": "2026년 2학기 강의평가 실시", "frDt2": "12.01", "toDt2": "12.28", "year": "2026",
     "frDt": "20261201", "toDt": "20261228"},
    {"menuNm": "2027년 1학기 전공개방모집 희망전공 신청 ...", "frDt2": "12.01", "toDt2": "01.04", "year": "2026",
     "frDt": None, "toDt": None},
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


def test_academic_cross_year():
    ev = parse_academic(ACAD, today=date(2026, 12, 3))
    assert ev[0].start == date(2026, 12, 1) and ev[0].end == date(2026, 12, 28)
    assert ev[1].start == date(2026, 12, 1) and ev[1].end == date(2027, 1, 4)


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


def _cfg(**kw):
    base = dict(profile="임베디드", campus="다빈치", rainbow_threshold=7, due_soon_hours=48, digest_hour=8)
    base.update(kw)
    return SimpleNamespace(**base)


def test_pipeline_first_and_second_run(tmp_path):
    now = datetime(2026, 12, 5, 9, 0, tzinfo=KST)   # 12/6 23:59 마감까지 38시간
    ead = {"assignments": parse_assignments(SCHED), "academic": parse_academic(ACAD, now.date()),
           "attendance": [parse_attendance(ATT_HTML, "컴퓨터그래픽스", "21449")]}
    progs = parse_rainbow_list(LIST_HTML)
    state = {"seen_programs": {}, "known_assignments": [], "attendance": {}, "last_digest_date": ""}

    res = pipeline.process(_cfg(), state, ead, progs, None, now)   # llm=None → 키워드 판단
    assert res.att_changes == [] and res.new_assignments == []       # 첫 실행은 비교 대상 없음
    assert [a.title for a in res.due_soon] == ["Lab Results Submission (Last Week + This Week)"]
    assert res.send_mail and "오늘의 브리핑" in res.mail_reason
    # 키워드 '아카데미'(1)+'직무'(1)+... → 디지털 직무아카데미는 임계 미만이어야 추천 안 됨
    assert all(p.score is not None for p in progs)
    pipeline.mark_mailed(state, res, now)

    # 두 번째 실행: 지각 1회 증가, 새 과제 1건
    ead2 = dict(ead)
    ead2["attendance"] = [parse_attendance(ATT_HTML.replace("<li>지각<strong>1</strong>", "<li>지각<strong>2</strong>"),
                                           "컴퓨터그래픽스", "21449")]
    extra = {"memPreschedList": SCHED["memPreschedList"] + [
        {"schedTodo": "Final Report", "doneYn": "N", "schedDetailTypeNm": "과제",
         "schedFrDate2": "2026-12-03T0000Z", "schedToDate2": "2026-12-10T1459Z",
         "sbjtNoNm": "컴퓨터그래픽스", "sbjtNo": "21449"}]}
    ead2["assignments"] = parse_assignments(extra)
    res2 = pipeline.process(_cfg(), state, ead2, progs, None, now.replace(hour=21))
    assert res2.att_changes == ["컴퓨터그래픽스 — 전자출결 지각 1회 → 2회"]
    assert [a.title for a in res2.new_assignments] == ["Final Report"]
    assert res2.send_mail and "오늘의 브리핑" not in res2.mail_reason


def test_recommendation_and_outputs(tmp_path):
    now = datetime(2026, 12, 3, 9, 0, tzinfo=KST)
    p = parse_rainbow_list(LIST_HTML)[0]
    p.title = "[SW중심대학] 임베디드 리눅스 시스템 해커톤"
    state = {"seen_programs": {}, "known_assignments": [], "attendance": {}, "last_digest_date": ""}
    res = pipeline.process(_cfg(), state, None, [p], None, now)
    assert res.recommended_new and res.recommended_new[0].id == "8754"
    evs = events.build_events(parse_assignments(SCHED), [], res.recommended_all, now.date())
    kinds = {e.kind for e in evs}
    assert kinds == {"assignment", "program"}
    path = ics.write_ics(evs, tmp_path / "t.ics", "테스트")
    txt = path.read_bytes().decode("utf-8")
    assert txt.count("BEGIN:VEVENT") == len(evs) and "DTSTART;VALUE=DATE:20270115" in txt
    assert all(len(l.encode("utf-8")) <= 75 for l in txt.split("\r\n"))
    html = notify.build_html(now, "브리핑", res.due_soon, res.week, [], res.recommended_new, [], {"created": 3})
    assert "임베디드 리눅스" in html and "새 일정 3건" in html
