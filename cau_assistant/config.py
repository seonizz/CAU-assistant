"""config.toml 읽기."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("CAU_DATA_DIR", ROOT / "data"))


@dataclass
class Config:
    email: str
    profile: str
    campus: str
    google_credentials: Path
    calendar_name: str
    ollama_host: str
    ollama_model: str
    rainbow_pages: int
    rainbow_threshold: int
    rainbow_max_details: int
    due_soon_hours: int
    digest_hour: int
    digest_interval_days: int
    instant_attendance_alert: bool
    enotice_types: list
    departments: list
    notice_threshold: int
    notice_max_details: int
    browser_channel: str
    login_timeout_sec: int
    write_ics: bool


def load(path: Path | None = None) -> Config:
    path = path or Path(os.environ.get("CAU_CONFIG", ROOT / "config.toml"))
    if not path.exists():
        raise SystemExit(f"설정 파일이 없습니다: {path}\n config.example.toml을 config.toml로 복사한 뒤 수정하세요.")
    with open(path, "rb") as f:
        c = tomllib.load(f)
    u, g, o, r, n, b, nt = (c.get(k, {}) for k in
                            ("user", "google", "ollama", "rainbow", "notify", "browser", "notices"))
    DATA.mkdir(exist_ok=True)
    return Config(
        email=u.get("email", ""),
        profile=u.get("profile", ""),
        campus=u.get("campus", ""),
        google_credentials=ROOT / g.get("credentials_file", "credentials.json"),
        calendar_name=g.get("calendar_name", "CAU 학사 (자동)"),
        ollama_host=o.get("host", "http://localhost:11434").rstrip("/"),
        ollama_model=o.get("model", "qwen3.5:4b"),
        rainbow_pages=int(r.get("pages", 3)),
        rainbow_threshold=int(r.get("threshold", 7)),
        rainbow_max_details=int(r.get("max_details_per_run", 15)),
        due_soon_hours=int(n.get("due_soon_hours", 48)),
        digest_hour=int(n.get("digest_hour", 8)),
        digest_interval_days=int(n.get("digest_interval_days", 3)),
        instant_attendance_alert=bool(n.get("instant_attendance_alert", True)),
        enotice_types=[str(x) for x in nt.get("enotice_types", ["02", "07", "03", "11", "04"])],
        departments=list(nt.get("departments", ["소프트웨어학부", "예술공학부"])),
        notice_threshold=int(nt.get("threshold", 7)),
        notice_max_details=int(nt.get("max_details_per_run", 15)),
        browser_channel=b.get("channel", "msedge"),
        login_timeout_sec=int(b.get("login_timeout_sec", 300)),
        write_ics=bool(g.get("write_ics", True)),
    )
