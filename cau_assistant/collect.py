"""로그인된 세션으로 e-Advisor·레인보우 데이터를 모은다."""
from __future__ import annotations

import logging

from . import parse
from .browser import EADV, RAINBOW_LIST, CauSession
from .models import Notice, Program

log = logging.getLogger(__name__)

SCHED_PAGE = f"{EADV}/learningSupport/schedule/totalScheduleInfo.do"
STATE_PAGE = f"{EADV}/learningSupport/currentstate/main.do"


def collect_eadvisor(s: CauSession) -> dict:
    # 1) 화면이 쓰는 stdNo 값을 그대로 넘긴다. 이 값은 보통 빈 문자열이고,
    #    서버는 학번 파라미터가 아니라 로그인 세션으로 학생을 구분한다.
    s.goto(SCHED_PAGE)
    std_no = s.evaluate("() => (typeof pStdNo !== 'undefined' && pStdNo) ? String(pStdNo) : ''")

    # 2) 학습일정(과제·퀴즈·토론) 전체
    resp = s.post_form(f"{EADV}/learningSupport/schedule/ajax/selectPresSchedList.do",
                       {"stdNo": std_no}, referer=SCHED_PAGE)
    try:
        sched = resp.json()
    except Exception as e:  # noqa: BLE001  JSON이 아니면 로그인 화면(HTML)으로 튕긴 것
        raise RuntimeError("e-Advisor 학습일정 응답이 JSON이 아닙니다(로그인 세션 만료 가능).") from e
    if "memPreschedList" not in sched:
        raise RuntimeError(f"e-Advisor 학습일정 응답 형식이 예상과 다릅니다: {list(sched)[:5]}")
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


# ---------------------------------------------------------------- 공지사항
ENOTICE_TYPES = {"01": "e-Advisor", "02": "학교 홈페이지", "03": "포탈", "04": "학술정보원(안성)",
                 "05": "학술정보원(서울)", "07": "e-Class 과목공지", "10": "레인보우 공지", "11": "중앙인"}
ENOTICE_PAGE = f"{EADV}/enotice/notice/noticeMain.do"
ARTECH_QUERY = ("query newsListQuery($skip: Int, $take: Int, $queryNotice: Boolean) "
                "{ newsList(skip: $skip, take: $take, queryNotice: $queryNotice) { id createdAt isNotice type title } }")
ARTECH_DETAIL = "query news($id: Int) { news(id: $id) { id content } }"


def collect_notices(s: CauSession, enotice_types: list[str], departments: list[str],
                    seen_ids: set, max_details: int) -> list[Notice]:
    """e-Advisor eNotice(로그인 세션 필요) + 학과 공지(공개). 처음 보는 학과 공지만 본문을 읽는다."""
    notices: list[Notice] = []
    for code in enotice_types:
        name = ENOTICE_TYPES.get(code, f"eNotice {code}")
        try:
            html = s.post_form(f"{EADV}/enotice/notice/ajax/getNoticePageList.do",
                               {"alarmSubType": code, "displayRow": 20, "displayMain": "N"},
                               referer=ENOTICE_PAGE).text()
            notices += parse.parse_enotice_list(html, name)
        except Exception as e:  # noqa: BLE001
            log.warning("eNotice(%s) 조회 실패: %s", name, e)
        s.polite_pause(0.3)

    detail_budget = max_details
    if "소프트웨어학부" in departments:
        try:
            # 첫 쪽은 대부분 '공지' 고정글이라 일반 글을 놓치지 않도록 2쪽까지 읽는다
            rows = parse.parse_cse_list(s.get(parse.CSE_BASE).text())
            rows += parse.parse_cse_list(s.get(f"{parse.CSE_BASE}?offset=2").text())
            rows = list({n.id: n for n in rows}.values())
            for n in rows:
                if n.id not in seen_ids and detail_budget > 0:
                    n.detail = parse.parse_cse_detail(s.get(n.url).text())
                    detail_budget -= 1
                    s.polite_pause(0.3)
            notices += rows
        except Exception as e:  # noqa: BLE001
            log.warning("소프트웨어학부 공지 조회 실패: %s", e)

    if "예술공학부" in departments:
        try:
            rows = []
            for pinned in (True, False):
                data = s.post_json(f"{parse.ARTECH_BASE}/api/graphql",
                                   {"query": ARTECH_QUERY, "variables": {"skip": 0, "take": 10, "queryNotice": pinned}})
                rows += parse.parse_artech_list(data)
            uniq = {n.id: n for n in rows}
            for n in uniq.values():
                if n.id not in seen_ids and detail_budget > 0:
                    nid = int(n.id.split("-")[1])
                    d = s.post_json(f"{parse.ARTECH_BASE}/api/graphql",
                                    {"query": ARTECH_DETAIL, "variables": {"id": nid}})
                    n.detail = parse.html_to_text(((d.get("data") or {}).get("news") or {}).get("content", ""))
                    detail_budget -= 1
                    s.polite_pause(0.3)
            notices += list(uniq.values())
        except Exception as e:  # noqa: BLE001
            log.warning("예술공학부 공지 조회 실패: %s", e)

    # 같은 글이 여러 출처에 걸려 있으면 하나만
    out = {n.id: n for n in notices}
    log.info("공지: %d건 (새 글 %d건)", len(out), sum(1 for i in out if i not in seen_ids))
    return list(out.values())
