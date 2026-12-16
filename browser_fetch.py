"""Read public event lists without waiting for unrelated page resources."""
import re
import time
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, sync_playwright

PAGE_TIMEOUT = 75
POPUP = '.kwsm-sheet:visible'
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

    def _dismiss_keyword_prompt(self, deadline):
        sheet = self.page.locator(POPUP).first
        if not sheet.is_visible():
            return False
        heading = sheet.get_by_role('heading', name='키워드 알림 받기', exact=True)
        try:
            heading.wait_for(state='visible', timeout=min(2000, self._remaining(deadline)))
        except PlaywrightTimeoutError as exc:
            raise BrowserAccessError('알 수 없는 팝업: 자동으로 닫지 않습니다.') from exc
        self.notify('키워드 알림 팝업 감지')
        # Both are the site's explicit dismiss controls. Never click login or consent.
        controls = (
            (sheet.locator('button.kwsm-btn.secondary[onclick="kwsmSkip()"]').filter(has_text=re.compile(r'^\s*나중에\s*$')).first, '나중에'),
            (sheet.locator('button.kwsm-close-x[onclick="kwsmSkip()"]').first, 'X'),
        )
        for button, label in controls:
            if not sheet.is_visible():
                return True
            try:
                button.click(timeout=min(3000, self._remaining(deadline)))
                sheet.wait_for(state='hidden', timeout=min(2500, self._remaining(deadline)))
                self.notify(f'키워드 알림 팝업: {label} 선택 · 닫힘 확인')
                return True
            except PlaywrightTimeoutError:
                self.notify(f'키워드 알림 팝업: {label} 닫기 미확인')
        raise BrowserAccessError('키워드 알림 팝업을 닫지 못했습니다. 수집 중단.')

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
        while True:
            self._remaining(deadline)
            if self._dismiss_keyword_prompt(deadline):
                ready_since = None
            if self._rows_ready():
                ready_since = ready_since or time.monotonic()
                # Brief quiet window also catches popups inserted just after rows.
                if time.monotonic() - ready_since >= 1.5:
                    if self._dismiss_keyword_prompt(deadline):
                        ready_since = None
                    else:
                        return self.page.content(), self.page.url
            else:
                ready_since = None
            self.page.wait_for_timeout(min(200, self._remaining(deadline)))
