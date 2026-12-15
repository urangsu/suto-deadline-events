import unittest
from unittest.mock import Mock, call
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from browser_fetch import BrowserFetcher, BrowserAccessError


class BrowserFetchTests(unittest.TestCase):
    def setUp(self):
        self.notify = Mock()
        self.fetcher = BrowserFetcher(notify=self.notify)
        self.fetcher.page = Mock()
        self.page = self.fetcher.page
        self.page.url = 'https://www.suto.co.kr/cpevent?isActive=1&event_date=2026-12-15&calOpt=end'
        self.page.goto.return_value.status = 200
        self.sheet = Mock()
        self.sheet.is_visible.return_value = False
        self.sheet.wait_for.side_effect = PlaywrightTimeoutError('not shown')
        self.rows = Mock()
        self.page.locator.side_effect = lambda selector: {
            '.kwsm-sheet:visible': self.sheet,
            '#target_tbody > tr, #bo_list table tbody > tr': self.rows,
        }[selector]
        self.sheet.first = self.sheet
        self.rows.first = self.rows
        self.page.content.return_value = '<table><tbody id="target_tbody"><tr></tr></tbody></table>'

    def test_rendered_page(self):
        self.assertEqual(self.fetcher(self.page.url, 30), (self.page.content.return_value, self.page.url))
        self.page.goto.assert_called_once_with(self.page.url, wait_until='domcontentloaded', timeout=30000)
        self.assertEqual(self.rows.wait_for.call_args.kwargs['state'], 'attached')
        self.assertEqual(self.sheet.wait_for.call_count, 2)
        self.sheet.locator.assert_not_called()

    def test_popup_clicked_before_rows(self):
        self.sheet.is_visible.side_effect = [True, False]
        self.sheet.get_by_role.return_value.is_visible.return_value = True
        button = self.sheet.locator.return_value.get_by_text.return_value.first
        self.sheet.wait_for.side_effect = [None, PlaywrightTimeoutError('not shown')]
        order = Mock()
        order.attach_mock(button.click, 'click')
        order.attach_mock(self.sheet.wait_for, 'sheet_wait')
        order.attach_mock(self.rows.wait_for, 'rows_wait')
        order.attach_mock(self.page.content, 'content')
        self.fetcher(self.page.url, 30)
        self.assertEqual([x[0] for x in order.mock_calls], ['click', 'sheet_wait', 'rows_wait', 'sheet_wait', 'content'])
        self.assertEqual(self.sheet.wait_for.call_args_list[0].kwargs['state'], 'hidden')
        self.notify.assert_called_once()

    def test_delayed_popup(self):
        self.sheet.is_visible.side_effect = [False, False]
        self.sheet.get_by_role.return_value.is_visible.return_value = True
        self.sheet.wait_for.side_effect = [PlaywrightTimeoutError('not shown'), None, None]
        self.fetcher(self.page.url, 30)
        self.sheet.locator.return_value.get_by_text.return_value.first.click.assert_called_once()
        self.notify.assert_called_once()

    def test_popup_stuck_stops(self):
        self.sheet.is_visible.return_value = True
        self.sheet.get_by_role.return_value.is_visible.return_value = True
        with self.assertRaisesRegex(BrowserAccessError, '팝업을 닫지 못했습니다'):
            self.fetcher(self.page.url, 30)
        self.page.content.assert_not_called()

    def test_unknown_popup_stops(self):
        self.sheet.is_visible.return_value = True
        self.sheet.get_by_role.return_value.is_visible.return_value = False
        with self.assertRaisesRegex(BrowserAccessError, '알 수 없는 팝업'):
            self.fetcher(self.page.url, 30)
        self.page.content.assert_not_called()

    def test_access_denied_stops(self):
        for status in (403, 429):
            self.page.reset_mock()
            self.page.goto.return_value.status = status
            with self.assertRaisesRegex(BrowserAccessError, str(status)):
                self.fetcher(self.page.url, 30)
            self.page.goto.assert_called_once()
            self.page.locator.assert_not_called()
            self.page.content.assert_not_called()
