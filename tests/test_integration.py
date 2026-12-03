"""가짜 학교 서버 + 실제 Playwright 브라우저로 `run --dry-run` 전체를 실행하는 통합 테스트.

    python -m pytest tests/test_integration.py -q      (Playwright 브라우저가 설치돼 있어야 함)
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests import fake_cau

ROOT = Path(__file__).resolve().parent.parent


def _playwright_ok() -> bool:
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            p.chromium.launch(headless=True).close()
        return True
    except Exception:  # noqa: BLE001
        return False


pytestmark = pytest.mark.skipif(not _playwright_ok(), reason="Playwright chromium 없음")


@pytest.fixture(scope="module")
def servers():
    out = {}
    for site, host in (("eadv", "127.0.0.1"), ("rainbow", "localhost"), ("cse", "127.0.0.1"), ("artech", "127.0.0.1")):
        srv, url = fake_cau.start(site, host)
        out[site] = (srv, url)
    yield {k: v[1] for k, v in out.items()}
    for srv, _ in out.values():
        srv.shutdown()


def _run(tmp: Path, servers: dict, *args: str) -> subprocess.CompletedProcess:
    cfg = tmp / "config.toml"
    if not cfg.exists():
        text = (ROOT / "config.example.toml").read_text(encoding="utf-8")
        text = text.replace('channel = "msedge"', 'channel = "chromium"').replace("login_timeout_sec = 300", "login_timeout_sec = 30")
        text = text.replace('host = "http://localhost:11434"', 'host = "http://127.0.0.1:9"')   # Ollama 없음 → 키워드 판단
        cfg.write_text(text, encoding="utf-8")
    env = dict(os.environ, CAU_EADV_BASE=servers["eadv"], CAU_RAINBOW_BASE=servers["rainbow"],
               CAU_CSE_BASE=servers["cse"], CAU_ARTECH_BASE=servers["artech"],
               CAU_DATA_DIR=str(tmp / "data"), CAU_CONFIG=str(cfg), CAU_FORCE_HEADLESS="1", PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, "-m", "cau_assistant", "run", *args], cwd=ROOT, env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=180)


def test_full_dry_run_with_login_then_reuse_session(tmp_path, servers):
    fake_cau.HITS.clear()
    r1 = _run(tmp_path, servers, "--dry-run")
    out = r1.stdout + r1.stderr
    assert r1.returncode == 0, out
    assert "[로그인 확인] e-Advisor" in out and "[로그인 확인] 레인보우시스템" in out, out
    assert "Traceback" not in out, out

    snap = json.loads((tmp_path / "data" / "last_run.json").read_text(encoding="utf-8"))
    assert snap["errors"] == []
    assert len(snap["assignments"]) == 4 and len(snap["academic"]) == 3 and len(snap["attendance"]) == 2
    assert snap["academic"][0]["start"] == "2026-12-01"                     # 타임스탬프 날짜
    assert {a["course"]: a["counts"]["전자출결"]["지각"] for a in snap["attendance"]} == {"컴퓨터그래픽스": 1, "피지컬컴퓨팅과제어": 0}
    assert snap["calendar_events"] == 3 + 3                                  # 날짜 있는 과제 3 + 학사일정 3
    titles = [n["title"] for n in snap["notices_judged_this_run"]]
    assert {"2027학년도 1학기 재입학 시행 안내", "2027학년도 1학기 재입학 안내",
            "[컴퓨터그래픽스][기말고사 예정 공지] => 12월 17일 (목요일) 야간"} <= set(titles)
    assert len(snap["programs_judged_this_run"]) == 30                       # 3쪽 × 10건
    assert (tmp_path / "data" / "digest_preview.html").exists()
    assert (tmp_path / "data" / "cau_calendar.ics").read_text(encoding="utf-8").count("BEGIN:VEVENT") == 6
    assert (tmp_path / "data" / "auth_state.json").exists()

    # 두 번째 실행: 저장된 세션을 그대로 써서 로그인 창 없이 진행
    r2 = _run(tmp_path, servers, "--dry-run")
    out2 = r2.stdout + r2.stderr
    assert r2.returncode == 0 and "[로그인 필요]" not in out2 and "Traceback" not in out2, out2
    snap2 = json.loads((tmp_path / "data" / "last_run.json").read_text(encoding="utf-8"))
    assert len(snap2["assignments"]) == 4 and snap2["errors"] == []
