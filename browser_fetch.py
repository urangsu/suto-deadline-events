"""Read public event lists without waiting for unrelated page resources."""
import re
import time
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, sync_playwright

PAGE_TIMEOUT = 75
LATER = 'button.kwsm-btn.secondary[onclick="kwsmSkip()"]'
CLOSE = 'button.kwsm-close-x[onclick="kwsmSkip()"]'
POPUP = ('#kwSubModal:visible, '
         f'.kwsm-sheet:visible:has({LATER}), '
         f'.kwsm-sheet:visible:has({CLOSE})')
ROWS = '#target_tbody > tr, #bo_list table tbody > tr'
READY = '.saveStatus[data-wr_id]'
EMPTY = re.compile(r'게시물이 없|이벤트가 없|자료가 없|등록된.*없|검색 결과가 없')


class BrowserAccessError(RuntimeError):
    pass


class BrowserFetcher:
    def __init__(self, notify=None):
        self.notify = notify or (lambda message: None)
        self.driver = self.browser = self.page = None

    def __enter__(self):
        self.notify('Chrome 실행 중 · 브라우저 준비 대기')
        self.driver = sync_playwright().start()
        try:
            self.browser = self.driver.chromium.launch(channel='chrome', headless=False)
            self.page = self.browser.new_context().new_page()
            self.notify('Chrome 준비 완료')
            return self
        except Exception:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *args):
        try:
            if self.browser:
                self.browser.close()
        finally:
            if self.driver:
                self.driver.stop()

    @staticmethod
    def _remaining(deadline):
        remaining = int((deadline - time.monotonic()) * 1000)
        if remaining <= 0:
            raise BrowserAccessError('이벤트 목록 준비 시간 초과')
        return remaining

    def _popup_visible(self):
        return self.page.locator(POPUP).count() > 0

    def _dismiss_keyword_prompt(self, deadline):
        if not self._popup_visible():
            return False
        # The site's own handler may still be loading at navigation commit.
        if not self.page.evaluate('typeof kwsmSkip === "function"'):
            return False
        for selector, label in ((LATER, '나중에'), (CLOSE, 'X')):
            if not self._popup_visible():
                return True
            button = self.page.locator(
                f'#kwSubModal {selector}:visible:enabled, '
                f'.kwsm-sheet {selector}:visible:enabled').first
            if not button.is_visible():
                continue
            try:
                button.click(timeout=min(800, self._remaining(deadline)))
                self.page.locator(POPUP).first.wait_for(
                    state='hidden', timeout=min(900, self._remaining(deadline)))
                if not self._popup_visible():
                    self.notify(f'키워드 알림 팝업: {label} 선택 · 닫힘 확인')
                    return True
            except PlaywrightTimeoutError:
                pass
        return False

    def _rows_ready(self):
        rows = self.page.locator(ROWS)
        return rows.locator(READY).count() > 0 or rows.filter(has_text=EMPTY).count() > 0

    def __call__(self, url, timeout):
        deadline = time.monotonic() + timeout
        # Commit means response headers received; it does not wait for scripts,
        # ads, or DOMContentLoaded. Reject HTTP access errors before any clicks.
        response = self.page.goto(url, wait_until='commit', timeout=timeout*1000)
        if response is None:
            raise BrowserAccessError('페이지 응답 없음')
        if response.status >= 400:
            raise BrowserAccessError(f'Chrome HTTP {response.status}: 접근 실패, 재시도하지 않습니다.')
        self.notify('페이지 응답 수신 · 팝업 및 이벤트 목록 확인 중')
        ready_since = None
        popup_since = None
        warned = False
        while True:
            self._remaining(deadline)
            if self._popup_visible():
                if popup_since is None:
                    popup_since = time.monotonic()
                    self.notify('키워드 알림 팝업 감지 · 닫기 시도')
                if self._dismiss_keyword_prompt(deadline):
                    popup_since = None
                    ready_since = None
                elif time.monotonic() - popup_since >= 6 and not warned:
                    warned = True
                    self.notify('선택적 알림 팝업 닫힘 미확인 · 공개 목록 확인 계속 (필요 시 직접 X 클릭)')
            else:
                popup_since = None
                warned = False
            if self._rows_ready():
                ready_since = ready_since or time.monotonic()
                # Read already-rendered public rows even if this optional
                # notification remains. Never bypass HTTP/access errors.
                if time.monotonic() - ready_since >= 1.5:
                    if not self._popup_visible() or warned:
                        return self.page.content(), self.page.url
            else:
                ready_since = None
            self.page.wait_for_timeout(min(200, self._remaining(deadline)))
