import unittest
from datetime import date
from public_eventskr import collect_eventskr, START, BASE, permitted_path, next_page
from test_multisource import EVENTSKR, DAY, INSTAGRAM
from test_range_runner import FastPace
from bs4 import BeautifulSoup

LIST="""<table><tr class="event-list-row"><td class="event-category-cell">댓글</td>
<td><a class="event-list-link" href="event.php?id=7"><span class="event-host">[지학사]</span>
<strong class="event-title-text">지학사 산타 지단이에게 소원을 말해봐</strong></a></td>
<td><span class="deadline-badge">D-10</span></td></tr></table>"""

class Reader:
    def __init__(self,fail=False):
        self.calls=[];self.fail=fail
    def initialize(self): pass
    def get(self,url):
        self.calls.append(url)
        if url==START:return LIST
        if self.fail: raise PermissionError("HTTP 403")
        return EVENTSKR

class PublicTests(unittest.TestCase):
    def test_permitted_paths(self):
        self.assertTrue(permitted_path(BASE+"/event.php?id=7"))
        self.assertFalse(permitted_path(BASE+"/event_outlink.php?id=7"))
        self.assertFalse(permitted_path("https://other.example/event.php?id=7"))
        self.assertFalse(permitted_path(BASE+"/event.php"))

    def test_pagination_observed_link_only(self):
        soup=BeautifulSoup('<a href="/?filter=deadline_soon&amp;page=2">다음</a>',"html.parser")
        self.assertEqual(next_page(soup,START),BASE+"/?filter=deadline_soon&page=2")
        soup=BeautifulSoup('<a href="/?filter=popular&amp;page=2">다음</a>',"html.parser")
        self.assertIsNone(next_page(soup,START))

    def test_due_today_after_midnight(self):
        reader = Reader()
        reader.get = lambda url: LIST.replace("D-10", "오늘마감") if url==START else EVENTSKR
        result = collect_eventskr(DAY, DAY, date(2026,12,17), FastPace(),
                                  lambda:False, lambda _:None, reader=reader, clock=lambda:DAY)
        self.assertEqual([r.due for r in result.records], [DAY])

    def test_source_detail_merge(self):
        reader=Reader(); captured=date(2026,12,17)
        r=collect_eventskr(DAY,DAY,captured,FastPace(),lambda:False,lambda _:None,
                           reader=reader,clock=lambda:captured)
        self.assertEqual(reader.calls,[START,BASE+"/event.php?id=7"])
        self.assertEqual(len(r.records),1)
        self.assertEqual(r.records[0].choose()[0],INSTAGRAM)
        self.assertFalse(r.complete)

    def test_block_keeps_list_and_no_retry(self):
        reader=Reader(True);captured=date(2026,12,17)
        r=collect_eventskr(DAY,DAY,captured,FastPace(),lambda:False,lambda _:None,
                           reader=reader,clock=lambda:captured)
        self.assertEqual(len(reader.calls),2)
        self.assertEqual(len(r.records),1)
        self.assertEqual(r.records[0].choose()[0],BASE+"/event.php?id=7")
        self.assertIn("403",r.note)

if __name__=="__main__": unittest.main()
