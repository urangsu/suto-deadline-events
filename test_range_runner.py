import unittest
from datetime import date,datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from urllib.parse import urlsplit,parse_qs
from unittest.mock import patch
from auto_deadline import KST,collect,source_url
from range_runner import dates_between,validate_range,GuiPacer,run_range
from test_auto_deadline import fixture,TARGET,TODAY

class DummyBrowser:
    def __init__(self,fetch): self.fetch=fetch
    def __enter__(self): return self.fetch
    def __exit__(self,*args): pass

class FastPace:
    interval=20
    def wait(self): pass

class RangeTests(unittest.TestCase):
    def test_midnight_isolation_and_selective_retry(self):
        from batch_journal import BatchJournal
        from multisource import Record
        def fetch(url, timeout):
            return fixture(due="오늘",last=1),url
        def ticket(*args, **kwargs):
            args[7]([Record("freeticket",TARGET,"업체","이벤트",fallback="https://freeticket.co.kr/deal/1/")])
        with TemporaryDirectory() as tmp, patch("public_freeticket.collect_freeticket",side_effect=ticket) as ft, patch("public_moadeuk.collect_moadeuk",side_effect=TimeoutError("지연")) as md:
            root = Path(tmp)
            counts = []
            out = run_range(TARGET,TARGET,root,FastPace(),live_freeticket=True,live_moadeuk=True,
                            browser_factory=lambda:DummyBrowser(fetch),site_progress=counts.append,
                            now=datetime(2026,12,14,23,59,tzinfo=KST),clock=lambda:TARGET)
            self.assertEqual(len(out.results[0][0]),2)
            self.assertEqual(counts[-1],{"프리티켓":1,"모아득":0,"슈퍼투데이":1})
            self.assertTrue(any("지연" in w for w in out.warnings))
            journal, = root.glob(".suto-checkpoints/*.sqlite3")
            original = journal.read_bytes()
            retry = run_range(TARGET,TARGET,root,FastPace(),retry_from=journal,live_suto=False,
                              live_freeticket=True,clock=lambda:TARGET)
            self.assertEqual(ft.call_count,2)
            self.assertEqual(md.call_count,1)
            self.assertEqual(journal.read_bytes(), original)
            self.assertEqual(len(retry.results[0][0]),2)
            self.assertEqual(len(BatchJournal.snapshot(journal,TARGET,TARGET)),2)

    def test_page_delay_drawn_from_range_once_per_request(self):
        stop = Event()
        notices = []
        def notify(message):
            notices.append(message)
            stop.set()
        pacer = GuiPacer(15,stop,notify,interval_range=(15,25))
        with patch("range_runner.random.uniform",return_value=18.5) as draw:
            pacer.wait()
            draw.assert_not_called()
            pacer.wait()
            draw.assert_called_once_with(15,25)
        self.assertIn("18.5초",notices[0])
        with self.assertRaises(ValueError):
            GuiPacer(interval_range=(25,15))

    def test_single(self): self.assertEqual(dates_between(TARGET,TARGET),[TARGET])
    def test_inclusive(self): self.assertEqual(dates_between(date(2026,12,31),date(2027,1,2)),[date(2026,12,31),date(2027,1,1),date(2027,1,2)])
    def test_bad_range(self):
        with self.assertRaises(ValueError): validate_range(TARGET,TODAY)
    def test_gui_pacer_stop(self):
        stop=Event();p=GuiPacer(20,stop,lambda _: stop.set());p.wait();p.wait();self.assertTrue(stop.is_set());p.set_interval(35);self.assertEqual(p.interval,35)
    def test_stop_during_wait_keeps_rows(self):
        stop=Event(); calls=[]
        def fetch(url,timeout): calls.append(url);return fixture(),url
        class Pace:
            interval=20
            def wait(self):
                if calls: stop.set()
        rows,s=collect(TARGET,TODAY,40,20,30,fetch,lambda:TODAY,Pace(),stop.is_set)
        self.assertEqual(len(rows),1);self.assertEqual(len(calls),1);self.assertEqual(s[1],'사용자 중지')
    def test_range_only_selected_dates(self):
        calls=[]
        def fetch(url,timeout):
            q=parse_qs(urlsplit(url).query);d=q['event_date'][0];calls.append(d)
            html=f'<div id="calendarDays"><span class="selected-date" data-date="{d}"></span></div><table><tbody id="target_tbody"><tr><td>등록된 이벤트가 없습니다.</td></tr></tbody></table>'
            return html,url
        with TemporaryDirectory() as tmp:
            o=run_range(TARGET,date(2026,12,17),Path(tmp),FastPace(),browser_factory=lambda:DummyBrowser(fetch),now=datetime(2026,12,14,tzinfo=KST),clock=lambda:TODAY)
            self.assertEqual(calls,['2026-12-15','2026-12-16','2026-12-17']);self.assertTrue(o.complete);self.assertTrue(o.paths[0].exists())
    def test_stop_before_start(self):
        with TemporaryDirectory() as tmp:
            o=run_range(TARGET,TARGET,Path(tmp),FastPace(),stop=lambda:True,browser_factory=lambda:self.fail('browser opened'))
            self.assertTrue(o.stopped);self.assertIsNone(o.paths[0]);self.assertIsNone(o.paths[1]);self.assertTrue(o.paths[2].exists());self.assertEqual(o.results[0][1][1],'미시도')
    def test_range_stop_keeps_first_page(self):
        stop=Event();calls=[]
        def fetch(url,timeout): calls.append(url);return fixture(),url
        class Pace:
            interval=20
            def wait(self):
                if calls: stop.set()
        with TemporaryDirectory() as tmp:
            o=run_range(TARGET,date(2026,12,16),Path(tmp),Pace(),stop=stop.is_set,browser_factory=lambda:DummyBrowser(fetch),now=datetime(2026,12,14,tzinfo=KST),clock=lambda:TODAY)
            self.assertEqual(len(calls),1);self.assertTrue(o.stopped);self.assertTrue(o.paths[0].exists());self.assertEqual(len(o.results[0][0]),1);self.assertEqual(o.results[1][1][1],'미시도')

if __name__=='__main__': unittest.main()
