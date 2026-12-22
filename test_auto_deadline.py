import unittest
import csv
from datetime import date
from tempfile import TemporaryDirectory
from pathlib import Path
from openpyxl import load_workbook
from auto_deadline import HEADERS, parse_page, collect, source_url, parse_due, save, export_row

TODAY = date(2026, 12, 14)
TARGET = date(2026, 12, 15)

def fixture(page=1, event_id='677287', due='내일', last=2):
    return f'''<div id="calendarDays"><span class="selected-date" data-date="{TARGET}"></span></div>
    <table><tbody id="target_tbody">
    <tr class="recommend_notice"><td>추천</td><td>광고</td></tr>
    <tr><td colspan="7">이벤트 응모 안내</td></tr>
    <tr><td><span class="saveStatus" data-wr_id="{event_id}">268</span></td><td>팔로우/구독</td>
    <td><a href="/channel"><img class="site_icon st-pf-ico" alt="네이버 블로그 이벤트"></a><a href="/cpevent/{event_id}">[테스트] 블로그 이웃 추가</a><span class="hot_icon">H</span><span class="total_prize">50</span></td>
    <td><span class="event_tag_box"><span id="event_tag_org"><a class="event_tag_key">네이버페이</a><a class="event_tag_key">커피</a><a class="event_tag_key">네이버페이</a></span><a class="event_tag_key">네이버페이</a>+</span></td>
    <td>{due}</td><td>-</td><td>167</td></tr></tbody></table>
    <strong class="pg_current">{page}</strong><a class="pg_end" href="{source_url(TARGET,last)}">맨끝</a>'''

