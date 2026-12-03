"""수집 결과 + 이전 상태 → AI 판단 → 캘린더 일정과 정리 메일 내용 결정 (네트워크 없는 핵심 로직).

동작 방식
- e-Advisor 학습일정(과제·퀴즈)과 학사일정: 실행할 때마다 전부 구글 캘린더에 반영
- 레인보우 비교과·학교/학과 공지: 새 글을 실행할 때마다 AI로 판단해 '대기 목록'에 쌓아 두고,
  digest_interval_days(기본 3일)마다 한 통의 정리 메일로 보냄
- 출결(결석·지각) 증가: 정리 메일에 넣고, instant_attendance_alert가 켜져 있으면 바로 알림
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from . import ai, events, notify
from .models import Assignment, CalEvent, Notice, Program
from .parse import attendance_changes


@dataclass
class Digest:
    briefing: str
    recommended: list           # 추천 비교과(dict)
    other_programs: list        # 참고용 비교과(dict)
    skipped_programs: int
    important_notices: list     # 꼭 볼 공지(dict)
    other_notices: dict         # 출처 → 공지 목록(dict)
    skipped_notices: int
    due_soon: list[Assignment]
    no_due: list[Assignment]
    new_assignments: list[str]
    attendance_changes: list[str]
    since: str                  # 지난 정리 메일 시각(없으면 "")


@dataclass
class Result:
    events: list[CalEvent]
    digest: Digest | None
    instant_attendance: list[str]
    judged_programs: list[Program] = field(default_factory=list)
    judged_notices: list[Notice] = field(default_factory=list)


def _pending(state: dict) -> dict:
    p = state.setdefault("pending", {})
    for k in ("programs", "notices", "assignments", "attendance_changes"):
        p.setdefault(k, [])
    return p


def _program_record(p: Program) -> dict:
    return {"title": p.title, "url": p.url, "score": p.score, "eligible": p.eligible, "reason": p.reason,
            "judged_by": p.judged_by, "status": p.status, "mileage": p.mileage,
            "apply_start": p.apply_start.isoformat() if p.apply_start else None,
            "apply_end": p.apply_end.isoformat() if p.apply_end else None}


def _notice_record(n: Notice) -> dict:
    return {"title": n.title, "url": n.url, "source": n.source, "date": n.date.isoformat() if n.date else None,
            "score": n.score, "reason": n.reason, "judged_by": n.judged_by, "pinned": n.pinned}


def digest_due(cfg, state: dict, now: datetime, force: bool = False) -> bool:
    if force:
        return True
    last = state.get("last_digest_at") or ""
    if not last:
        return True                                   # 첫 실행: 바로 한 통 보내서 동작 확인
    # 날짜 기준: 12/3 저녁에 보냈으면 12/6 아침(digest_hour 이후) 첫 실행에 보냄
    days = (now.date() - datetime.fromisoformat(last).date()).days
    return days >= cfg.digest_interval_days and now.hour >= cfg.digest_hour


def process(cfg, state: dict, ead: dict | None, programs: list[Program] | None, notices: list[Notice] | None,
            llm: "ai.Ollama | None", now: datetime, force_digest: bool = False) -> Result:
    today = now.date()
    pend = _pending(state)
    assignments = ead["assignments"] if ead else []
    academic = ead["academic"] if ead else []
    attendance = ead["attendance"] if ead else []

    # ---- 출결 변동 (첫 실행에는 기준만 저장)
    prev_att = state.get("attendance") or {}
    att_changes = attendance_changes(prev_att, attendance) if (prev_att and ead) else []
    if ead:
        state["attendance"] = {a.course_no: a.counts for a in attendance}
    pend["attendance_changes"] += [f"{now:%m/%d} {m}" for m in att_changes]

    # ---- 새 과제 (첫 실행에는 기준만 저장)
    known = set(state.get("known_assignments") or [])
    if ead:
        if known:
            pend["assignments"] += [f"{a.course} — {a.title}" for a in assignments if a.key not in known]
        state["known_assignments"] = sorted(known | {a.key for a in assignments})

    # ---- 레인보우: 처음 보는 프로그램 중 '지금 신청할 수 있는 것'만 AI 판단(마감된 것은 기록만)
    seen_p = state.setdefault("seen_programs", {})
    first_p = not seen_p
    new_p = [p for p in (programs or []) if p.id not in seen_p]
    open_p = [p for p in new_p if "신청가능" in p.status.replace(" ", "") and (p.apply_end is None or p.apply_end >= today)]
    ai.judge_programs(llm, cfg.profile, cfg.campus, open_p)
    open_ids = {p.id for p in open_p}
    for p in new_p:
        if p.id not in open_ids:
            p.judged_by, p.reason = "skipped", "신청 기간이 아니라 판단 생략"
        seen_p[p.id] = _program_record(p)
        if p.id not in open_ids:
            continue
        # 첫 실행에는 추천작만 대기 목록에 (최근 30건 전부를 메일에 넣지 않도록)
        if not first_p or ((p.score or 0) >= cfg.rainbow_threshold and p.eligible is not False):
            pend["programs"].append(p.id)

    # ---- 공지: 처음 보는 공지 중 최근 것(기본 7일)만 AI 판단, 오래된 글은 기록만
    seen_n = state.setdefault("seen_notices", {})
    new_n = [n for n in (notices or []) if n.id not in seen_n]
    recent_limit = today - timedelta(days=max(7, cfg.digest_interval_days))
    recent_n = [n for n in new_n if n.date is None or n.date >= recent_limit]
    ai.judge_notices(llm, cfg.profile, cfg.campus, recent_n)
    recent_ids = {n.id for n in recent_n}
    for n in new_n:
        if n.id not in recent_ids:
            n.judged_by, n.reason = "skipped", "오래된 글이라 판단 생략"
        seen_n[n.id] = _notice_record(n)
        if n.id in recent_ids:
            pend["notices"].append(n.id)

    # ---- 캘린더: 과제·학사일정 전부
    cal_events = events.build_events(assignments, academic)

    instant = att_changes if cfg.instant_attendance_alert else []

    digest = None
    collected_any = ead is not None or programs is not None or notices is not None
    if collected_any and digest_due(cfg, state, now, force_digest):
        digest = build_digest(cfg, state, assignments, now, llm)

    return Result(events=cal_events, digest=digest, instant_attendance=instant,
                  judged_programs=open_p, judged_notices=recent_n)


def build_digest(cfg, state: dict, assignments: list[Assignment], now: datetime, llm) -> Digest:
    today = now.date()
    pend = _pending(state)
    seen_p, seen_n = state["seen_programs"], state["seen_notices"]

    progs = [dict(seen_p[i], id=i) for i in dict.fromkeys(pend["programs"]) if i in seen_p]
    still_open = [p for p in progs if not p.get("apply_end") or p["apply_end"] >= today.isoformat()]
    rec = sorted([p for p in still_open if (p.get("score") or 0) >= cfg.rainbow_threshold
                  and p.get("eligible") is not False], key=lambda p: (-(p["score"] or 0), p.get("apply_end") or ""))
    others = sorted([p for p in still_open if p not in rec and (p.get("score") or 0) >= cfg.rainbow_threshold - 3
                     and p.get("eligible") is not False], key=lambda p: -(p["score"] or 0))
    skipped_p = len(progs) - len(rec) - len(others)

    nots = [dict(seen_n[i], id=i) for i in dict.fromkeys(pend["notices"]) if i in seen_n]
    imp = sorted([n for n in nots if (n.get("score") or 0) >= cfg.notice_threshold],
                 key=lambda n: (-(n["score"] or 0), n.get("date") or ""))
    grouped: dict[str, list] = {}
    skipped_n = 0
    for n in nots:
        if n in imp:
            continue
        if (n.get("score") or 0) >= 3:
            grouped.setdefault(n["source"], []).append(n)
        else:
            skipped_n += 1

    soon = notify.due_soon(assignments, now, cfg.due_soon_hours)
    no_due = [a for a in assignments if not a.done and a.due is None]

    facts = notify.digest_facts(now, rec, imp, soon, pend["attendance_changes"])
    briefing = ai.write_briefing(llm, facts)
    return Digest(briefing=briefing, recommended=rec[:10], other_programs=others[:10], skipped_programs=skipped_p,
                  important_notices=imp[:15], other_notices=grouped, skipped_notices=skipped_n,
                  due_soon=soon, no_due=no_due, new_assignments=list(dict.fromkeys(pend["assignments"])),
                  attendance_changes=list(pend["attendance_changes"]), since=state.get("last_digest_at") or "")


def mark_digest_sent(state: dict, now: datetime) -> None:
    state["pending"] = {"programs": [], "notices": [], "assignments": [], "attendance_changes": []}
    state["last_digest_at"] = now.isoformat()
