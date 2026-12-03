"""로그인된 세션으로 e-Advisor·레인보우 데이터를 모은다."""
from __future__ import annotations

import logging

from . import parse
from .browser import EADV, RAINBOW_LIST, CauSession
from .models import Program

log = logging.getLogger(__name__)

SCHED_PAGE = f"{EADV}/learningSupport/schedule/totalScheduleInfo.do"
STATE_PAGE = f"{EADV}/learningSupport/currentstate/main.do"


def collect_eadvisor(s: CauSession) -> dict:
    # 1) 학번은 페이지 전역 변수 pStdNo에서 읽는다(설정에 따로 적을 필요 없음)
    s.goto(SCHED_PAGE)
    std_no = s.evaluate("() => window.pStdNo || ''")
    if not std_no:
        raise RuntimeError("학번(pStdNo)을 찾지 못했습니다. e-Advisor 화면 구조가 바뀌었을 수 있습니다.")

    # 2) 학습일정(과제·퀴즈·토론) 전체
    sched = s.post_form(f"{EADV}/learningSupport/schedule/ajax/selectPresSchedList.do",
                        {"stdNo": std_no}, referer=SCHED_PAGE).json()
    assignments = parse.parse_assignments(sched)
    s.polite_pause()

    # 3) 학사일정
    acad = s.post_form(f"{EADV}/learningSupport/schedule/ajax/selectAcademicCalendarList.do",
                       {"stdNo": std_no}, referer=SCHED_PAGE).json()
    academic = parse.parse_academic(acad)
    s.polite_pause()

    # 4) 과목별 출결: 학습진행현황 화면의 과목 버튼에 붙은 data-* 값을 그대로 쓴다
    s.goto(STATE_PAGE)
    courses = s.evaluate("""() => [...document.querySelectorAll('button[onclick^="setSubjectInfo"]')]
        .map(b => ({...b.dataset, name: (b.querySelector('h6')||{}).innerText || ''}))""")
    attendance = []
    for c in courses:
        params = {"year": c.get("year"), "shtm": c.get("shtm"), "campCd": c.get("campcd"),
                  "sust": c.get("sust"), "sbjtNo": c.get("sbjtno"), "clssNo": c.get("clssno")}
        try:
            html = s.post_form(f"{EADV}/learningSupport/currentstate/ajax/getSubjectInfo.do",
                               params, referer=STATE_PAGE).text()
            attendance.append(parse.parse_attendance(html, c.get("name", "").strip(), c.get("sbjtno", "")))
        except Exception as e:  # noqa: BLE001
            log.warning("출결 조회 실패(%s): %s", c.get("name"), e)
        s.polite_pause()

    log.info("e-Advisor: 학습일정 %d건, 학사일정 %d건, 출결 %d과목",
             len(assignments), len(academic), len(attendance))
    return {"std_no": std_no, "assignments": assignments, "academic": academic, "attendance": attendance}


def collect_rainbow(s: CauSession, pages: int, seen_ids: set, max_details: int) -> list[Program]:
    """최신순 목록을 pages쪽까지 읽고, 처음 보는 프로그램만 상세 내용을 가져온다."""
    programs: list[Program] = []
    for p in range(1, pages + 1):
        resp = s.get(f"{RAINBOW_LIST}&currentpage={p}")
        html = resp.text()
        if parse.is_rainbow_auth_error(resp.url, html):
            raise RuntimeError("레인보우 목록을 읽지 못했습니다(로그인 세션 확인 필요).")
        rows = parse.parse_rainbow_list(html)
        programs.extend(rows)
        s.polite_pause()
        if rows and all(r.id in seen_ids for r in rows):
            break  # 이 쪽은 전부 이미 본 것 → 더 뒤는 볼 필요 없음

    new = [pr for pr in programs if pr.id not in seen_ids]
    for pr in new[:max_details]:
        try:
            pr.detail = parse.parse_rainbow_detail(s.get(pr.url).text())
        except Exception as e:  # noqa: BLE001
            log.warning("상세 조회 실패(%s): %s", pr.title, e)
        s.polite_pause()
    log.info("레인보우: 목록 %d건, 새 프로그램 %d건", len(programs), len(new))
    return programs
