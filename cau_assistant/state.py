"""실행 사이에 기억할 상태(data/state.json): 이미 본 비교과, 출결 스냅샷, 등록한 일정 지문 등."""
from __future__ import annotations

import json
from pathlib import Path

from .config import DATA

PATH = DATA / "state.json"
DEFAULT = {
    "seen_programs": {},        # lecturegroupid → 제목·점수·이유 등(이미 AI로 판단한 비교과)
    "seen_notices": {},         # 공지 키 → 제목·출처·점수·이유
    "pending": {"programs": [], "notices": [], "assignments": [], "attendance_changes": []},  # 다음 정리 메일 대기
    "known_assignments": [],    # 이미 본 과제 키
    "attendance": {},           # 과목번호 → {"전자출결": {"결석": n, "지각": n}, ...}
    "google": {},               # calendar_id, fingerprints
    "last_digest_at": "",       # 마지막 정리 메일 시각(ISO)
    "last_login_alert": "",
}


def load(path: Path = PATH) -> dict:
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        for k, v in DEFAULT.items():
            data.setdefault(k, v.copy() if isinstance(v, (dict, list)) else v)
        return data
    return json.loads(json.dumps(DEFAULT))


def save(state: dict, path: Path = PATH) -> None:
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
