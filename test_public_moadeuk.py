import unittest
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from auto_deadline import export_row
from multisource import read_saved, DETAIL_ORDER, KST, make
from public_moadeuk import parse_cards, parse_moadeuk_due, parse_page_info
from range_runner import run_range

SAMPLE_HTML = """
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
    <div><button aria-current="page">1</button><button aria-label="2페이지">2</button></div>
    <span>1 / 25 페이지</span>
  </nav>
</section>
"""


class FastPace:
    interval = 15
    def wait(self): pass


class MoadeukTests(unittest.TestCase):
    def test_saved_public_listing(self):
        with TemporaryDirectory() as tmp:
            page = Path(tmp)/'page2.html'
            page.write_text(SAMPLE_HTML, encoding="utf-8")
            items = read_saved(page,date(2026,12,20))
            self.assertEqual(items[0].source, "moadeuk")
            self.assertEqual(items[0].due,date(2026,12,20))

    def test_detail_order_places_moadeuk_after_freeticket(self):
        self.assertEqual(DETAIL_ORDER[:3], ("freeticket", "moadeuk", "eventskr"))

    def test_parse_due_variants(self):
        today = date(2026, 12, 20)
        self.assertEqual(parse_moadeuk_due("오늘 마감", today), date(2026, 12, 20))
        self.assertEqual(parse_moadeuk_due("D-5", today), date(2026, 12, 25))
        self.assertEqual(parse_moadeuk_due("12.20 까지", today), date(2026, 12, 20))
        self.assertEqual(parse_moadeuk_due("01.03 까지", today), date(2027, 1, 3))

    def test_parse_page_info(self):
        self.assertEqual(parse_page_info(SAMPLE_HTML), (1, 25))

    def test_parse_cards_filters_date_range(self):
        today = date(2026, 12, 20)
        records = parse_cards(SAMPLE_HTML, date(2026, 12, 20), date(2026, 12, 20), today)
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual(rec.source, "moadeuk")
        self.assertEqual(rec.due, date(2026, 12, 20))
        self.assertEqual(rec.organizer, "하츠")
        self.assertEqual(rec.title, "유튜브 구독 이벤트")
        self.assertEqual(rec.kind, "간단 응모")
        self.assertEqual(rec.prize, "스팀청소기, 신세계상품권")
        self.assertEqual(rec.platform, "유튜브")
        self.assertEqual(rec.fallback, "https://moadeuk.com/giveaways/auto-allcon-0a6a9d438db26508")

    def test_run_range_collects_moadeuk_after_freeticket(self):
        order = []
        today = date(2026, 12, 20)
        ft_rec = make("freeticket", today, "하츠", "유튜브 구독 이벤트", "간단 응모", "스팀청소기", "https://freeticket.co.kr/deal/1", platform="유튜브")
        md_rec = make("moadeuk", today, "하츠", "유튜브 구독 이벤트", "간단 응모", "스팀청소기", "https://moadeuk.com/giveaways/auto-1", platform="유튜브")

        def fake_ft(start, end, t, pace, stop, clock, notify, checkpoint, **kwargs):
            order.append("freeticket")
            checkpoint([ft_rec])
            return [ft_rec]

        def fake_md(start, end, t, pace, stop, clock, notify, checkpoint, **kwargs):
            order.append("moadeuk")
            checkpoint([md_rec])
            return [md_rec]

        with TemporaryDirectory() as tmp:
            with patch("public_freeticket.collect_freeticket", side_effect=fake_ft), \
                 patch("public_moadeuk.collect_moadeuk", side_effect=fake_md):
                outcome = run_range(
                    today, today, Path(tmp), FastPace(),
                    live_freeticket=True, live_moadeuk=True, live_suto=False, live_eventskr=False,
                    now=datetime(2026, 12, 20, 12, 0, tzinfo=KST), clock=lambda: today,
                )
        self.assertEqual(order, ["freeticket", "moadeuk"])
        rows = outcome.results[0][0]
        self.assertEqual(len(rows), 1)
        row = export_row(next(iter(rows.values())))
        # FreeTicket detail URL has higher priority than Moadeuk detail URL
        self.assertEqual(row[6], "https://freeticket.co.kr/deal/1")


if __name__ == "__main__":
    unittest.main()
