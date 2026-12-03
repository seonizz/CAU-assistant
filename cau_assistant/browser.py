"""Playwright로 e-Advisor·레인보우 세션을 관리한다.

비밀번호는 저장하지 않는다. 세션이 끊겼으면 브라우저 창을 띄우고, 사용자가 직접
로그인할 때까지 기다린 뒤 쿠키(세션 상태)만 data/auth_state.json에 저장한다.
"""
from __future__ import annotations

import logging
import os
import time

from playwright.sync_api import TimeoutError as PWTimeout
from playwright.sync_api import sync_playwright

from .config import DATA, Config
from .parse import EADV_BASE, RAINBOW_BASE, is_rainbow_auth_error

log = logging.getLogger(__name__)

EADV = EADV_BASE
RAINBOW_LIST = f"{RAINBOW_BASE}/site/reservation/lecture/lectureList?menuid=001002002&submode=lecture&reservegroupid=1"
STATE_FILE = DATA / "auth_state.json"


class LoginRequired(Exception):
    """세션이 끊겼고, 대화형 로그인을 할 수 없는 상황."""


class CauSession:
    def __init__(self, cfg: Config, headless: bool = True):
        self.cfg = cfg
        self.headless = headless
        self._pw = None
        self.browser = None
        self.context = None
        self.page = None

    # ------------------------------------------------------------ 생명주기
    def __enter__(self):
        self._pw = sync_playwright().start()
        self._open(self.headless)
        return self

    def __exit__(self, *exc):
        self.close()

    def _open(self, headless: bool):
        kwargs = {"headless": headless}
        if self.cfg.browser_channel and self.cfg.browser_channel != "chromium":
            kwargs["channel"] = self.cfg.browser_channel
        self.browser = self._pw.chromium.launch(**kwargs)
        state = str(STATE_FILE) if STATE_FILE.exists() else None
        self.context = self.browser.new_context(storage_state=state, locale="ko-KR",
                                                timezone_id="Asia/Seoul")
        self.page = self.context.new_page()
        self.headless = headless

    def _reopen_headed(self):
        self.save_state()
        self.context.close()
        self.browser.close()
        self._open(headless=False)

    def save_state(self):
        if self.context:
            self.context.storage_state(path=str(STATE_FILE))

    def close(self):
        try:
            self.save_state()
        except Exception:  # noqa: BLE001
            pass
        for obj in (self.context, self.browser):
            try:
                obj and obj.close()
            except Exception:  # noqa: BLE001
                pass
        if self._pw:
            self._pw.stop()

    # ------------------------------------------------------------ 로그인 확인
    # 로그인 여부는 '지금 보이는 탭의 주소'가 아니라 '이 브라우저의 쿠키로 요청했을 때 로그인 화면으로
    # 튕기는지'로 판단한다. 그래서 사용자가 어느 탭에서 로그인하든, 로그인 후 다른 페이지로 가든 인식된다.
    def eadvisor_logged_in(self) -> bool:
        resp = self.context.request.get(f"{EADV}/main/main.do")
        return resp.ok and "loginForm" not in resp.url

    def rainbow_logged_in(self) -> bool:
        resp = self.context.request.get(RAINBOW_LIST)
        return resp.ok and not is_rainbow_auth_error(resp.url, resp.text())

    def _browser_alive(self) -> bool:
        try:
            return self.browser.is_connected() and any(not p.is_closed() for p in self.context.pages)
        except Exception:  # noqa: BLE001
            return False

    def _wait_user_login(self, check, what: str, start_url: str, interactive: bool):
        if not interactive:
            raise LoginRequired(f"{what} 세션이 만료되었습니다.")
        if self.headless and not os.environ.get("CAU_FORCE_HEADLESS"):
            self._reopen_headed()
        self.page.goto(start_url)
        try:
            self.page.bring_to_front()
        except Exception:  # noqa: BLE001
            pass
        print(f"\n[로그인 필요] 이 프로그램이 새로 띄운 Edge 창에서 {what}에 직접 로그인해 주세요."
              f"\n  - 주소창 아래에 '자동화된 테스트 소프트웨어에 의해 제어되고 있습니다' 문구가 있는 창입니다."
              f"\n  - 평소 쓰는 Edge에서 로그인하면 인식되지 않습니다. 작업 표시줄에서 Edge 창을 하나 더 찾아보세요."
              f"\n  - 로그인이 끝날 때까지 그 창을 닫지 마세요. ({self.cfg.login_timeout_sec}초 동안 기다립니다)")
        deadline = time.time() + self.cfg.login_timeout_sec
        while time.time() < deadline:
            if not self._browser_alive():
                raise LoginRequired(f"{what} 로그인 창이 닫혔습니다. 다시 실행해 주세요.")
            try:
                if check():
                    self.save_state()
                    print(f"[로그인 확인] {what}")
                    return
            except Exception:  # noqa: BLE001  페이지 이동 중 오류는 무시하고 다시 확인
                pass
            time.sleep(2)
        raise LoginRequired(f"{what} 로그인을 {self.cfg.login_timeout_sec}초 안에 확인하지 못했습니다.")

    def ensure_eadvisor(self, interactive: bool = True):
        if self.eadvisor_logged_in():
            return
        self._wait_user_login(self.eadvisor_logged_in, "e-Advisor", f"{EADV}/login/loginForm.do", interactive)

    def ensure_rainbow(self, interactive: bool = True):
        if self.rainbow_logged_in():
            return
        # e-Advisor에 로그인돼 있으면 e-Advisor의 레인보우 바로가기 주소로 자동 연결(통합 로그인)되는지 먼저 시도
        try:
            self.page.goto(f"{RAINBOW_BASE}/index.jsp?prevurl={RAINBOW_BASE}",
                           wait_until="domcontentloaded")
            if self.rainbow_logged_in():
                self.save_state()
                return
        except Exception:  # noqa: BLE001
            pass
        self._wait_user_login(self.rainbow_logged_in, "레인보우시스템", RAINBOW_LIST, interactive)

    # ------------------------------------------------------------ 요청 도우미
    def goto(self, url: str):
        self.page.goto(url, wait_until="domcontentloaded")

    def post_form(self, url: str, data: dict, referer: str | None = None):
        headers = {"X-Requested-With": "XMLHttpRequest"}
        if referer:
            headers["Referer"] = referer
        resp = self.context.request.post(url, form={k: str(v) for k, v in data.items()}, headers=headers)
        if not resp.ok:
            raise RuntimeError(f"POST {url} → {resp.status}")
        return resp

    def post_json(self, url: str, payload: dict):
        resp = self.context.request.post(url, data=payload, headers={"Content-Type": "application/json"})
        if not resp.ok:
            raise RuntimeError(f"POST {url} → {resp.status}")
        return resp.json()

    def get(self, url: str):
        resp = self.context.request.get(url)
        if not resp.ok:
            raise RuntimeError(f"GET {url} → {resp.status}")
        return resp

    def evaluate(self, js: str):
        return self.page.evaluate(js)

    def polite_pause(self, sec: float = 0.6):
        """학교 서버에 부담을 주지 않도록 요청 사이에 잠깐 쉰다."""
        time.sleep(sec)


__all__ = ["CauSession", "LoginRequired", "EADV", "RAINBOW_LIST", "PWTimeout"]
