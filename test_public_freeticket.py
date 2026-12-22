import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from openpyxl import load_workbook

from auto_deadline import export_row, save
from multisource import Record, as_row
from public_freeticket import parse_cards


class FreeTicketTests(unittest.TestCase):
    def test_freeticket_without_direct_url_still_precedes_suto_in_export(self):
        day=date(2026,12,19)
        suto=as_row(Record("suto",day,"업체1","댓글",fallback="https://www.suto.co.kr/cpevent/1"))
        ticket=as_row(Record("freeticket",day,"업체2","설문",fallback="https://freeticket.co.kr/deal/sample/"))
        status=[day.isoformat(),"부분 수집/검증 필요",2,"","","",""]
        with TemporaryDirectory() as out:
            xlsx,_,log=save([({1:suto,2:ticket},status)],Path(out),"priority")
            self.assertIn("freeticket.co.kr 1건",log.read_text(encoding="utf-8-sig"))
            from verify_export import verify
            self.assertEqual(verify(xlsx)[:2], (2,0))
            other=xlsx.with_suffix(".txt")
            other.write_text(other.read_text(encoding="utf-8-sig").replace("/deal/sample/", "/deal/wrong/"),encoding="utf-8-sig")
            with self.assertRaisesRegex(ValueError,"TXT 불일치"):
                verify(xlsx)
            with xlsx.open("rb") as file:
                book=load_workbook(file)
                for tab in ("전체",day.isoformat()):
                    self.assertIsNone(book[tab]["F2"].hyperlink)
                    self.assertEqual(book[tab]["G2"].hyperlink.target,ticket.detail)
                book.close()

    def test_clock_deadline_and_detail_do_not_become_direct_url(self):
        html = """<div id="list">
          <article class="deal-row" data-deal="test" data-ends="2026-12-19T17:00:00+09:00">
            <p class="organizer">민심마켓<span>신규</span></p>
            <h3 class="benefit"><a href="/deal/test/">명미당 제주쑥떡</a></h3>
            <p class="row-meta">12월 19일 17시 마감</p>
            <p class="row-steps">상품 퀴즈 참여</p>
            <button data-go="1">공식 페이지에서 참여</button>
          </article></div>"""
        day = date(2026,12,19)
        record, = parse_cards(html,day,day)
        row = export_row(as_row(record))
        self.assertEqual(row[3],"[민심마켓] 상품 퀴즈 참여")
        self.assertEqual(row[5:7],["","https://freeticket.co.kr/deal/test/"])
        self.assertFalse(parse_cards(html,date(2026,12,20),date(2026,12,20)))
        for label in ("12월 19일(토) 마감", "12월 19일까지","12월 19일 자정 마감","2026.12.19(토) 마감"):
            self.assertEqual(len(parse_cards(html.replace("12월 19일 17시 마감",label),day,day)),1)
        self.assertFalse(parse_cards(html.replace("17시 마감","마감 · 12월 18일 마감"),day,day))
        rejected = {}
        self.assertFalse(parse_cards(html.replace("12월 19일 17시 마감","2027.12.19 마감"),day,day,rejected))
        self.assertIn('불일치', rejected['test'][0])
        self.assertIn('2027.12.19',rejected['test'][2])
