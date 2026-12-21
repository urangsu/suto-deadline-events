import unittest
import csv
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from openpyxl import load_workbook
from multisource import (Record, Candidate, extract_links, canonical, deadline,
                         import_html, import_capture, merge_records, from_suto,
                         as_row, title_parts, combine_imports)
from batch_journal import BatchJournal
from range_runner import run_range
from auto_deadline import KST
from test_auto_deadline import fixture, TARGET, TODAY
from test_range_runner import FastPace

DAY=date(2026,12,27)
INSTAGRAM="https://www.instagram.com/p/Dgy0gBLs_g7/"
FORM="https://forms.gle/pa4QU1EJc1RRc55D7"

EVENTSKR="""<div class="event-header"><h1>지학사 산타 지단이에게 소원을 말해봐</h1>
<div class="event-meta"><div><i class="bi bi-calendar-event"></i>2026년 12월 17일 ~ 12월 27일</div>
<div><i class="bi bi-tag"></i>작문/댓글</div></div></div>
<div class="event-fact"><dt>주최</dt><dd>지학사</dd></div>
<div class="desc-section"><div>공식채널 팔로우하기, 댓글 남기기
<a href="https://www.instagram.com/p/Dgy0gBLs_g7/">원본 게시물</a>
✔ 이벤트 경품 - 네이버 페이 5,000원 권 ✔ 이벤트 기간 - 12/11 ~ 12/27</div></div>"""

TIPPING="""<section id="quickBannerViewCon">
<h1 class="quick-banner-view-tit">한국건강가정진흥원 만족도조사 이벤트!</h1>
<font>주최자: 한국건강가정진흥원</font><span>2026.12.17(목) ~ 12.21(월)</span>
<div class="text-view-textarea">✅ 설문 링크: https://forms.gle/pa4QU1EJc1RRc55D7
✅ 참여 기간: 2026.12.17(목) ~ 12.21(월) 낮 12시
✅ 경품: 컴포즈커피 5,000원권</div></section>"""

