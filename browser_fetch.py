"""Read the public event table from a visible, ordinary Chrome browser."""
from playwright.sync_api import sync_playwright


class BrowserAccessError(RuntimeError):
    """The browser did not receive an accessible event-list document."""


class BrowserFetcher:
    def __init__(self):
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

    def __call__(self, url, timeout):
        response = self.page.goto(url, wait_until='domcontentloaded', timeout=timeout*1000)
        if response is None:
            raise BrowserAccessError('페이지 응답 없음')
        if response.status >= 400:
            raise BrowserAccessError(f'Chrome HTTP {response.status}: 접근 실패, 재시도하지 않습니다.')
        # Wait for the rendered rows, not merely the HTML document shell.
        self.page.locator('#target_tbody > tr, #bo_list table tbody > tr').first.wait_for(state='attached', timeout=timeout*1000)
        return self.page.content(), self.page.url
