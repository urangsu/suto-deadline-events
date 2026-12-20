"""Plan a same-period Google Sheets refresh from two downloaded XLSX files.

Read-only: no Google API, no workbook modifications, no H:M updates. Review
expected values before applying the plan to the live date tabs.
"""
import argparse
from collections import defaultdict
from datetime import date,datetime
import json
from pathlib import Path
import re
from openpyxl import load_workbook
from auto_deadline import HEADERS
from multisource import title_parts,norm,title_key,UNKNOWN,kind_of,safe_url,detail_rank

def text(value):
    if isinstance(value,datetime): return value.date().isoformat()
    if isinstance(value,date): return value.isoformat()
    return str(value) if value is not None else ""

def key(values):
    host,title=title_parts(text(values[3]))
    if host==UNKNOWN or not title_key(title): return None
    try: day=date.fromisoformat(text(values[0]))
    except ValueError: return None
    return day.isoformat(),norm(host),title_key(title)

def cells(sheet):
    if [c.value for c in sheet[1]][:13]!=HEADERS:
        raise ValueError(f"{sheet.title}: 13열 헤더 불일치")
    for n,row in enumerate(sheet.iter_rows(min_row=2,max_col=13),2):
        values=[text(c.value) for c in row]
        for i in (5,6):
            if row[i].hyperlink: values[i]=row[i].hyperlink.target
        if not any(values): continue
        if values[0]!=sheet.title:
            raise ValueError(f"{sheet.title}!{n}: 마감일/날짜 탭 불일치")
        note=row[5].comment.text if row[5].comment else ""
        yield n,values,note

def date_tabs(book):
    return {s.title:s for s in book if re.fullmatch(r"\d{4}-\d{2}-\d{2}",s.title)}

def build_plan(existing_path,batch_path):
    existing=load_workbook(existing_path,data_only=False)
    batch=load_workbook(batch_path,data_only=False)
    try:
        old=date_tabs(existing);new=date_tabs(batch)
        plan={"updates":[],"append":[],"review":[],"rules":[
            "Apply only to named date tab after rechecking expected A:G and row identity.",
            "Never write, clear, sort or overwrite H:M.",
            "Do not delete missing records. Existing direct links are preserved.",
        ]}
        for day,sheet in new.items():
            if day not in old:
                plan["review"].append({"tab":day,"reason":"기존 날짜 탭 없음; 새 탭으로 가져오기"})
                continue
            old_index=defaultdict(list);new_index=defaultdict(list)
            for row in cells(old[day]): old_index[key(row[1])].append(row)
            for row in cells(sheet): new_index[key(row[1])].append(row)
            for identity,observed in new_index.items():
                if identity is None or len(observed)!=1 or len(old_index.get(identity,[]))>1:
                    plan["review"].append({"tab":day,"reason":"주최사/제목/마감일 1:1 불확실","rows":[r[0] for r in observed]})
                    continue
                _,incoming,note=observed[0]
                if not old_index.get(identity):
                    plan["append"].append({"tab":day,"values":incoming[:7]+[""]*6,"F_note":note})
                    continue
                row,original,_=old_index[identity][0]
                patch={}
                # Only fill missing source metadata; do not rewrite user edits.
                for i,col in ((1,"B"),(2,"C"),(4,"E")):
                    if original[i] in ("","미확인") and incoming[i] not in ("","미확인"):
                        patch[col]=incoming[i]
                old_url=safe_url(original[5]);new_url=safe_url(incoming[5])
                grade=note.startswith(("A:","B:"))
                if new_url and kind_of(new_url) not in ("","aggregate") and new_url!=old_url and (
                        not original[5] or (old_url and kind_of(old_url)=="aggregate" and grade)):
                    patch["F"]=new_url
                old_detail=safe_url(original[6]);new_detail=safe_url(incoming[6])
                if new_detail and (not original[6] or (
                        old_detail and kind_of(old_detail)=="aggregate" and
                        detail_rank(new_detail)<detail_rank(old_detail))):
                    patch["G"]=incoming[6]
                if patch:
                    item={"tab":day,"row":row,"expected_A_G":original[:7],"values":patch}
                    if "F" in patch: item["F_note"]=note
                    plan["updates"].append(item)
        return plan
    finally:
        existing.close();batch.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("existing",type=Path,help="현재 Google Sheets에서 다운로드한 XLSX")
    p.add_argument("batch",type=Path,help="새 SUTO 배치 XLSX")
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    plan=build_plan(a.existing,a.batch)
    with a.out.open("x",encoding="utf-8") as f:
        json.dump(plan,f,ensure_ascii=False,indent=2)
    print(f"갱신 {len(plan['updates'])} / 신규 {len(plan['append'])} / 검토 {len(plan['review'])}")
if __name__=="__main__": main()
