import unittest
from unittest.mock import Mock
from browser_fetch import BrowserFetcher, BrowserAccessError


class BrowserFetchTests(unittest.TestCase):
    def setUp(self):
        self.fetcher = BrowserFetcher()
        self.fetcher.page = Mock()
        self.fetcher.page.url = 'https://www.suto.co.kr/cpevent?isActive=1&event_date=2026-12-15&calOpt=end'

    def test_rendered_page(self):
        page = self.fetcher.page
        page.goto.return_value.status = 200
        page.content.return_value = '<table><tbody id="target_tbody"><tr></tr></tbody></table>'
        self.assertEqual(self.fetcher(page.url, 30), (page.content.return_value, page.url))
        page.goto.assert_called_once_with(page.url, wait_until='domcontentloaded', timeout=30000)
        page.locator.return_value.first.wait_for.assert_called_once_with(state='attached', timeout=30000)

    def test_access_denied_stops(self):
        for status in (403, 429):
            self.fetcher.page.reset_mock()
            self.fetcher.page.goto.return_value.status = status
            with self.assertRaisesRegex(BrowserAccessError, str(status)):
                self.fetcher(self.fetcher.page.url, 30)
            self.fetcher.page.goto.assert_called_once()
            self.fetcher.page.content.assert_not_called()
