"""구글 캘린더 일정 등록과 Gmail 발송.

권한은 두 가지만 요청한다.
- calendar.app.created: 이 프로그램이 만든 캘린더('CAU 학사 (자동)')에만 접근. 기존 개인 일정은 건드리지 않음.
- gmail.send: 메일 보내기만 가능. 받은편지함은 읽을 수 없음.
"""
from __future__ import annotations

import base64
import json
import logging
from email.mime.text import MIMEText
from email.header import Header
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from .config import DATA
from .models import CalEvent

log = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/calendar.app.created",
    "https://www.googleapis.com/auth/gmail.send",
]
TOKEN = DATA / "google_token.json"
TZ = "Asia/Seoul"


def get_credentials(client_file: Path, interactive: bool = True) -> Credentials:
    creds = None
    if TOKEN.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if creds and creds.valid:
        return creds
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            TOKEN.write_text(creds.to_json(), encoding="utf-8")
            return creds
        except Exception as e:  # noqa: BLE001
            log.warning("토큰 갱신 실패, 다시 로그인합니다: %s", e)
    if not interactive:
        raise RuntimeError("구글 인증이 필요합니다. `python -m cau_assistant google-auth`를 실행하세요.")
    if not client_file.exists():
        raise SystemExit(f"{client_file} 파일이 없습니다. docs/setup.md의 'Google Cloud 설정'을 따라 받아 두세요.")
    flow = InstalledAppFlow.from_client_secrets_file(str(client_file), SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent")
    TOKEN.write_text(creds.to_json(), encoding="utf-8")
    return creds


# ------------------------------------------------------------------ 캘린더
class Calendar:
    def __init__(self, creds: Credentials | None, name: str, state: dict, http=None):
        # http는 테스트에서 가짜 응답을 넣을 때만 사용
        self.svc = (build("calendar", "v3", http=http, cache_discovery=False) if http is not None
                    else build("calendar", "v3", credentials=creds, cache_discovery=False))
        self.name = name
        self.state = state  # state["google"] 딕셔너리(캘린더 ID, 일정 지문)

    def ensure_calendar(self) -> str:
        cid = self.state.get("calendar_id")
        if cid:
            try:
                self.svc.calendars().get(calendarId=cid).execute()
                return cid
            except HttpError as e:
                if e.resp.status not in (403, 404):
                    raise
        body = {"summary": self.name, "timeZone": TZ,
                "description": "e-Advisor·레인보우에서 자동으로 가져온 과제·학사일정·추천 비교과"}
        cid = self.svc.calendars().insert(body=body).execute()["id"]
        self.state["calendar_id"] = cid
        self.state["fingerprints"] = {}
        log.info("구글 캘린더 '%s'를 새로 만들었습니다.", self.name)
        return cid

    @staticmethod
    def _body(e: CalEvent) -> dict:
        if e.all_day:
            start, end = {"date": e.start.isoformat()}, {"date": e.end.isoformat()}
        else:
            start = {"dateTime": e.start.isoformat(), "timeZone": TZ}
            end = {"dateTime": e.end.isoformat(), "timeZone": TZ}
        body = {"id": e.id, "summary": e.summary, "description": e.description,
                "start": start, "end": end, "status": "confirmed",
                "reminders": {"useDefault": False,
                              "overrides": [{"method": "popup", "minutes": m} for m in e.reminders_min]}}
        if e.color_id:
            body["colorId"] = e.color_id
        return body

    def sync(self, events: list[CalEvent]) -> dict:
        cid = self.ensure_calendar()
        fps = self.state.setdefault("fingerprints", {})
        stats = {"created": 0, "updated": 0, "unchanged": 0, "failed": 0}
        for e in events:
            body = self._body(e)
            fp = json.dumps(body, ensure_ascii=False, sort_keys=True)
            if fps.get(e.id) == fp:
                stats["unchanged"] += 1
                continue
            try:
                try:
                    self.svc.events().insert(calendarId=cid, body=body).execute()
                    stats["created"] += 1
                except HttpError as err:
                    if err.resp.status != 409:   # 409 = 같은 ID가 이미 있음 → 내용 갱신
                        raise
                    self.svc.events().update(calendarId=cid, eventId=e.id, body=body).execute()
                    stats["updated"] += 1
                fps[e.id] = fp
            except HttpError as err:
                stats["failed"] += 1
                log.warning("일정 등록 실패(%s): %s", e.summary, err)
        return stats


# ------------------------------------------------------------------ Gmail
def send_mail(creds: Credentials | None, to: str, subject: str, html: str, http=None) -> None:
    svc = (build("gmail", "v1", http=http, cache_discovery=False) if http is not None
           else build("gmail", "v1", credentials=creds, cache_discovery=False))
    msg = MIMEText(html, "html", "utf-8")
    msg["To"] = to
    msg["Subject"] = str(Header(subject, "utf-8"))
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    svc.users().messages().send(userId="me", body={"raw": raw}).execute()
