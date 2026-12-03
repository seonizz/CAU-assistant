"""수집한 데이터를 담는 자료형."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import date, datetime
from typing import Optional


@dataclass
class Assignment:
    """e-Advisor 학습일정(이클래스 과제·퀴즈·토론 등) 한 건."""
    key: str                    # 과목번호 + 제목으로 만든 고정 키
    course: str                 # 과목명
    course_no: str              # 과목번호(sbjtNo)
    title: str                  # 과제명
    kind: str                   # 과제 / 퀴즈 및 설문 / 토론 ...
    start: Optional[datetime]   # 시작 시각(KST, tz-aware)
    due: Optional[datetime]     # 마감 시각(KST, tz-aware)
    done: bool                  # 제출(완료) 여부
    source: str = "ECLASS"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["start"] = self.start.isoformat() if self.start else None
        d["due"] = self.due.isoformat() if self.due else None
        return d


@dataclass
class AcademicEvent:
    """e-Advisor 학사일정 한 건."""
    key: str
    title: str
    start: date
    end: date   # 마지막 날(포함)

    def to_dict(self) -> dict:
        return {"key": self.key, "title": self.title,
                "start": self.start.isoformat(), "end": self.end.isoformat()}


@dataclass
class Attendance:
    """과목별 결석·지각 횟수 (전자출결 / 이클래스)."""
    course: str
    course_no: str
    counts: dict = field(default_factory=dict)  # {"전자출결": {"결석": 0, "지각": 0}, "이클래스": {...}}

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Program:
    """레인보우 비교과프로그램 한 건."""
    id: str                     # lecturegroupid
    no: str                     # 게시 번호
    title: str
    url: str
    apply_start: Optional[date]
    apply_end: Optional[date]
    course_start: Optional[date]
    course_end: Optional[date]
    competencies: list = field(default_factory=list)
    mileage: str = ""
    status: str = ""
    detail: str = ""            # 상세 페이지 본문(요약용)
    # AI 판단 결과
    score: Optional[int] = None
    eligible: Optional[bool] = None
    reason: str = ""
    judged_by: str = ""         # "ollama:<model>" 또는 "keyword"

    def to_dict(self) -> dict:
        d = asdict(self)
        for k in ("apply_start", "apply_end", "course_start", "course_end"):
            v = getattr(self, k)
            d[k] = v.isoformat() if v else None
        return d


@dataclass
class Notice:
    """공지사항 한 건 (e-Advisor eNotice 분류별 공지, 학과 홈페이지 공지)."""
    id: str                     # 출처 + 글 번호(또는 링크)로 만든 고정 키
    source: str                 # 예: "학교 홈페이지", "e-Class", "소프트웨어학부", "예술공학부"
    title: str
    url: str
    date: Optional[date]
    pinned: bool = False
    detail: str = ""
    score: Optional[int] = None
    reason: str = ""
    judged_by: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d["date"] = self.date.isoformat() if self.date else None
        return d


@dataclass
class CalEvent:
    """캘린더에 넣을 일정(구글 캘린더와 ics 공용)."""
    id: str                     # 구글 이벤트 ID 규칙(0-9a-v)에 맞춘 고정 ID
    summary: str
    description: str
    all_day: bool
    start: object               # datetime(KST) 또는 date
    end: object                 # datetime(KST) 또는 date(구글 규칙: 종료일 다음 날)
    reminders_min: list = field(default_factory=list)
    color_id: Optional[str] = None
    kind: str = ""              # assignment / academic / program
