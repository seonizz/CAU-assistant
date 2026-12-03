"""메일 본문(HTML) 만들기: 3일 정리 메일, 출결 즉시 알림, 로그인 필요 알림."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from html import escape

from .models import Assignment

WEEKDAY = "월화수목금토일"
CSS = "font-family:'Malgun Gothic',sans-serif;font-size:14px;color:#222;line-height:1.6"


def _d(dt) -> str:
    return f"{dt:%m/%d}({WEEKDAY[dt.weekday()]})"


def _dt(dt) -> str:
    return f"{_d(dt)} {dt:%H:%M}"


def _iso_d(s: str | None) -> str:
    if not s:
        return "-"
    try:
        return _d(date.fromisoformat(s))
    except ValueError:
        return s


def due_soon(assignments: list[Assignment], now: datetime, hours: int) -> list[Assignment]:
    limit = now + timedelta(hours=hours)
    return [a for a in assignments if not a.done and a.due and now <= a.due <= limit]


def digest_facts(now, recommended, important, soon, att_changes) -> str:
    lines = [f"오늘: {now:%Y-%m-%d}"]
    if important:
        lines.append("꼭 볼 공지:")
        lines += [f"- [{n['source']}] {n['title']} ({n.get('date') or '-'})" for n in important[:8]]
    if recommended:
        lines.append("추천 비교과:")
        lines += [f"- {p['title']} (신청 마감 {p.get('apply_end') or '-'})" for p in recommended[:6]]
    if soon:
        lines.append("곧 마감인 미제출 과제:")
        lines += [f"- {a.course} / {a.title} / 마감 {a.due:%m-%d %H:%M}" for a in soon]
    if att_changes:
        lines.append("출결 변동:")
        lines += [f"- {m}" for m in att_changes]
    return "\n".join(lines) if len(lines) > 1 else ""


def digest_subject(now, d) -> str:
    parts = []
    if d.important_notices:
        parts.append(f"꼭 볼 공지 {len(d.important_notices)}")
    if d.recommended:
        parts.append(f"추천 비교과 {len(d.recommended)}")
    if d.due_soon:
        parts.append(f"곧 마감 {len(d.due_soon)}")
    if d.attendance_changes:
        parts.append(f"출결 변동 {len(d.attendance_changes)}")
    return f"[CAU 학사 비서] {_d(now)} 정리" + (" · " + " · ".join(parts) if parts else "")


def _a(url: str, text: str) -> str:
    return f"<a href='{escape(url)}' style='color:#1a56db;text-decoration:none'>{escape(text)}</a>"


def digest_html(now, d, cal_stats: dict | None) -> str:
    h = [f'<div style="{CSS}">', f"<h2 style='margin:0 0 4px'>CAU 학사 비서 · {_d(now)} 정리</h2>"]
    if d.since:
        try:
            h.append(f"<p style='color:#888;margin:0 0 10px'>지난 정리({_d(datetime.fromisoformat(d.since))}) 이후 소식</p>")
        except ValueError:
            pass
    if d.briefing:
        h.append("<div style='background:#f3f6fb;padding:10px 12px;border-radius:8px'>"
                 "<b>AI 요약</b> <span style='color:#888'>(PC의 로컬 AI가 작성)</span><br>"
                 f"{escape(d.briefing).replace(chr(10), '<br>')}</div>")

    def section(title, rows, note=""):
        if not rows and not note:
            return
        h.append(f"<h3 style='margin:18px 0 4px'>{title}</h3>")
        if rows:
            h.append("<ul style='margin:0;padding-left:18px'>" + "".join(f"<li>{r}</li>" for r in rows) + "</ul>")
        if note:
            h.append(f"<p style='color:#888;margin:2px 0'>{note}</p>")

    section("🚨 출결 변동", [escape(m) for m in d.attendance_changes])
    section("📢 꼭 볼 공지 (AI 선별)",
            [f"<b>[{escape(n['source'])}]</b> {_a(n['url'], n['title'])} <span style='color:#888'>{_iso_d(n.get('date'))}</span>"
             f"<br><span style='color:#555'>{n.get('score')}/10 · {escape(n.get('reason') or '')}</span>"
             for n in d.important_notices])
    section("🌈 나에게 맞는 비교과 (AI 추천)",
            [f"{_a(p['url'], p['title'])}<br><span style='color:#555'>관련도 {p.get('score')}/10 · "
             f"{escape(p.get('reason') or '')} · 신청 마감 {_iso_d(p.get('apply_end'))} · 마일리지 {escape(p.get('mileage') or '-')}</span>"
             for p in d.recommended])
    section("⏰ 곧 마감인 과제 (미제출)",
            [f"<b>{escape(a.course)}</b> — {escape(a.title)} <span style='color:#c00'>{_dt(a.due)}</span>" for a in d.due_soon])
    section("❔ 마감일 없이 미제출로 남은 항목", [f"{escape(a.course)} — {escape(a.title)}" for a in d.no_due])
    section("🆕 새로 등록된 과제 (캘린더에 추가됨)", [escape(x) for x in d.new_assignments])

    if d.other_notices:
        h.append("<h3 style='margin:18px 0 4px'>🗂 그 밖의 공지</h3>")
        for src, items in d.other_notices.items():
            h.append(f"<p style='margin:6px 0 2px'><b>{escape(src)}</b></p><ul style='margin:0;padding-left:18px'>")
            h += [f"<li>{_a(n['url'], n['title'])} <span style='color:#888'>{_iso_d(n.get('date'))}</span></li>" for n in items]
            h.append("</ul>")
    if d.skipped_notices:
        h.append(f"<p style='color:#888;margin:2px 0'>관련도가 낮은 공지 {d.skipped_notices}건은 생략했습니다.</p>")
    section("🗂 그 밖의 비교과",
            [f"{_a(p['url'], p['title'])} <span style='color:#888'>{p.get('score')}/10 · 마감 {_iso_d(p.get('apply_end'))}</span>"
             for p in d.other_programs],
            note=f"관련도가 낮은 비교과 {d.skipped_programs}건은 생략했습니다." if d.skipped_programs else "")

    if cal_stats:
        h.append(f"<p style='color:#888;margin-top:18px'>구글 캘린더 반영(이번 실행): 새 일정 {cal_stats.get('created', 0)}건,"
                 f" 수정 {cal_stats.get('updated', 0)}건</p>")
    h.append("<p style='color:#aaa;font-size:12px'>개인용 자동화 도구(cau-assistant)가 보낸 메일입니다."
             " 학사정보와 공지 판단은 PC 안의 로컬 AI(Ollama)로만 처리했습니다.</p></div>")
    return "\n".join(h)


def attendance_html(changes: list[str]) -> str:
    rows = "".join(f"<li>{escape(m)}</li>" for m in changes)
    return (f'<div style="{CSS}"><h3>출결 변동이 있습니다</h3><ul>{rows}</ul>'
            "<p>잘못 처리된 출결이라면 정정 신청 기간을 놓치지 않도록 확인하세요.</p></div>")


def login_needed_html(what: str) -> str:
    return (f'<div style="{CSS}"><h3>로그인이 필요합니다</h3>'
            f"<p>{escape(what)}</p><p>PC에서 <code>python -m cau_assistant login</code>을 실행해 "
            "직접 로그인하면 다음 실행부터 다시 자동으로 동작합니다.</p></div>")