class MultiTests(unittest.TestCase):
    def test_link_order_is_independent_of_merge_order(self):
        from auto_deadline import export_row
        sites = [
            ("suto","https://www.suto.co.kr/cpevent/1"),
            ("tipping","https://www.tippingkorea.co.kr/detail?id=2"),
            ("eventhouse","https://www.eventhouse.kr/detail?id=3"),
            ("eventskr","https://events.kr/event.php?id=4"),
            ("freeticket","https://freeticket.co.kr/deal/example/"),
        ]
        for offset in range(len(sites)):
            for order in (sites[:offset+1], list(reversed(sites[:offset+1]))):
                records = [Record(src,DAY,"한국전력","만족도 조사",fallback=url) for src,url in order]
                merged, = merge_records(records)
                expected = sites[offset][1]
                self.assertEqual(export_row(as_row(merged))[5:7], ["",expected])
                merged.candidates = (Candidate(FORM,"form","entry","설문"),)
                self.assertEqual(export_row(as_row(merged))[5:7], [FORM,expected])

    def test_freeticket_capture_uses_host_and_real_calendar_date(self):
        nodes = [
            {"i":0,"d":0,"t":"article","a":{"data-deal":"car","data-ends":"2026-12-21T00:00:00+09:00"}},
            {"i":1,"d":1,"t":"p","a":{"class":"organizer"},"v":"현대자동차"},
            {"i":2,"d":1,"t":"h3","a":{"class":"benefit"}},
            {"i":3,"p":2,"d":2,"t":"a","a":{"href":"https://freeticket.co.kr/deal/car/"},"v":"시승권"},
            {"i":4,"d":1,"t":"p","a":{"class":"row-steps"},"v":"전시장 방문"},
            {"i":5,"d":1,"t":"span","v":"12월 20일 마감"},
        ]
        capture = {"page":{"url":"https://freeticket.co.kr/"},
                   "selections":[{"domSample":{"nodes":nodes}}]}
        record, = import_capture(capture)
        self.assertEqual(record.due,date(2026,12,20))
        self.assertEqual(as_row(record)[3],"[현대차] 전시장 방문")
        nodes[-1]["v"] = "A 12월 19일 마감 · B 12월 20일 마감"
        self.assertEqual(import_capture(capture),[])

    def test_prefix_is_organizer_not_category_or_source(self):
        self.assertEqual(title_parts("[프리티켓] [공공기관] [한국전력공사] 설문"),
                         ("한국전력", "설문"))
        self.assertEqual(title_parts("[공공기관] 설문", "현대자동차"),
                         ("현대차", "설문"))
        self.assertEqual(title_parts("[공공기관] 설문"),
                         ("주최사 미확인", "설문"))
        self.assertEqual(title_parts("[GS] 댓글 이벤트"), ("GS", "댓글 이벤트"))
    def test_real_selector_detail(self):
        r,=import_html(EVENTSKR,"https://events.kr/event.php?id=1")
        self.assertEqual(r.due,DAY)
        self.assertEqual(r.organizer,"지학사")
        self.assertEqual(r.choose()[0],INSTAGRAM)
        self.assertIn("직접 열람 미검증",r.note())
        self.assertIn("5,000원",r.prize)

    def test_bare_form_and_time(self):
        r,=import_html(TIPPING,captured=date(2026,12,17))
        self.assertEqual(r.due,date(2026,12,21))
        self.assertEqual(r.choose()[0],FORM)
        self.assertEqual(r.deadline_time,"낮 12시")
        self.assertIn("컴포즈커피",r.prize)

    def test_query_and_profile_filter(self):
        body='<a href="https://youtube.com/watch?v=ABC&amp;utm_source=x">영상</a><a href="https://instagram.com/profile/">프로필</a><a href="https://example.com/privacy">개인정보</a>'
        links=extract_links(body)
        self.assertEqual(len(links),1)
        self.assertEqual(canonical(links[0].url),"youtube.com/watch?v=ABC")
        self.assertIn("v=ABC",links[0].url)

    def test_post_before_auth(self):
        body=f'댓글 작성 후 <a href="{INSTAGRAM}">댓글</a><br>인증 폼: {FORM}'
        r=Record("eventskr",DAY,"지학사","소원","인스타그램","댓글",fallback="https://events.kr/event.php?id=3",candidates=extract_links(body),body=body)
        self.assertEqual(r.choose()[0],INSTAGRAM)
        self.assertIn(FORM,r.note())

    def test_conflicting_links_keep_fallback(self):
        r=Record("suto",DAY,"기관","이벤트",fallback="https://www.suto.co.kr/cpevent/100",candidates=(
          Candidate(INSTAGRAM,"post","entry",""),Candidate("https://instagram.com/p/OTHER/","post","entry","")))
        self.assertEqual(r.choose()[0],r.fallback)

    def test_natural_merge_preserves_different_events_and_records(self):
        a=Record("suto",DAY,"한국수자원공사","연말 댓글 이벤트",kind="댓글",fallback="https://www.suto.co.kr/cpevent/100",tracking=("O","답변","","","",""))
        host,title=title_parts("[K-water] 연말 댓글 EVENT")
        b=Record("eventskr",DAY,host,title,kind="댓글",candidates=(Candidate(INSTAGRAM,"post","entry","본문"),))
        c=Record("tipping",DAY,"한국수자원공사","연말 만족도 조사",kind="설문")
        rows=merge_records([a,b,c])
        self.assertEqual(len(rows),2)
        self.assertEqual(as_row(rows[0])[5],INSTAGRAM)
        self.assertEqual(as_row(rows[0])[9:11],["O","답변"])

    def test_same_title_conflicting_originals(self):
        a=Record("suto",DAY,"기관","연말 댓글",candidates=(Candidate(INSTAGRAM,"post","entry",""),))
        b=Record("eventskr",DAY,"기관","연말 댓글",candidates=(Candidate("https://instagram.com/p/OTHER/","post","entry",""),))
        self.assertEqual(len(merge_records([a,b])),2)

    def test_relative_date_requires_capture(self):
        self.assertIsNone(deadline("D-3"))
        self.assertEqual(deadline("D-3",date(2026,12,17)),date(2026,12,20))
        self.assertEqual(deadline("2026.12.28~01.02"),date(2027,1,2))

    def test_eventhouse_list(self):
        body='''<div class="list_row eh-news-row"><div class="list_subject">
        <span class="eh-company-desktop"><strong>뱅크잇</strong></span>소소한 선행 미션 댓글 이벤트<sup>100</sup></div>
        <div class="list_cates">댓글/단문</div><div class="list_gift">기프티콘</div>
        <div class="list_day"><span class="eh-list-dday-hover">D-3</span></div>
        <a class="eh-list-entry-link" href="/sites/fgo.php">방문</a></div>'''
        r,=import_html(body,captured=date(2026,12,17))
        self.assertEqual(r.organizer,"뱅크잇")
        self.assertEqual(r.title,"소소한 선행 미션 댓글 이벤트")
        self.assertEqual(r.due,date(2026,12,20))
        self.assertEqual(r.choose()[0],"")  # never invent a missing query

    def test_local_batch_and_recovery(self):
        with TemporaryDirectory() as tmp:
            out=Path(tmp); source=out/"detail.html"; source.write_text(EVENTSKR,encoding="utf-8")
            now=datetime(2026,12,17,tzinfo=KST)
            o=run_range(DAY,DAY,out,FastPace(),saved_paths=[source],live_suto=False,
                        browser_factory=lambda:self.fail("network opened"),now=now)
            self.assertFalse(o.complete)
            self.assertEqual(len(o.results[0][0]),1)
            book=load_workbook(o.paths[0])
            sheet=book[DAY.isoformat()]
            self.assertEqual(sheet.max_column,13)
            self.assertEqual(sheet["F2"].hyperlink.target,INSTAGRAM)
            self.assertIn("미검증",sheet["F2"].comment.text)
            book.close()
            with o.paths[1].open(encoding="utf-8-sig",newline="") as f:
                self.assertEqual([len(r) for r in csv.reader(f,delimiter="\t")],[13,13])
            journal,=list((out/".suto-checkpoints").glob("*.sqlite3"))
            recovered=run_range(DAY,DAY,out,FastPace(),live_suto=False,resume_path=journal,
                        browser_factory=lambda:self.fail("network opened"),
                        now=datetime(2026,12,17,1,tzinfo=KST))
            self.assertEqual(len(recovered.results[0][0]),1)
            self.assertFalse(recovered.complete)

    def test_date_tabs_only(self):
        with TemporaryDirectory() as tmp:
            out=Path(tmp); source=out/"detail.html"; source.write_text(EVENTSKR,encoding="utf-8")
            o=run_range(DAY,DAY,out,FastPace(),saved_paths=[source],live_suto=False,
                        include_overview=False,now=datetime(2026,12,17,tzinfo=KST))
            book=load_workbook(o.paths[0])
            self.assertEqual(book.sheetnames,["수합 현황",DAY.isoformat()])
            book.close()

    def test_mia_href_only(self):
        capture={"page":{"url":"https://events.kr/event.php"},"capturedAt":"2026-12-17T12:00:00Z","selections":[
            {"element":{"tag":"h1","attrs":{}},"text":"지학사 소원"},
            {"element":{"tag":"div","attrs":{"class":"event-fact"}},"text":"주최 지학사"},
            {"element":{"tag":"div","attrs":{}},"text":"2026년 12월 17일 ~ 12월 27일","domSample":{"nodes":[{"a":{"class":"bi-calendar-event"}}]}},
            {"element":{"tag":"div","attrs":{"class":"desc-section"}},"text":"댓글로 응모하기",
             "domSample":{"nodes":[{"a":{"href":INSTAGRAM},"v":"응모하기"}]}}
        ]}
        r,=import_capture(capture)
        self.assertEqual(r.choose()[0],INSTAGRAM)

    def test_journal_page_recovery(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"batch.sqlite3"
            row=[DAY.isoformat(),"인스타그램","댓글","[지학사] 소원","커피","https://www.suto.co.kr/cpevent/7","","","7"]+[""]*8
            with BatchJournal(p,DAY,DAY) as j:
                j.record_page(DAY,1,{"7":row})
            with BatchJournal(p,DAY,DAY,resume=True) as j:
                records=j.recover()
            self.assertEqual(len(records),1)
            self.assertEqual(records[0].title,"소원")

if __name__=="__main__":
    unittest.main()
