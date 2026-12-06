"""명령줄 진입점.

  python -m cau_assistant google-auth     구글 로그인(캘린더·Gmail 권한) 한 번
  python -m cau_assistant login           e-Advisor·레인보우에 직접 로그인해 세션 저장
  python -m cau_assistant run             과제·학사일정 → 캘린더, 레인보우·공지 → 3일마다 정리 메일
  python -m cau_assistant run --dry-run   구글에 아무것도 보내지 않고 결과만 확인
  python -m cau_assistant run --force-digest   주기와 상관없이 정리 메일을 지금 보내기
  python -m cau_assistant test-ollama     Ollama 연결·모델 확인
  python -m cau_assistant test-mail       나에게 시험 메일 보내기
  python -m cau_assistant check           설치·설정 상태 점검
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime

from . import ai, notify, pipeline, state as st
from .config import DATA, load
from .parse import KST

log = logging.getLogger("cau_assistant")


def _setup_logging(verbose: bool):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    DATA.mkdir(exist_ok=True)
    fmt = "%(asctime)s %(levelname)s %(message)s"
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, format=fmt,
                        handlers=[logging.StreamHandler(sys.stdout),
                                  logging.FileHandler(DATA / "run.log", encoding="utf-8")])


def _llm(cfg):
    llm = ai.Ollama(cfg.ollama_host, cfg.ollama_model)
    if llm.available():
        return llm
    log.warning("Ollama(%s, %s)를 쓸 수 없어 키워드 판단으로 대신합니다.", cfg.ollama_host, cfg.ollama_model)
    return None


def cmd_google_auth(cfg, args):
    from .google_api import get_credentials
    get_credentials(cfg.google_credentials, interactive=True)
    print("구글 인증 완료: data/google_token.json 저장")


def cmd_login(cfg, args):
    from .browser import CauSession
    with CauSession(cfg, headless=False) as s:
        s.ensure_eadvisor(interactive=True)
        s.ensure_rainbow(interactive=True)
    print("로그인 세션을 data/auth_state.json에 저장했습니다.")


def cmd_test_ollama(cfg, args):
    """실제 실행과 같은 방식(묶음 판단)으로 로컬 AI를 시험한다."""
    import time
    from datetime import date
    llm = ai.Ollama(cfg.ollama_host, cfg.ollama_model)
    if not llm.available():
        print(f"실패: {cfg.ollama_host} 에 연결할 수 없거나 설치된 모델이 없습니다."
              f"\n  → Ollama 앱 실행 여부 확인, `ollama pull {cfg.ollama_model}`")
        return 1
    from .models import Notice, Program
    samples = [("예술공학부", "2026-동계 계절학기 추가 수강신청 안내 (~12.15)"),
               ("학교 홈페이지", "2027학년도 1학기 재입학 신청 안내"),
               ("e-Class 과목공지", "[운영체제] 기말 프로젝트 제출 방법 안내"),
               ("학교 홈페이지", "11월 4주차 베스트셀러 도서 안내"),
               ("소프트웨어학부", "임베디드 리눅스 학부연구생 모집")]
    ns = [Notice(id=str(i), source=src, title=t, url="", date=date.today()) for i, (src, t) in enumerate(samples)]
    p = Program(id="t", no="0", title="[SW중심대학] 임베디드 리눅스 디바이스 드라이버 실습 캠프", url="",
                apply_start=None, apply_end=None, course_start=None, course_end=None,
                detail="대상 모든 캠퍼스 > 모든 대학 > 모든 학부(과) > 모든 학년 > 모든 대상 선발방식 선착순 "
                       "강좌내용 라즈베리파이로 GPIO 드라이버 작성 실습.")
    t0 = time.time()
    ai.judge_notices(llm, cfg.profile, cfg.campus, ns)
    ai.judge_programs(llm, cfg.profile, cfg.campus, [p])
    secs = time.time() - t0
    for n in ns:
        print(f"  {n.score:>2}/10  [{n.source}] {n.title}\n         {n.reason}  ({n.judged_by})")
    print(f"  {p.score:>2}/10  [비교과] {p.title}\n         {p.reason}  ({p.judged_by}, 신청가능 {p.eligible})")
    by_ai = sum(1 for x in ns + [p] if x.judged_by.startswith("ollama"))
    if by_ai < len(ns) + 1:
        print(f"실패: {len(ns) + 1}건 중 {by_ai}건만 {llm.model}가 판단했습니다(나머지는 키워드). data/run.log를 확인하세요.")
        return 1
    print(f"성공: {llm.model}가 6건을 모두 판단했습니다 ({secs:.0f}초).")
    return 0


def cmd_check(cfg, args):
    """설치·설정 상태를 한 번에 점검한다."""
    from .config import ROOT
    rows = []

    def row(ok, name, hint=""):
        rows.append(ok)
        print(f"  {'✅' if ok else '❌'} {name}" + (f"  →  {hint}" if hint and not ok else ""))

    print("CAU 학사 비서 점검")
    row("@" in cfg.email and "your.name" not in cfg.email, f"알림 받을 메일: {cfg.email}", "config.toml의 email을 본인 Gmail로")
    llm = ai.Ollama(cfg.ollama_host, cfg.ollama_model)
    ok = llm.available()
    row(ok, f"Ollama 모델 {llm.model}",
        f"Ollama 앱 실행 후 `ollama pull {cfg.ollama_model}` (없어도 키워드 판단으로 동작)")
    row(cfg.google_credentials.exists(), f"구글 OAuth 파일 {cfg.google_credentials.name}", "설치 안내 4단계")
    from .google_api import TOKEN
    row(TOKEN.exists(), "구글 로그인 토큰", "python -m cau_assistant google-auth")
    from .browser import STATE_FILE
    row(STATE_FILE.exists(), "학교 로그인 세션", "python -m cau_assistant login (또는 run 할 때 창에서 로그인)")
    print(f"\n프로젝트 폴더: {ROOT}\n데이터 폴더: {DATA}")
    return 0 if all(rows) else 1


def cmd_test_mail(cfg, args):
    from .google_api import get_credentials, send_mail
    creds = get_credentials(cfg.google_credentials, interactive=True)
    send_mail(creds, cfg.email, "[CAU 학사 비서] 시험 메일", "<p>메일 발송이 정상 동작합니다.</p>")
    print(f"{cfg.email} 로 시험 메일을 보냈습니다.")


def cmd_run(cfg, args):
    from .browser import CauSession, LoginRequired
    from .collect import collect_eadvisor, collect_notices, collect_rainbow

    now = datetime.now(KST)
    state = st.load()
    ead, programs, notices, errors = None, None, None, []
    interactive = not args.no_interactive

    with CauSession(cfg, headless=not args.show_browser) as s:
        logged_in = False
        try:
            s.ensure_eadvisor(interactive=interactive)
            logged_in = True
            ead = collect_eadvisor(s)
        except LoginRequired as e:
            errors.append(("login", f"e-Advisor: {e}"))
        except Exception as e:  # noqa: BLE001
            log.exception("e-Advisor 수집 실패")
            errors.append(("error", f"e-Advisor 수집 실패: {e}"))
        if logged_in:   # 과제 수집이 실패해도 공지는 따로 시도
            try:
                notices = collect_notices(s, cfg.enotice_types, cfg.departments,
                                          set(state.get("seen_notices", {})), cfg.notice_max_details)
            except Exception as e:  # noqa: BLE001
                log.exception("공지 수집 실패")
                errors.append(("error", f"공지 수집 실패: {e}"))
        if not args.skip_rainbow:
            try:
                s.ensure_rainbow(interactive=interactive)
                programs = collect_rainbow(s, cfg.rainbow_pages, set(state.get("seen_programs", {})),
                                           cfg.rainbow_max_details)
            except LoginRequired as e:
                errors.append(("login", f"레인보우: {e}"))
            except Exception as e:  # noqa: BLE001
                log.exception("레인보우 수집 실패")
                errors.append(("error", f"레인보우 수집 실패: {e}"))

    llm = _llm(cfg)
    res = pipeline.process(cfg, state, ead, programs, notices, llm, now, force_digest=args.force_digest)

    # ---- 결과 기록(공모전 증빙·디버깅용)
    snapshot = {
        "run_at": now.isoformat(),
        "errors": [m for _, m in errors],
        "assignments": [a.to_dict() for a in (ead or {}).get("assignments", [])],
        "academic": [e.to_dict() for e in (ead or {}).get("academic", [])],
        "attendance": [a.to_dict() for a in (ead or {}).get("attendance", [])],
        "programs_judged_this_run": [p.to_dict() for p in res.judged_programs],
        "notices_judged_this_run": [n.to_dict() for n in res.judged_notices],
        "calendar_events": len(res.events),
        "pending_for_digest": {k: len(v) for k, v in state.get("pending", {}).items()},
        "digest": None if not res.digest else {
            "briefing": res.digest.briefing,
            "recommended": [p["title"] for p in res.digest.recommended],
            "important_notices": [n["title"] for n in res.digest.important_notices]},
    }
    (DATA / "last_run.json").write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    if cfg.write_ics:
        from .ics import write_ics
        write_ics(res.events, DATA / "cau_calendar.ics", cfg.calendar_name)

    print(f"\n과제 {len(snapshot['assignments'])}건 · 학사일정 {len(snapshot['academic'])}건 · "
          f"출결 {len(snapshot['attendance'])}과목 → 캘린더 일정 {len(res.events)}건")
    print(f"새로 판단한 비교과 {len(res.judged_programs)}건 · 공지 {len(res.judged_notices)}건 · "
          f"정리 메일 대기 {snapshot['pending_for_digest']}")
    if res.digest:
        print(f"정리 메일: 이번 실행에 보냄 (꼭 볼 공지 {len(res.digest.important_notices)}, "
              f"추천 비교과 {len(res.digest.recommended)}, 곧 마감 {len(res.digest.due_soon)})")
    elif ead is None and programs is None and notices is None:
        print("정리 메일: 수집된 내용이 없어 만들지 않음")
    else:
        print("정리 메일: 아직 주기가 안 됨")
    for _, m in errors:
        print(f"  ⚠ {m}")
    for m in res.instant_attendance:
        print(f"  🚨 {m}")

    if args.dry_run:
        print("\n[dry-run] 구글 캘린더·Gmail에는 보내지 않았습니다. 결과: data/last_run.json, data/cau_calendar.ics")
        if res.digest:
            preview = DATA / "digest_preview.html"
            preview.write_text(notify.digest_html(now, res.digest, None), encoding="utf-8")
            print(f"정리 메일 미리보기: {preview}")
        return 0   # dry-run은 상태를 저장하지 않음(같은 내용으로 다시 실행해 볼 수 있게)

    # ---- 구글 캘린더 + Gmail
    from .google_api import Calendar, get_credentials, send_mail
    creds = get_credentials(cfg.google_credentials, interactive=interactive)
    cal_stats = {}
    if not args.no_calendar and res.events:
        cal_stats = Calendar(creds, cfg.calendar_name, state.setdefault("google", {})).sync(res.events)
        log.info("캘린더 반영: %s", cal_stats)

    if not args.no_mail and cfg.email:
        login_errors = [m for kind, m in errors if kind == "login"]
        if login_errors and state.get("last_login_alert") != now.date().isoformat():
            send_mail(creds, cfg.email, "[CAU 학사 비서] 학교 시스템 로그인이 필요합니다",
                      notify.login_needed_html(" / ".join(login_errors)))
            state["last_login_alert"] = now.date().isoformat()
        if res.instant_attendance:
            send_mail(creds, cfg.email, f"[CAU 학사 비서] 출결 변동 {len(res.instant_attendance)}건",
                      notify.attendance_html(res.instant_attendance))
        if res.digest:
            send_mail(creds, cfg.email, notify.digest_subject(now, res.digest),
                      notify.digest_html(now, res.digest, cal_stats))
            pipeline.mark_digest_sent(state, now)
            log.info("정리 메일 발송")

    st.save(state)
    return 1 if errors and ead is None and programs is None else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cau_assistant", description="CAU 학사 비서")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("google-auth", help="구글 로그인(캘린더·Gmail 권한)")
    sub.add_parser("login", help="e-Advisor·레인보우에 직접 로그인해 세션 저장")
    sub.add_parser("test-ollama", help="Ollama 연결 확인")
    sub.add_parser("test-mail", help="시험 메일 보내기")
    sub.add_parser("check", help="설치·설정 상태 점검")
    r = sub.add_parser("run", help="수집 → AI → 캘린더·메일")
    r.add_argument("--dry-run", action="store_true", help="구글에 보내지 않고 결과만 확인(상태도 저장 안 함)")
    r.add_argument("--force-digest", action="store_true", help="주기와 상관없이 이번에 정리 메일 보내기")
    r.add_argument("--no-mail", action="store_true")
    r.add_argument("--no-calendar", action="store_true")
    r.add_argument("--skip-rainbow", action="store_true")
    r.add_argument("--show-browser", action="store_true", help="처음부터 브라우저 창을 보이게 실행")
    r.add_argument("--no-interactive", action="store_true",
                   help="세션이 끊겨도 로그인 창을 띄우지 않고 메일로만 알림")
    args = ap.parse_args(argv)

    _setup_logging(args.verbose)
    cfg = load()
    handler = {"google-auth": cmd_google_auth, "login": cmd_login, "run": cmd_run,
               "test-ollama": cmd_test_ollama, "test-mail": cmd_test_mail, "check": cmd_check}[args.cmd]
    return handler(cfg, args) or 0
