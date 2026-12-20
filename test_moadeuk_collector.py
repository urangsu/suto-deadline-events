import unittest
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import load_workbook
from auto_deadline import KST
from moadeuk_collector import collect_moadeuk_range, parse_moadeuk_due, parse_moadeuk_page
from range_runner import run_range
from test_range_runner import DummyBrowser, FastPace

SAMPLE_PAGE_1 = """
<section id="giveaway-results">
  <div>
    <article class="IjjphG_event">
      <div class="IjjphG_picture"><span class="IjjphG_deadline">오늘 마감</span></div>
      <div class="IjjphG_content">
        <div class="IjjphG_host">하츠</div>
        <a class="IjjphG_title" href="/giveaways/auto-allcon-0a6a9d438db26508" title="하츠 유튜브 구독 이벤트">하츠 유튜브 구독 이벤트</a>
        <p class="IjjphG_prize" title="스팀청소기, 신세계상품권"><span>스팀청소기, 신세계상품권</span></p>
        <div class="IjjphG_meta">
          <span><svg class="lucide-users"></svg>인원 미정</span>
          <span><svg class="lucide-calendar-days"></svg>12.20 까지</span>
        </div>
        <span class="IjjphG_tag">간단 응모</span>
      </div>
    </article>
  </div>
  <nav aria-label="응모 목록 페이지">
    <div>
      <button aria-current="page">1</button>
      <button aria-label="2페이지">2</button>
    </div>
    <span>1 / 2 페이지</span>
  </nav>
</section>
"""

SAMPLE_PAGE_2 = """
<section id="giveaway-results">
  <div>
    <article class="IjjphG_event">
      <div class="IjjphG_picture"><span class="IjjphG_deadline">D-5</span></div>
      <div class="IjjphG_content">
        <div class="IjjphG_host">배민아카데미</div>
        <a class="IjjphG_title" href="/giveaways/auto-yuvent-ae9cb85edfc1469c" title="배민 댓글 이벤트">배민 댓글 이벤트</a>
        <p class="IjjphG_prize" title="배민상품권 1만원권"><span>배민상품권 1만원권</span></p>
        <div class="IjjphG_meta">
          <span><svg class="lucide-users"></svg>10명</span>
          <span><svg class="lucide-calendar-days"></svg>12.25 까지</span>
        </div>
        <span class="IjjphG_tag">설문·투표</span>
      </div>
    </article>
  </div>
  <nav aria-label="응모 목록 페이지">
    <div>
      <button aria-label="1페이지">1</button>
      <button aria-current="page">2</button>
    </div>
    <span>2 / 2 페이지</span>
  </nav>
</section>
"""


class MoadeukCollectorTests(unittest.TestCase):
    def test_parse_due_variants(self):
        today = date(2026, 12, 20)
        self.assertEqual(parse_moadeuk_due('오늘 마감', today), date(2026, 12, 20))
        self.assertEqual(parse_moadeuk_due('D-5', today), date(2026, 12, 25))
        self.assertEqual(parse_moadeuk_due('12.20 까지', today), date(2026, 12, 20))
        self.assertEqual(parse_moadeuk_due('01.05 까지', today), date(2027, 1, 5))

    def test_parse_page(self):
        parsed = parse_moadeuk_page(SAMPLE_PAGE_1, date(2026, 12, 20))
        self.assertEqual(parsed.current_page, 1)
        self.assertEqual(parsed.total_pages, 2)
        self.assertEqual(len(parsed.items), 1)
        due, event_id, row = parsed.items[0]
        self.assertEqual(due, date(2026, 12, 20))
        self.assertEqual(event_id, 'moadeuk:auto-allcon-0a6a9d438db26508')
        self.assertEqual(row[1], '모아득(하츠)')
        self.assertEqual(row[2], '간단 응모')
        self.assertEqual(row[3], '하츠 유튜브 구독 이벤트')
        self.assertEqual(row[4], '스팀청소기, 신세계상품권')
        self.assertEqual(row[5], 'https://moadeuk.com/giveaways/auto-allcon-0a6a9d438db26508')
        self.assertEqual(len(row), 17)

    def test_collect_stops_after_end_date(self):
        pages = {1: SAMPLE_PAGE_1, 2: SAMPLE_PAGE_2}
        calls = []

        def fetch(page_num, timeout):
            calls.append(page_num)
            return pages[page_num]

        results = collect_moadeuk_range(
            [date(2026, 12, 20)], date(2026, 12, 20), 10, 30, fetch, pace=FastPace()
        )
        self.assertEqual(calls, [1, 2])
        self.assertEqual(len(results), 1)
        rows, status = results[0]
        self.assertEqual(status[0], '2026-12-20 (모아득)')
        self.assertEqual(status[1], '확인 범위 완료')
        self.assertEqual(len(rows), 1)

    def test_multi_site_run_range_merges_date_sheet(self):
        order = []

        def suto_fetch(url, timeout):
            order.append('suto')
            html = (
                '<div id="calendarDays"><span class="selected-date" data-date="2026-12-20"></span></div>'
                '<table><tbody id="target_tbody"><tr><td>등록된 이벤트가 없습니다.</td></tr></tbody></table>'
            )
            return html, url

        def moadeuk_fetch(page_num, timeout):
            order.append(f'moadeuk:{page_num}')
            return SAMPLE_PAGE_1 if page_num == 1 else SAMPLE_PAGE_2

        with TemporaryDirectory() as tmp:
            outcome = run_range(
                date(2026, 12, 20),
                date(2026, 12, 20),
                Path(tmp),
                FastPace(),
                browser_factory=lambda: DummyBrowser(suto_fetch),
                moadeuk_fetcher=moadeuk_fetch,
                sites=('suto', 'moadeuk'),
                now=datetime(2026, 12, 20, tzinfo=KST),
                clock=lambda: date(2026, 12, 20),
            )
            self.assertTrue(outcome.complete)
            self.assertEqual(order, ['suto', 'moadeuk:1', 'moadeuk:2'])
            self.assertIsNotNone(outcome.paths[0])
            wb = load_workbook(outcome.paths[0])
            self.assertEqual(wb.sheetnames, ['수합 현황', '전체', '2026-12-20'])
            self.assertEqual(wb['2026-12-20'].max_row, 2)


if __name__ == '__main__':
    unittest.main()
