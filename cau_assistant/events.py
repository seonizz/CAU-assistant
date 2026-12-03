"""수집 데이터 → 캘린더 일정(CalEvent) 변환."""
from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta

from .models import AcademicEvent, Assignment, CalEvent, Program

COLOR = {"assignment": "11", "done": "8", "academic": "9", "program": "10"}  # 빨강·회색·파랑·초록


def event_id(kind: str, key: str) -> str:
    """구글 캘린더 이벤트 ID 규칙(소문자 a-v, 숫자 0-9, 5~1024자)에 맞는 고정 ID."""
    return "cau" + hashlib.sha1(f"{kind}:{key}".encode()).hexdigest()[:32]


def from_assignment(a: Assignment) -> CalEvent | None:
    if a.due is None:
        return None
    # 퀴즈처럼 시작~끝이 하루 안에 있으면 그 시간대 그대로, 아니면 마감 1시간 전~마감으로 표시
    if a.start and a.start < a.due and (a.due - a.start) <= timedelta(hours=12):
        start = a.start
    else:
        start = a.due - timedelta(hours=1)
    prefix = "✅ " if a.done else "📌 "
    desc = [f"과목: {a.course}", f"종류: {a.kind}", f"마감: {a.due:%Y-%m-%d %H:%M} (KST)",
            f"상태: {'제출 완료' if a.done else '미제출'}", "", "출처: CAU e-Advisor 학습일정 (자동 등록)"]
    return CalEvent(
        id=event_id("assignment", a.key),
        summary=f"{prefix}[{a.course}] {a.title}",
        description="\n".join(desc),
        all_day=False, start=start, end=a.due,
        reminders_min=[] if a.done else [24 * 60, 3 * 60],
        color_id=COLOR["done" if a.done else "assignment"],
        kind="assignment",
    )


def from_academic(e: AcademicEvent) -> CalEvent:
    return CalEvent(
        id=event_id("academic", e.key),
        summary=f"🎓 {e.title}",
        description="출처: CAU e-Advisor 학사일정 (자동 등록)",
        all_day=True, start=e.start, end=e.end + timedelta(days=1),
        reminders_min=[], color_id=COLOR["academic"], kind="academic",
    )


def from_program(p: Program) -> CalEvent | None:
    if not p.apply_end:
        return None
    desc = [p.title, f"신청기간: {p.apply_start} ~ {p.apply_end}",
            f"운영기간: {p.course_start} ~ {p.course_end}", f"마일리지: {p.mileage}",
            f"AI 관련도: {p.score}/10 — {p.reason}", "", p.url, "", "출처: 레인보우 비교과 (자동 추천)"]
    return CalEvent(
        id=event_id("program", p.id),
        summary=f"🌈 신청마감: {p.title}",
        description="\n".join(desc),
        all_day=True, start=p.apply_end, end=p.apply_end + timedelta(days=1),
        # 종일 일정의 알림은 그날 00:00 기준으로 계산된다: 15시간 전 = 마감 전날 오전 9시
        reminders_min=[15 * 60],
        color_id=COLOR["program"], kind="program",
    )


def build_events(assignments, academic, recommended, today: date | None = None) -> list[CalEvent]:
    today = today or datetime.now().date()
    out: list[CalEvent] = []
    for a in assignments:
        ev = from_assignment(a)
        # 끝난 지 30일 넘은 과제는 다시 올리지 않는다
        if ev and ev.end.date() >= today - timedelta(days=30):
            out.append(ev)
    for e in academic:
        out.append(from_academic(e))
    for p in recommended:
        ev = from_program(p)
        if ev and p.apply_end >= today:
            out.append(ev)
    return out
