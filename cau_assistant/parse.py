"""e-Advisor·레인보우 응답(JSON/HTML)을 자료형으로 바꾸는 순수 함수 모음.

네트워크를 쓰지 않으므로 저장해 둔 응답 샘플로 바로 테스트할 수 있다.
"""
from __future__ import annotations

import hashlib
import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from urllib.parse import parse_qs, urljoin, urlparse

from bs4 import BeautifulSoup

from .models import AcademicEvent, Assignment, Attendance, Notice, Program

KST = timezone(timedelta(hours=9))
# 접속 주소. 평소에는 실제 학교 주소, 통합 테스트 때만 환경 변수로 가짜 서버 주소를 넣는다.
EADV_BASE = os.environ.get("CAU_EADV_BASE", "https://eadvisor.cau.ac.kr")
RAINBOW_BASE = os.environ.get("CAU_RAINBOW_BASE", "https://rainbow.cau.ac.kr")


def stable_key(*parts: str) -> str:
    raw = "|".join(p.strip() for p in parts if p is not None)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- e-Advisor 학습일정
_UTC_STAMP = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2})(\d{2})Z$")


def parse_utc_stamp(value: Optional[str]) -> Optional[datetime]:
    """'2026-12-06T1459Z' 형식(UTC)을 KST datetime으로 바꾼다. 값이 없으면('TZ' 등) None."""
    if not value:
        return None
    m = _UTC_STAMP.match(value.strip())
    if not m:
        return None
    y, mo, d, h, mi = map(int, m.groups())
    return datetime(y, mo, d, h, mi, tzinfo=timezone.utc).astimezone(KST)


def parse_assignments(data: dict) -> list[Assignment]:
    """selectPresSchedList.do 응답(memPreschedList)을 Assignment 목록으로."""
    items = data.get("memPreschedList") or data.get("toDoSchedInfo") or []
    out: dict[str, Assignment] = {}
    for it in items:
        title = (it.get("schedTodo") or "").strip()
        if not title:
            continue
        course_no = str(it.get("sbjtNo") or "")
        key = stable_key(course_no, title)
        out[key] = Assignment(
            key=key,
            course=(it.get("sbjtNoNm") or "").strip(),
            course_no=course_no,
            title=title,
            kind=(it.get("schedDetailTypeNm") or "일정").strip(),
            start=parse_utc_stamp(it.get("schedFrDate2")),
            due=parse_utc_stamp(it.get("schedToDate2")),
            done=(it.get("doneYn") == "Y"),
            source=it.get("source") or "",
        )
    return sorted(out.values(), key=lambda a: (a.due is None, a.due or datetime.max.replace(tzinfo=KST)))


