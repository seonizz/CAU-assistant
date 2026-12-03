"""CalEvent 목록을 .ics(iCalendar) 파일로 저장한다. 애플 캘린더·아웃룩 등에서 가져오기용."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .models import CalEvent


def _esc(s: str) -> str:
    return (s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    """RFC 5545: 한 줄은 75바이트 이하로 접는다."""
    out, cur = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > 73:
            out.append(cur.decode("utf-8"))
            cur = b" " + b
        else:
            cur += b
    out.append(cur.decode("utf-8"))
    return "\r\n".join(out)


def _dt(v) -> str:
    return v.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def write_ics(events: list[CalEvent], path: Path, name: str) -> Path:
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//cau-assistant//KO", "CALSCALE:GREGORIAN",
             f"X-WR-CALNAME:{_esc(name)}", "X-WR-TIMEZONE:Asia/Seoul"]
    for e in events:
        lines += ["BEGIN:VEVENT", f"UID:{e.id}@cau-assistant", f"DTSTAMP:{now}"]
        if e.all_day:
            lines += [f"DTSTART;VALUE=DATE:{e.start:%Y%m%d}", f"DTEND;VALUE=DATE:{e.end:%Y%m%d}"]
        else:
            lines += [f"DTSTART:{_dt(e.start)}", f"DTEND:{_dt(e.end)}"]
        lines += [f"SUMMARY:{_esc(e.summary)}", f"DESCRIPTION:{_esc(e.description)}"]
        for m in e.reminders_min:
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_esc(e.summary)}",
                      f"TRIGGER:-PT{m}M", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    path.write_text("\r\n".join(_fold(l) for l in lines) + "\r\n", encoding="utf-8", newline="")
    return path
