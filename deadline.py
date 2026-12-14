from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import re
from urllib.parse import urlsplit, parse_qs
from bs4 import BeautifulSoup
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

ROOT = Path(__file__).resolve().parent
HEADER = ['마감일','응모처','형태','이벤트명','경품','상세 링크']

def clean(s):
    return ' '.join(s.split())

def read_page(path):
    doc = BeautifulSoup(path.read_bytes(), 'html.parser', from_encoding='utf-8')
    selected = doc.select_one('#calendarDays .selected-date[data-date]')
    table = doc.select_one('#target_tbody') or doc.select_one('#bo_list table')
    if not selected or not table:
        return None
    day = selected['data-date']
    pages = set()
    current = None
    for a in doc.select('a[href]'):
        query = parse_qs(urlsplit(a['href']).query)
        if query.get('event_date') != [day] or query.get('calOpt') != ['end']:
            continue
        n = query.get('page',[''])[0]
        if n.isdecimal() and 0 < int(n) < 10000:
            pages.add(int(n))
    active = doc.select_one('.pg_current, [aria-current="page"]')
    match = re.search(r'\d+',active.get_text()) if active else None
    if match:
        current = int(match[0])
    saved = re.search(rb'saved from url=\(\d+\)(https?://[^\s]+)',path.read_bytes()[:2048])
    verified = False
    if saved:
        query = parse_qs(urlsplit(saved[1].decode()).query)
        if query.get('event_date') != [day] or query.get('calOpt') != ['end']:
            return None
        current = int(query.get('page',['1'])[0])
        verified = True
    rows = {}
    for tr in table.select('tr'):
        cells = tr.find_all('td',recursive=False)
        if len(cells)<5 or not cells[0].get_text(strip=True).isdigit():
            continue
        due = clean(cells[4].get_text()).replace('마감','').strip()
        if due not in (day[5:],day,day[5:].replace('-','.'),'오늘','내일','모레','D-0','D-1','D-2'):
            continue
        if not verified and due not in (day[5:],day,day[5:].replace('-','.')):
            continue
        links = cells[2].select('a[href]')
        candidates = [(a,m[1]) for a in links if (m:=re.fullmatch(r'/cpevent/(\d+)/?',urlsplit(a['href']).path)) and a.get_text(strip=True)]
        if not candidates:
            continue
        a,key = max(candidates,key=lambda pair:(pair[0].get_text(strip=True).startswith('['),len(pair[0].get_text(strip=True))))
        icon = cells[2].select_one('img[alt]')
        platform = icon['alt'] if icon else next((b.get_text(strip=True) for b in links if b!=a and b.get_text(strip=True).endswith('이벤트')),'')
        rows[key]=[day,clean(platform).removesuffix(' 이벤트') or '미확인',clean(cells[1].get_text()),clean(a.get_text()),clean(cells[3].get_text()) or '미확인','https://www.suto.co.kr/cpevent/'+key]
    return day,current,pages,rows

def export(paths,now,out):
    days = {(now.date()+timedelta(days=i)).isoformat():{} for i in range(3)}
    used = {d:set() for d in days}
    known = {d:set() for d in days}
    notes=[]
    for p in paths:
        try:
            result=read_page(p)
        except Exception as exc:
            notes.append(f'{p.name}: 읽기 오류 {type(exc).__name__}')
            continue
        if not result or result[0] not in days:
            continue
        d,n,pages,rows=result
        known[d].update(pages)
        if rows and n and 0<n<10000:
            used[d].add(n)
        else:
            notes.append(f'{p.name}: 페이지 번호 또는 행 확인 필요')
        days[d].update(rows)
    if not any(days.values()):
        raise SystemExit("읽은 이벤트가 없어 저장하지 않았습니다. 마감정리.command로 화면을 열어 주세요.")
    book=Workbook()
    book.active.title='수합 현황'
    book.active.append(['날짜','고유 이벤트','읽은 페이지','누락(확인 범위 내)'])
    allrows=[]
    for d,rows in days.items():
        last=max(known[d]|used[d],default=0)
        missing=sorted(set(range(1,last+1))-used[d])
        status=[d,str(len(rows)) if rows else '미확인',str(sorted(used[d])),str(missing) if last else '범위 미확인']
        book.active.append(status)
        notes.append(' | '.join(status))
        allrows.extend(rows.values())
    notes.append('저장본 기준입니다. 사이트의 실제 마지막 페이지 및 전체 건수는 미확인입니다.')
    for label,rows in [('전체',allrows)]+[(d,list(r.values())) for d,r in days.items()]:
        sheet=book.create_sheet(label)
        sheet.append(HEADER)
        for row in rows:
            sheet.append(row)
            for cell in sheet[sheet.max_row]:
                cell.data_type='s'
                cell.alignment=Alignment(wrap_text=True,vertical='center')
            sheet.cell(sheet.max_row,6).hyperlink=row[-1]
            sheet.cell(sheet.max_row,6).style='Hyperlink'
        sheet.auto_filter.ref=sheet.dimensions
    for sheet in book:
        sheet.freeze_panes='A2'
        for cell,width in zip(sheet[1],[17,19,21,65,39,43]):
            sheet.column_dimensions[cell.column_letter].width=width
            cell.fill=PatternFill('solid',fgColor='14665B')
            cell.font=Font(color='FFFFFF',bold=True)
    out.mkdir(parents=True,exist_ok=True)
    stem=now.strftime('마감_%Y%m%d_%H%M%S')
    (out/(stem+'.txt')).write_text('\n'.join(notes+['','\t'.join(HEADER)]+['\t'.join(r) for r in allrows]),encoding='utf-8-sig')
    if allrows:
        book.save(out/(stem+'.xlsx'))
    print(*notes,sep='\n')

if __name__=='__main__':
    folder=ROOT/'마감원본'
    folder.mkdir(exist_ok=True)
    paths=[p for p in folder.iterdir() if p.suffix.lower() in ('.htm','.html')]
    export(sorted(paths,key=lambda p:p.stat().st_mtime),datetime.now(ZoneInfo('Asia/Seoul')),ROOT/'마감결과')