# ---------------------------------------------------------------- e-Advisor 학사일정
def _parse_full_date(v) -> Optional[date]:
    """학사일정 날짜. 실제 응답은 밀리초 타임스탬프(예: 1796050800000 = 2026-12-01 00:00 KST)이고,
    혹시 'YYYYMMDD'·'YYYY-MM-DD' 문자열로 와도 읽는다."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)) or (isinstance(v, str) and v.strip().isdigit() and len(v.strip()) >= 11):
        ms = float(v)
        return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).astimezone(KST).date()
    digits = re.sub(r"\D", "", str(v))
    if len(digits) >= 8:
        try:
            return date(int(digits[:4]), int(digits[4:6]), int(digits[6:8]))
        except ValueError:
            return None
    return None


def _parse_md(v: Optional[str], year: int) -> Optional[date]:
    m = re.match(r"^\s*(\d{1,2})\.(\d{1,2})", v or "")
    if not m:
        return None
    try:
        return date(year, int(m.group(1)), int(m.group(2)))
    except ValueError:
        return None


def parse_academic(data: dict, today: Optional[date] = None) -> list[AcademicEvent]:
    """selectAcademicCalendarList.do 응답(memAcademicCalendar)."""
    today = today or datetime.now(KST).date()
    out = []
    for it in data.get("memAcademicCalendar") or []:
        title = (it.get("menuNm") or "").strip()
        start = _parse_full_date(it.get("frDt"))
        end = _parse_full_date(it.get("toDt"))
        if start is None:  # 'MM.DD' 형식만 있을 때: 연도 추정
            year = int(it.get("year") or today.year)
            start = _parse_md(it.get("frDt2"), year)
            end = _parse_md(it.get("toDt2"), year)
            if start and end and end < start:      # 12.01 ~ 01.04 처럼 해를 넘김
                end = end.replace(year=end.year + 1)
        if not title or start is None:
            continue
        end = end or start
        out.append(AcademicEvent(key=stable_key("acad", title, start.isoformat()),
                                 title=title, start=start, end=end))
    return out


# ---------------------------------------------------------------- e-Advisor 출결
def parse_attendance(html: str, course: str, course_no: str) -> Attendance:
    """getSubjectInfo.do 응답 HTML에서 '전자출결'·'이클래스'의 결석·지각 횟수를 읽는다."""
    soup = BeautifulSoup(html, "html.parser")
    counts: dict[str, dict[str, int]] = {}
    box = soup.select_one("div.attitude")
    if box:
        for col in box.select("div.col"):
            label_el = col.find("span")
            label = label_el.get_text(" ", strip=True) if label_el else "출결"
            label = label.replace("바로가기", "").strip() or "출결"
            c = {}
            for li in col.select("li"):
                strong = li.find("strong")
                if not strong:
                    continue
                name = li.get_text(" ", strip=True).replace(strong.get_text(strip=True), "").strip()
                try:
                    c[name] = int(strong.get_text(strip=True))
                except ValueError:
                    continue
            if c:
                counts[label] = c
    return Attendance(course=course, course_no=course_no, counts=counts)


def attendance_changes(prev: dict, cur: list[Attendance]) -> list[str]:
    """이전 스냅샷({과목번호: counts})과 비교해 늘어난 결석·지각을 사람이 읽을 문장으로."""
    msgs = []
    for a in cur:
        before = prev.get(a.course_no) or {}
        for src, c in a.counts.items():
            for kind, n in c.items():
                old = (before.get(src) or {}).get(kind, 0)
                if n > old:
                    msgs.append(f"{a.course} — {src} {kind} {old}회 → {n}회")
    return msgs


# ---------------------------------------------------------------- 레인보우 비교과
_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def _period(text: str) -> tuple[Optional[date], Optional[date]]:
    ds = [date(int(y), int(m), int(d)) for y, m, d in _DATE.findall(text or "")]
    if not ds:
        return None, None
    return ds[0], ds[-1]


def is_rainbow_auth_error(url: str, html: str) -> bool:
    return ("autherror" in url) or ("loginnew" in url) or ("lecturegroupid=" not in html)


def parse_rainbow_list(html: str) -> list[Program]:
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for tr in soup.select("table tbody tr"):
        a = tr.select_one('a[href*="lecturegroupid="]')
        tds = tr.find_all("td", recursive=False)
        if not a or len(tds) < 7:
            continue
        href = a.get("href", "")
        gid = (parse_qs(urlparse(href).query).get("lecturegroupid") or [""])[0]
        if not gid:
            continue
        a_start, a_end = _period(tds[2].get_text(" ", strip=True))
        c_start, c_end = _period(tds[3].get_text(" ", strip=True))
        comps = [img.get("alt", "").strip() for img in tds[4].find_all("img") if img.get("alt")]
        out.append(Program(
            id=gid,
            no=tds[0].get_text(strip=True),
            title=a.get_text(" ", strip=True),
            url=urljoin(RAINBOW_BASE, href),
            apply_start=a_start, apply_end=a_end,
            course_start=c_start, course_end=c_end,
            competencies=comps,
            mileage=tds[5].get_text(" ", strip=True),
            status=tds[6].get_text(" ", strip=True),
        ))
    return out


def parse_rainbow_detail(html: str, limit: int = 1500) -> str:
    """상세 페이지에서 과정유형~강좌내용 부분만 잘라 낸다(메뉴 텍스트 제외)."""
    soup = BeautifulSoup(html, "html.parser")
    root = soup.select_one("#container") or soup.body or soup
    text = re.sub(r"\s+", " ", root.get_text(" ", strip=True))
    start = text.find("과정유형")
    if start < 0:
        start = 0
    end = len(text)
    for marker in ("회차 보기", "신청 목록", "목록 검색"):
        i = text.find(marker, start)
        if i > 0:
            end = min(end, i)
    return text[start:end][:limit].strip()


# ---------------------------------------------------------------- 공지사항
CSE_BASE = os.environ.get("CAU_CSE_BASE", "https://cse.cau.ac.kr") + "/sub05/sub0501.php"
ARTECH_BASE = os.environ.get("CAU_ARTECH_BASE", "https://artech.cau.ac.kr")
_DOT_DATE = re.compile(r"(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})")


def _dot_date(text: str) -> Optional[date]:
    m = _DOT_DATE.search(text or "")
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _clean_title(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "").replace("\\'", "'").replace('\\"', '"')).strip()


def parse_enotice_list(html: str, source: str) -> list[Notice]:
    """e-Advisor eNotice getNoticePageList.do 응답(HTML <li>)."""
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for li in soup.select("li"):
        a = li.find("a")
        if not a:
            continue
        title = _clean_title(a.get_text(" ", strip=True))
        href = a.get("href", "")
        if not title:
            continue
        dt_el = li.select_one(".date")
        d = _dot_date(dt_el.get_text(strip=True) if dt_el else "")
        url = href if href.startswith("http") else f"{EADV_BASE}/enotice/notice/noticeMain.do"
        key = href if href.startswith("http") else f"{title}|{d}"
        out.append(Notice(id=stable_key("enotice", source, key), source=source, title=title, url=url, date=d))
    return out


def parse_cse_list(html: str) -> list[Notice]:
    """소프트웨어학부 공지사항&뉴스 목록."""
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for tr in soup.select("table tbody tr"):
        a = tr.select_one("td.aleft a") or tr.select_one('a[href*="uid="]')
        if not a:
            continue
        href = a.get("href", "")
        m = re.search(r"uid=(\d+)", href)
        if not m:
            continue
        tds = tr.find_all("td")
        d = None
        for td in tds:
            d = d or _dot_date(td.get_text(strip=True))
        pinned = bool(tr.select_one(".tag")) and "공지" in tr.select_one(".tag").get_text()
        out.append(Notice(id=f"cse-{m.group(1)}", source="소프트웨어학부",
                          title=_clean_title(a.get_text(" ", strip=True)),
                          url=urljoin(CSE_BASE, href), date=d, pinned=pinned))
    return out


def parse_cse_detail(html: str, limit: int = 1200) -> str:
    """소프트웨어학부 글 본문. 실제 구조: .board > .header(제목·조회수), .detail(첨부 + 본문),
    table.prev-next-article(이전글·다음글), form#listpage_form(아래 목록). 본문은 .detail만 읽는다."""
    soup = BeautifulSoup(html, "html.parser")
    for s in soup(["script", "style"]):
        s.decompose()
    body = soup.select_one(".board .detail")
    if body is not None:
        return re.sub(r"\s+", " ", body.get_text(" ", strip=True))[:limit].strip()
    # 구조가 바뀐 경우: 조회수 뒤부터 이전글·목록 앞까지
    root = soup.select_one(".board") or soup.body or soup
    for extra in root.select(".prev-next-article, #listpage_form, .buttons"):
        extra.decompose()
    text = re.sub(r"\s+", " ", root.get_text(" ", strip=True))
    i = text.find("조회수")
    if i >= 0:
        text = re.sub(r"^조회수:\s*[\d,]+\s*", "", text[i:])
    return text.split(" 이전글 ")[0][:limit].strip()


