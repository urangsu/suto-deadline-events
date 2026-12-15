"""Read the public event table from a visible, ordinary Chrome browser."""
import time
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, sync_playwright


class BrowserAccessError(RuntimeError):
    """The browser did not receive an accessible event-list document."""


class BrowserFetcher:
    def __init__(self, notify=None):
        self.notify = notify or (lambda message: None)
        self.driver = self.browser = self.page = None

    def __enter__(self):
        self.driver = sync_playwright().start()
        try:
            self.browser = self.driver.chromium.launch(channel='chrome', headless=False)
            context = self.browser.new_context()
            self.page = context.new_page()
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
            raise BrowserAccessError('페이지 처리 시간 초과')
        return remaining

    def _dismiss_keyword_prompt(self, deadline, grace_ms):
        # The site's own optional notification prompt, not an access challenge.
        sheet = self.page.locator('.kwsm-sheet:visible').first
        if not sheet.is_visible():
            try:
                sheet.wait_for(state='visible', timeout=min(grace_ms, self._remaining(deadline)))
            except PlaywrightTimeoutError:
                return False
        heading = sheet.get_by_role('heading', name='키워드 알림 받기', exact=True)
        if not heading.is_visible():
            raise BrowserAccessError('알 수 없는 팝업: 자동으로 닫지 않습니다.')
        later = sheet.locator('button.kwsm-btn.secondary[onclick="kwsmSkip()"]:visible').get_by_text('나중에', exact=True).first
        try:
            later.click(timeout=self._remaining(deadline))
            sheet.wait_for(state='hidden', timeout=self._remaining(deadline))
        except PlaywrightTimeoutError as exc:
            raise BrowserAccessError('키워드 알림 팝업을 닫지 못했습니다. 수집 중단.') from exc
        self.notify('키워드 알림 팝업: 나중에 선택 · 닫힘 확인')
        return True

    def __call__(self, url, timeout):
        deadline = time.monotonic() + timeout
        response = self.page.goto(url, wait_until='domcontentloaded', timeout=timeout*1000)
        if response is None:
            raise BrowserAccessError('페이지 응답 없음')
        if response.status >= 400:
            raise BrowserAccessError(f'Chrome HTTP {response.status}: 접근 실패, 재시도하지 않습니다.')
        # Check early and again after the event rows have rendered. A delayed
        # optional prompt must be closed through its normal UI before extraction.
        self._dismiss_keyword_prompt(deadline, 1500)
        self.page.locator('#target_tbody > tr, #bo_list table tbody > tr').first.wait_for(
            state='attached', timeout=self._remaining(deadline))
        self._dismiss_keyword_prompt(deadline, 750)
        return self.page.content(), self.page.url