class Tests(unittest.TestCase):
    def test_parse(self):
        p = parse_page(fixture(), source_url(TARGET,1), TARGET,TODAY,1)
        self.assertEqual(len(p.rows),1)
        self.assertEqual(p.rows['677287'][1:5],['네이버 블로그','팔로우/구독','[테스트] 블로그 이웃 추가','네이버페이, 커피'])
        self.assertEqual(p.last,2)
        self.assertFalse(p.errors)
    def test_export_tracking_columns(self):
        p = parse_page(fixture(), source_url(TARGET,1), TARGET,TODAY,1)
        row = p.rows['677287']
        expected = ['마감일', '응모처', '형태', '이벤트명', '경품', '이벤트 링크', '상세 링크', '다츠 제출', '다츠', '뮤즈 제출', '뮤즈', '기타1', '기타2']
        self.assertEqual(HEADERS, expected)
        self.assertEqual(len(row), 17)
        self.assertEqual(row[7:], ['50', '677287'] + ['']*8)
        row[3] = '[공공기관] [한국전력공사] 만족도 조사'
        self.assertEqual(export_row(row), row[:3] + ['[한국전력] 만족도 조사', row[4], '', row[5]] + ['']*6)
        row[9:] = ['O', '다츠 답변', 'X', '뮤즈 답변', 'O', '버드 답변', '기록1', '기록2']
        self.assertEqual(export_row(row)[7:], ['O', '다츠 답변', 'X', '뮤즈 답변', '기록1', '기록2'])
        status = [TARGET.isoformat(), '확인 범위 완료', 1, '1', 1, '', '']
        with TemporaryDirectory() as tmp:
            xlsx, txt, log = save([(p.rows,status)], Path(tmp), 'tracking')
            book = load_workbook(xlsx)
            for name in ('전체', TARGET.isoformat()):
                sheet = book[name]
                self.assertEqual([cell.value for cell in sheet[1]], expected)
                self.assertEqual(sheet.max_column, 13)
                self.assertEqual([sheet.cell(2,i).value for i in range(8,14)], ['O', '다츠 답변', 'X', '뮤즈 답변', '기록1', '기록2'])
                self.assertIsNone(sheet['F2'].hyperlink)
                self.assertEqual(sheet['G2'].hyperlink.target, row[5])
                self.assertIsNone(sheet.auto_filter.ref)
                self.assertEqual(sheet.freeze_panes, 'A2')
                self.assertEqual(sheet.row_dimensions[2].height, 15.75)
                self.assertFalse(sheet['D2'].alignment.wrap_text)
            book.close()
            with txt.open(encoding='utf-8-sig', newline='') as f:
                lines = list(csv.reader(f, delimiter='\t'))
            self.assertEqual(lines, [expected, export_row(row)])
            self.assertTrue(log.exists())
    def test_due(self):
        self.assertEqual(parse_due('01.01',date(2026,12,31),date(2027,1,1)),date(2027,1,1))
        self.assertEqual(parse_due('내일',TODAY,TARGET),TARGET)
        p=parse_page(fixture(due='오늘'),source_url(TARGET,1),TARGET,TODAY,1)
        self.assertFalse(p.rows)
        self.assertTrue(p.errors)
    def test_wrong_page(self):
        with self.assertRaises(ValueError):
            parse_page(fixture(),source_url(TARGET,2),TARGET,TODAY,2)
    def test_collect(self):
        def fetch(url, timeout):
            p=int(url.split('page=')[-1]) if 'page=' in url else 1;return fixture(p,str(100+p)),url
        rows,status=collect(TARGET,TODAY,40,0,1,fetch,lambda:TODAY)
        self.assertEqual(len(rows),2)
        self.assertEqual(status[1],'확인 범위 완료')
        with TemporaryDirectory() as tmp:
            xlsx,txt,log=save([(rows,status)],Path(tmp),'test')
            book=load_workbook(xlsx)
            self.assertEqual(book['전체'].max_row,3)
            self.assertEqual(book['전체']['G2'].hyperlink.target,'https://www.suto.co.kr/cpevent/101')
            self.assertTrue(txt.exists())
    def test_repeated_page(self):
        def fetch(url, timeout):
            p=int(url.split('page=')[-1]) if 'page=' in url else 1;return fixture(p),url
        rows,status=collect(TARGET,TODAY,40,0,1,fetch,lambda:TODAY)
        self.assertEqual(len(rows),1)
        self.assertEqual(status[1],'수집 중단/검증 필요')
        self.assertIn('동일한 이벤트 ID',status[-1])
    def test_failed_second(self):
        def fetch(url,timeout):
            if url.endswith('page=2'): raise TimeoutError('test')
            return fixture(),url
        rows,status=collect(TARGET,TODAY,40,0,1,fetch,lambda:TODAY)
        self.assertEqual(status[5],'2')
        self.assertEqual(len(rows),1)
    def test_no_table(self):
        with self.assertRaises(ValueError):
            parse_page('<html>login</html>',source_url(TARGET,1),TARGET,TODAY,1)
    def test_midnight(self):
        days = iter([TODAY, TARGET])
        def fetch(url, timeout):
            second = 'page=2' in url
            return fixture(2 if second else 1, '2' if second else '1',
                           '오늘' if second else '내일'), url
        rows,status=collect(TARGET,TODAY,40,0,1,fetch,lambda:next(days))
        self.assertEqual(set(rows),{'1','2'})
        self.assertEqual(status[1],'확인 범위 완료')
    def test_source_url(self):
        self.assertEqual(source_url(TARGET,1),'https://www.suto.co.kr/cpevent?isActive=1&event_date=2026-12-15&calOpt=end')
        self.assertEqual(source_url(TARGET,2),source_url(TARGET,1)+'&page=2')
    def test_zero_failed_no_excel(self):
        def failed(*args): raise RuntimeError('HTTP 403')
        rows,status=collect(TARGET,TODAY,40,0,1,failed,lambda:TODAY)
        self.assertEqual(status[1],'수집 중단/검증 필요')
        with TemporaryDirectory() as tmp:
            xlsx,txt,log=save([(rows,status)],Path(tmp),'test')
            self.assertIsNone(xlsx)
            self.assertIsNone(txt)
            self.assertIn('HTTP 403',log.read_text(encoding='utf-8-sig'))
    def test_export_same_source_id_on_different_dates(self):
        row = parse_page(fixture(), source_url(TARGET,1), TARGET,TODAY,1).rows['677287']
        other = row.copy()
        other[0] = '2026-12-16'
        other[3] = '[다른 주최사] 다른 이벤트'
        results = [
            ({'677287': row}, [TARGET.isoformat(),'확인 범위 완료',1,'1',1,'','']),
            ({'677287': other}, [other[0],'확인 범위 완료',1,'1',1,'','']),
        ]
        with TemporaryDirectory() as tmp:
            xlsx, txt, log = save(results, Path(tmp), 'collision')
            book = load_workbook(xlsx)
            self.assertEqual(book['전체'].max_row, 3)
            self.assertEqual(book['전체']['D3'].value, other[3])
            self.assertEqual(book[TARGET.isoformat()].max_row, 2)
            self.assertEqual(book[other[0]].max_row, 2)
            book.close()
            with txt.open(encoding='utf-8-sig', newline='') as f:
                records = list(csv.reader(f, delimiter='\t'))
            self.assertEqual([len(r) for r in records], [13,13,13])
            self.assertTrue(log.exists())

    def test_no_results_is_not_confirmed_empty(self):
        with TemporaryDirectory() as tmp:
            xlsx, txt, log = save([], Path(tmp), 'not_attempted')
            self.assertIsNone(xlsx)
            self.assertIsNone(txt)
            self.assertIn('미시도', log.read_text(encoding='utf-8-sig'))
            self.assertEqual(list(Path(tmp).glob('*.xlsx')), [])

    def test_explicit_empty_exports_header_only(self):
        with TemporaryDirectory() as tmp:
            status = [TARGET.isoformat(),'명시적 빈 목록 확인',0,'1',1,'','']
            xlsx, txt, log = save([({}, status)], Path(tmp), 'empty')
            book = load_workbook(xlsx)
            self.assertEqual(book['전체'].max_row, 1)
            book.close()
            with txt.open(encoding='utf-8-sig', newline='') as f:
                self.assertEqual(list(csv.reader(f, delimiter='\t')), [HEADERS])
            self.assertTrue(log.exists())

    def test_empty(self):
        html=f'<div id="calendarDays"><span class="selected-date" data-date="{TARGET}"></span></div><table><tbody id="target_tbody"><tr><td>등록된 이벤트가 없습니다.</td></tr></tbody></table>'
        rows,status=collect(TARGET,TODAY,40,0,1,lambda url,t:(html,url),lambda:TODAY)
        self.assertFalse(rows)
        self.assertEqual(status[1],'명시적 빈 목록 확인')

if __name__=='__main__': unittest.main()