def parse_artech_list(data: dict) -> list[Notice]:
    """예술공학부(artech.cau.ac.kr) GraphQL newsList 응답."""
    out = []
    for it in (data.get("data") or {}).get("newsList") or []:
        nid = it.get("id")
        if nid is None:
            continue
        created = it.get("createdAt") or ""
        d = None
        if created:
            try:
                d = datetime.fromisoformat(created.replace("Z", "+00:00")).astimezone(KST).date()
            except ValueError:
                d = None
        out.append(Notice(id=f"artech-{nid}", source="예술공학부", title=_clean_title(it.get("title", "")),
                          url=f"{ARTECH_BASE}/news/{nid}", date=d, pinned=bool(it.get("isNotice"))))
    return out


def html_to_text(html: str, limit: int = 1200) -> str:
    text = BeautifulSoup(html or "", "html.parser").get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text)[:limit]


def parse_course_buttons(html: str) -> list[dict]:
    """학습진행현황(currentstate/main.do) HTML의 과목 버튼(data-*)에서 출결 조회에 필요한 값을 읽는다."""
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for b in soup.select('button[onclick^="setSubjectInfo"]'):
        h6 = b.find("h6")
        out.append({
            "name": h6.get_text(" ", strip=True) if h6 else "",
            "year": b.get("data-year", ""), "shtm": b.get("data-shtm", ""), "campcd": b.get("data-campcd", ""),
            "sust": b.get("data-sust", ""), "sbjtno": b.get("data-sbjtno", ""), "clssno": b.get("data-clssno", ""),
        })
    return [c for c in out if c["sbjtno"]]
