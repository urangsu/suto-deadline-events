import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from openpyxl import Workbook,load_workbook
from openpyxl.comments import Comment
from auto_deadline import HEADERS
from sheet_plan import build_plan

DAY="2026-12-18"
OLD="https://www.suto.co.kr/cpevent/1"
NEW="https://www.instagram.com/p/XYZ/"
def make(path,rows):
    b=Workbook();s=b.active;s.title=DAY;s.append(HEADERS)
    for vals,note in rows:
        s.append(vals)
        if note:s.cell(s.max_row,6).comment=Comment(note,"SUTO")
    b.save(path);b.close()

class SheetPlanTests(unittest.TestCase):
    def test_existing_user_columns_never_changed(self):
        with TemporaryDirectory() as tmp:
            a=Path(tmp)/"old.xlsx";b=Path(tmp)/"new.xlsx"
            row=[DAY,"인스타그램","댓글","[기관] 연말 댓글","미확인",OLD,"O","내 답변","O","뮤즈 답","기타A","기타B"]
            make(a,[(row,"")])
            new=[DAY,"인스타그램","댓글","[기관] 연말 댓글 이벤트","커피",NEW]+[""]*6
            other=[DAY,"설문","설문","[기관] 만족도 조사","커피","https://forms.gle/example"]+[""]*6
            make(b,[(new,"B: 공고 본문 원본 후보"),(other,"B: 공고 본문 원본 후보")])
            before=a.read_bytes();plan=build_plan(a,b)
            self.assertEqual(plan["updates"][0]["values"],{"E":"커피","F":NEW})
            self.assertEqual(len(plan["append"]),1)
            self.assertEqual(plan["append"][0]["values"][7:],[""]*6)
            self.assertEqual(a.read_bytes(),before)

if __name__=="__main__":unittest.main()
