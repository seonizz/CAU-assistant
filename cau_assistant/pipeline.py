"""수집 결과 + 이전 상태 → AI 판단 → 캘린더 일정·알림 메일 내용 결정 (네트워크 없는 핵심 로직)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from . import ai, events, notify
from .models import Assignment, CalEvent, Program
from .parse import attendance_changes


@dataclass
class Result:
    events: list[CalEvent]
    recommended_new: list[Program]
    recommended_all: list[Program]
    att_changes: list[str]
    new_assignments: list[Assignment]
    due_soon: list[Assignment]
    week: list[Assignment]
    briefing: str = ""
    send_mail: bool = False
    mail_reason: str = ""
    judged: list[Program] = field(default_factory=list)


def _apply_saved_judgement(p: Program, saved: dict) -> None:
    p.score = saved.get("score")
    p.eligible = saved.get("eligible", True)
    p.reason = saved.get("reason", "")
    p.judged_by = saved.get("judged_by", "")


def is_recommendable(p: Program, threshold: int, today) -> bool:
    return (p.score is not None and p.score >= threshold and p.eligible is not False
            and "신청가능" in p.status.replace(" ", "")
            and (p.apply_end is None or p.apply_end >= today))


def process(cfg, state: dict, ead: dict | None, programs: list[Program] | None,
            llm: "ai.Ollama | None", now: datetime) -> Result:
    today = now.date()
    assignments = ead["assignments"] if ead else []
    academic = ead["academic"] if ead else []
    attendance = ead["attendance"] if ead else []

    # ---- 출결 변동 (첫 실행에는 비교 대상이 없으므로 알리지 않음)
    prev_att = state.get("attendance") or {}
    att_changes = attendance_changes(prev_att, attendance) if (prev_att and ead) else []
    if ead:
        state["attendance"] = {a.course_no: a.counts for a in attendance}

    # ---- 새 과제 (첫 실행에는 전부 '새것'이므로 알리지 않음)
    known = set(state.get("known_assignments") or [])
    new_assignments = [a for a in assignments if a.key not in known] if known else []
    if ead:
        state["known_assignments"] = sorted(known | {a.key for a in assignments})

    # ---- 비교과: 처음 보는 것만 AI로 판단, 본 것은 저장된 판단 재사용
    seen = state.setdefault("seen_programs", {})
    programs = programs or []
    to_judge = [p for p in programs if p.id not in seen]
    for p in programs:
        if p.id in seen:
            _apply_saved_judgement(p, seen[p.id])
    ai.judge_programs(llm, cfg.profile, cfg.campus, to_judge)
    for p in to_judge:
        seen[p.id] = {"title": p.title, "score": p.score, "eligible": p.eligible, "reason": p.reason,
                      "judged_by": p.judged_by, "apply_end": p.apply_end.isoformat() if p.apply_end else None,
                      "notified": False}

    rec_all = sorted([p for p in programs if is_recommendable(p, cfg.rainbow_threshold, today)],
                     key=lambda p: (-(p.score or 0), p.apply_end or today))
    rec_new = [p for p in rec_all if not seen[p.id].get("notified")][:10]

    # ---- 캘린더 일정
    cal_events = events.build_events(assignments, academic, rec_all, today)

    # ---- 메일 여부: 새 소식이 있거나, 오늘 첫 브리핑 시간이 지났을 때
    soon = notify.due_soon(assignments, now, cfg.due_soon_hours)
    week = notify.upcoming(assignments, now, 7)
    reasons = []
    if att_changes:
        reasons.append("출결 변동")
    if rec_new:
        reasons.append("새 추천 비교과")
    if new_assignments:
        reasons.append("새 과제")
    if state.get("last_digest_date") != today.isoformat() and now.hour >= cfg.digest_hour:
        reasons.append("오늘의 브리핑")
    send = bool(reasons)
    briefing = ""
    if send:
        briefing = ai.write_briefing(llm, notify.facts_for_briefing(now, soon, week, att_changes, rec_new))

    return Result(events=cal_events, recommended_new=rec_new, recommended_all=rec_all,
                  att_changes=att_changes, new_assignments=new_assignments, due_soon=soon, week=week,
                  briefing=briefing, send_mail=send, mail_reason=", ".join(reasons), judged=to_judge)


def mark_mailed(state: dict, res: Result, now: datetime) -> None:
    for p in res.recommended_new:
        state["seen_programs"][p.id]["notified"] = True
    state["last_digest_date"] = now.date().isoformat()
