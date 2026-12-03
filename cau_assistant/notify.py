"""알림 메일 본문(HTML) 만들기."""
from __future__ import annotations

from datetime import datetime, timedelta
from html import escape

from .models import Assignment, Program

WEEKDAY = "월화수목금토일"


def _d(dt) -> str:
    return f"{dt:%m/%d}({WEEKDAY[dt.weekday()]})"


def _dt(dt) -> str:
    return f"{_d(dt)} {dt:%H:%M}"


def due_soon(assignments: list[Assignment], now: datetime, hours: int) -> list[Assignment]:
    limit = now + timedelta(hours=hours)
    return [a for a in assignments if not a.done and a.due and now <= a.due <= limit]


def upcoming(assignments: list[Assignment], now: datetime, days: int = 7) -> list[Assignment]:
    limit = now + timedelta(days=days)
    return [a for a in assignments if not a.done and a.due and now <= a.due <= limit]


def facts_for_briefing(now, soon, week, att_changes, recs) -> str:
    lines = [f"오늘: {now:%Y-%m-%d %H:%M}"]
    if soon:
        lines.append("48시간 안에 마감인 미제출 과제:")
        lines += [f"- {a.course} / {a.title} / 마감 {a.due:%m-%d %H:%M}" for a in soon]
    others = [a for a in week if a not in soon]
    if others:
        lines.append("이번 주 안에 마감인 미제출 과제:")
        lines += [f"- {a.course} / {a.title} / 마감 {a.due:%m-%d %H:%M}" for a in others]
    if att_changes:
        lines.append("출결 변동:")
        lines += [f"- {m}" for m in att_changes]
    if recs:
        lines.append("새로 올라온 추천 비교과:")
        lines += [f"- {p.title} (신청 마감 {p.apply_end})" for p in recs]
    return "\n".join(lines) if len(lines) > 1 else ""


def build_subject(now, soon, recs, att_changes) -> str:
    parts = []
    if att_changes:
        parts.append(f"출결 변동 {len(att_changes)}건")
    if soon:
        parts.append(f"마감 임박 {len(soon)}건")
    if recs:
        parts.append(f"추천 비교과 {len(recs)}건")
    return f"[CAU 학사 비서] {_d(now)} " + (" · ".join(parts) if parts else "오늘의 학사 브리핑")


def build_html(now, briefing, soon, week, att_changes, recs, new_assignments, cal_stats) -> str:
    css = ("font-family:'Malgun Gothic',sans-serif;font-size:14px;color:#222;line-height:1.6")
    h = [f'<div style="{css}">', f"<h2 style='margin:0 0 8px'>CAU 학사 비서 · {_d(now)}</h2>"]
    if briefing:
        h.append("<div style='background:#f3f6fb;padding:10px 12px;border-radius:8px'>"
                 f"<b>AI 브리핑</b> <span style='color:#888'>(로컬 Ollama 생성)</span><br>"
                 f"{escape(briefing).replace(chr(10), '<br>')}</div>")

    def section(title, rows):
        if rows:
            h.append(f"<h3 style='margin:16px 0 4px'>{title}</h3><ul style='margin:0;padding-left:18px'>")
            h.extend(f"<li>{r}</li>" for r in rows)
            h.append("</ul>")

    section("🚨 출결 변동", [escape(m) for m in att_changes])
    section("⏰ 48시간 안 마감 (미제출)",
            [f"<b>{escape(a.course)}</b> — {escape(a.title)} <span style='color:#c00'>{_dt(a.due)}</span>"
             for a in soon])
    section("📅 이번 주 마감 (미제출)",
            [f"{escape(a.course)} — {escape(a.title)} ({_dt(a.due)})" for a in week if a not in soon])
    section("🆕 새로 등록된 과제",
            [f"{escape(a.course)} — {escape(a.title)}" + (f" ({_dt(a.due)})" if a.due else "")
             for a in new_assignments])
    section("🌈 나에게 맞는 새 비교과 (AI 추천)",
            [f"<a href='{escape(p.url)}'>{escape(p.title)}</a><br>"
             f"<span style='color:#555'>관련도 {p.score}/10 · {escape(p.reason)} · 신청 마감 {p.apply_end}"
             f" · 마일리지 {escape(p.mileage)}</span>" for p in recs])
    if cal_stats:
        h.append(f"<p style='color:#888;margin-top:16px'>구글 캘린더 반영: 새 일정 {cal_stats.get('created', 0)}건,"
                 f" 수정 {cal_stats.get('updated', 0)}건</p>")
    h.append("<p style='color:#aaa;font-size:12px'>이 메일은 개인용 자동화 도구(cau-assistant)가 보냈습니다."
             " 학사정보는 PC 안의 로컬 AI로만 처리했습니다.</p></div>")
    return "\n".join(h)


def login_needed_html(what: str) -> str:
    return (f"<div style=\"font-family:'Malgun Gothic',sans-serif\"><h3>로그인이 필요합니다</h3>"
            f"<p>{escape(what)}</p><p>PC에서 <code>python -m cau_assistant login</code>을 실행해 "
            "직접 로그인하면 다음 실행부터 다시 자동으로 동작합니다.</p></div>")
