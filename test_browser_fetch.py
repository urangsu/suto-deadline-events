"""Mock navigation, real Chromium DOM tests; never contacts SUTO."""
import shutil
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright, Error
from browser_fetch import BrowserFetcher, BrowserAccessError

ROWS = '<table><tbody id="target_tbody"><tr><td><span class="saveStatus" data-wr_id="677287">1</span></td></tr></tbody></table>'
POPUP = '<div class="kwsm-sheet"><button class="kwsm-close-x" onclick="kwsmSkip()">✕</button><h3>키워드 알림 받기</h3><button class="kwsm-btn secondary" onclick="kwsmSkip()">나중에</button></div>'
SCRIPT = "<script>function kwsmSkip(){document.querySelector('.kwsm-sheet').style.display='none';window.dismissed=true;}</script>"

def fixture(path):
    if path == '/slow':
        return SCRIPT + POPUP + ROWS + "<script>setTimeout(()=>window.slowScriptLoaded=true,12000)</script>"
    if path == '/late':
        return SCRIPT + POPUP.replace('class="kwsm-sheet"','class="kwsm-sheet" style="display:none"') + ROWS + "<script>setTimeout(()=>document.querySelector('.kwsm-sheet').style.display='block',700)</script>"
    if path == '/x':
        return SCRIPT + POPUP.replace('class="kwsm-btn secondary"','class="kwsm-btn secondary" disabled') + ROWS
    if path == '/stuck':
        return '<script>function kwsmSkip(){}</script>' + POPUP + ROWS
    if path == '/unknown':
        return SCRIPT + POPUP.replace('키워드 알림 받기','다른 팝업') + ROWS
    if path == '/real-modal':
        return ('<div id="kwSubModal" style="display:none"><div class="kwsm-overlay" onclick="kwsmSkip()"></div>'
                + POPUP.replace('<h3>키워드 알림 받기</h3>', '<h3 style="display:none">키워드 알림 받기</h3>')
                + '</div>' + ROWS + '<script>setTimeout(()=>{document.getElementById("kwSubModal").style.display="block"},300);'
                'setTimeout(()=>{window.kwsmSkip=()=>{document.getElementById("kwSubModal").style.display="none";window.dismissed=true}},1000)</script>')
    if path == '/duplicate':
        return SCRIPT.replace("document.querySelector('.kwsm-sheet').style", "document.querySelectorAll('.kwsm-sheet')[1].style") + '<div style="display:none">' + POPUP + '</div>' + POPUP + ROWS
    if path == '/unrelated':
        return '<div class="kwsm-sheet"><button onclick="window.bad=true">닫기</button></div>' + ROWS
    if path == '/empty':
        return '<table><tbody id="target_tbody"><tr><td>등록된 이벤트가 없습니다.</td></tr></tbody></table>'
    if path == '/ad':
        return '<table><tbody id="target_tbody"><tr><td>추천 광고</td></tr></tbody></table>'
    return ROWS


class FixturePage:
    """Only navigation is mocked; locators, clicks, timers and HTML are real."""
    def __init__(self, page):
        self.page = page
        self.goto = Mock(side_effect=self._goto)
        self.url = ''
    def __getattr__(self, name):
        return getattr(self.page, name)
    def _goto(self, url, *, wait_until, timeout):
        self.url = url
        if wait_until != 'commit':
            raise PlaywrightTimeoutError('Simulated DOMContentLoaded timeout')
        path = url.removeprefix('https://fixture.test')
        status = 403 if path == '/403' else 429 if path == '/429' else 200
        if status < 400:
            self.page.set_content(fixture(path))
        return SimpleNamespace(status=status)


class BrowserFetchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.driver = sync_playwright().start()
        try:
            executable = shutil.which('chromium') or shutil.which('google-chrome')
            opts = dict(headless=True)
            if executable: opts['executable_path'] = executable
            elif shutil.which('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'): opts['channel'] = 'chrome'
            cls.browser = cls.driver.chromium.launch(**opts)
        except Error as exc:
            cls.driver.stop(); raise unittest.SkipTest(f'Chromium unavailable: {exc}')
        cls.base = 'https://fixture.test'
    @classmethod
    def tearDownClass(cls):
        cls.browser.close(); cls.driver.stop()
    def setUp(self):
        self.messages=[]; self.fetcher=BrowserFetcher(notify=self.messages.append)
        self.context=self.browser.new_context(); self.fetcher.page=FixturePage(self.context.new_page())
    def tearDown(self): self.context.close()
    def fetch(self,path,timeout=15): return self.fetcher(self.base+path,timeout)[0]
    def test_slow_script_does_not_block_popup_or_rows(self):
        start=time.monotonic(); html=self.fetch('/slow',8)
        self.assertLess(time.monotonic()-start,8); self.assertIn('677287',html)
        self.fetcher.page.goto.assert_called_once_with(self.base+'/slow',wait_until='commit',timeout=8000)
        self.assertTrue(self.fetcher.page.evaluate('window.dismissed'))
        self.assertFalse(self.fetcher.page.evaluate('Boolean(window.slowScriptLoaded)'))
        self.assertTrue(any('나중에 선택' in m for m in self.messages))
    def test_delayed_popup(self):
        self.fetch('/late'); self.assertTrue(self.fetcher.page.evaluate('window.dismissed'))
        self.assertFalse(self.fetcher.page.locator('.kwsm-sheet').is_visible())
    def test_fallback_close_x(self):
        self.fetch('/x'); self.assertTrue(self.fetcher.page.evaluate('window.dismissed'))
        self.assertTrue(any('X 선택' in m for m in self.messages))
    def test_no_popup(self):
        self.assertIn('677287',self.fetch('/plain')); self.assertFalse(any('팝업 감지' in m for m in self.messages))
    def test_stuck_optional_popup_keeps_public_rows(self):
        self.assertIn('677287', self.fetch('/stuck'))
        self.assertTrue(any('닫힘 미확인' in m for m in self.messages))
    def test_renamed_heading_is_not_a_blocker(self):
        self.assertIn('677287', self.fetch('/unknown'))
        self.assertTrue(self.fetcher.page.evaluate('window.dismissed'))
    def test_real_modal_hidden_heading_delayed_handler(self):
        self.assertIn('677287', self.fetch('/real-modal'))
        self.assertTrue(self.fetcher.page.evaluate('window.dismissed'))
        self.assertFalse(self.fetcher.page.locator('#kwSubModal').is_visible())
    def test_hidden_duplicate_is_ignored(self):
        self.assertIn('677287', self.fetch('/duplicate'))
        self.assertTrue(self.fetcher.page.evaluate('window.dismissed'))
    def test_unrelated_button_is_not_clicked(self):
        self.assertIn('677287', self.fetch('/unrelated'))
        self.assertFalse(self.fetcher.page.evaluate('Boolean(window.bad)'))
    def test_access_denied_stops(self):
        for status in (403,429):
            with self.assertRaisesRegex(BrowserAccessError,str(status)): self.fetch('/'+str(status))
        self.assertEqual(self.messages,[])
    def test_empty_list(self): self.assertIn('등록된 이벤트가 없습니다',self.fetch('/empty'))
    def test_ad_only_is_not_ready(self):
        with self.assertRaisesRegex(BrowserAccessError,'목록 준비 시간 초과'): self.fetch('/ad',2)

if __name__ == '__main__': unittest.main()
