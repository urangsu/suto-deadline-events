#!/usr/bin/env python3
"""Collect public Suto deadline lists, preserving explicit coverage and failures."""
import argparse
from collections import Counter
import csv
import re
import sys
import time
import tempfile
import os
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlsplit, parse_qs
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from request_pacer import RequestPacer, DEFAULT_INTERVAL, MIN_INTERVAL, MAX_INTERVAL

BASE = 'https://www.suto.co.kr'
KST = ZoneInfo('Asia/Seoul')
ROOT = Path(__file__).resolve().parent
HEADERS = ['마감일', '응모처', '형태', '이벤트명', '경품', '이벤트 링크', '상세 링크', '다츠 제출', '다츠', '뮤즈 제출', '뮤즈', '기타1', '기타2']
# Keep v3.4 collector row layout unchanged; only project it at export.
EXPORT_COLUMNS = (0, 1, 2, 3, 4, 5, 9, 10, 11, 12, 15, 16)


def export_row(row):
    if len(row) != 17:
        raise ValueError('v3.4 내부 행 형식(17열) 불일치')
    from multisource import display_title, kind_of, safe_url, title_parts
    values = [row[i] for i in EXPORT_COLUMNS]
    values[3] = display_title(*title_parts(values[3]))
    url = safe_url(values[5])
    detail = getattr(row, 'detail', '') or (url if kind_of(url)=='aggregate' else '')
    values[5] = url if url and kind_of(url) not in ('', 'aggregate') else ''
    return values[:6] + [detail] + values[6:]


def clean(value):
    return ' '.join((value or '').split())


def node_text(node):
    return clean(node.get_text(' ', strip=True)) if node else ''


def source_url(day, page):
    params = dict(isActive=1, event_date=day.isoformat(), calOpt='end')
    if page != 1:
        params['page'] = page
    return BASE + '/cpevent?' + urlencode(params)


def source_params(href, base=BASE + '/cpevent'):
    url = urlsplit(urljoin(base, href))
    if url.scheme != 'https' or url.hostname not in ('www.suto.co.kr', 'suto.co.kr'):
        return {}
    if url.path.rstrip('/') not in ('/cpevent', '/bbs/board.php'):
        return {}
    return parse_qs(url.query)


def valid_filter(params, day):
    return params.get('event_date') == [day.isoformat()] and params.get('calOpt') == ['end']


def page_number(params):
    value = params.get('page', ['1'])[0]
    return int(value) if re.fullmatch(r'[1-9][0-9]{0,3}', value) else None


def parse_due(value, today, target):
    s = re.sub(r'\s|마감', '', value)
    relative = {'오늘': 0, '내일': 1, '모레': 2, 'D-0': 0, 'D-1': 1, 'D-2': 2, 'D-DAY': 0}
    if s in relative:
        return today + timedelta(days=relative[s])
    s = s.replace('.', '-').replace('/', '-').rstrip('-')
    if re.fullmatch(r'\d{1,2}-\d{1,2}', s):
        m, d = map(int, s.split('-'))
        try:
            return date(target.year, m, d)
        except ValueError:
            return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


@dataclass
class Page:
    rows: dict = field(default_factory=dict)
    links: set = field(default_factory=set)
    last: int | None = None
    errors: list = field(default_factory=list)
    actual_ids: set = field(default_factory=set)
    empty: bool = False


def parse_page(html, final_url, target, today, requested):
    params = source_params(final_url)
    if not valid_filter(params, target) or page_number(params) != requested:
        raise ValueError('응답 URL의 마감 필터 또는 페이지 번호 불일치')
    doc = BeautifulSoup(html, 'html.parser')
    tbody = doc.select_one('#target_tbody') or doc.select_one('#bo_list table tbody')
    if tbody is None:
        raise ValueError('이벤트 테이블 없음(로그인·접근 제한·구조 변경 가능)')
    selected = doc.select_one('#calendarDays .selected-date[data-date]')
    if selected and selected.get('data-date') != target.isoformat():
        raise ValueError('선택 날짜 불일치')
    active = doc.select_one('.pg_current, [aria-current="page"]')
    active_match = re.search(r'\d+', node_text(active))
    if active_match and int(active_match[0]) != requested:
        raise ValueError('본문 페이지 번호 불일치')
    result = Page()
    for a in doc.select('a[href]'):
        p = source_params(a['href'], final_url)
        if not valid_filter(p, target):
            continue
        n = page_number(p)
        if not n:
            continue
        result.links.add(n)
        hint = ' '.join([node_text(a), a.get('title', ''), a.get('aria-label', ''), ' '.join(a.get('class', []))])
        if re.search(r'맨\s*끝|마지막|pg_end|\blast\b', hint, re.I):
            result.last = max(result.last or 0, n)
    if not selected and not result.links:
        raise ValueError('본문의 날짜 필터를 독립적으로 확인할 수 없음')
    for tr in tbody.find_all('tr', recursive=False):
        cells = tr.find_all('td', recursive=False)
        if len(cells) == 1:
            if re.search(r'게시물이 없|이벤트가 없|자료가 없|등록된.*없|검색 결과가 없', node_text(cells[0])):
                result.empty = True
            continue
        if 'recommend_notice' in tr.get('class', []) or not cells:
            continue
        number = node_text(cells[0])
        if not number.isdecimal():
            continue
        if len(cells) != 7:
            result.errors.append(f'번호 {number}: 셀 {len(cells)}개')
            continue
        marker = cells[0].select_one('.saveStatus[data-wr_id]')
        event_id = marker.get('data-wr_id', '') if marker else ''
        if not re.fullmatch(r'[0-9]+', event_id):
            result.errors.append(f'번호 {number}: 고유 ID 없음')
            continue
        result.actual_ids.add(event_id)
        due = node_text(cells[4])
        if parse_due(due, today, target) != target:
            result.errors.append(f'{event_id}: 마감일 불일치({due})')
            continue
        subject = cells[2]
        candidates = []
        for a in subject.select('a[href]'):
            u = urlsplit(urljoin(BASE, a['href']))
            if u.scheme == 'https' and u.hostname in ('www.suto.co.kr', 'suto.co.kr') and u.path.rstrip('/') == '/cpevent/' + event_id and node_text(a):
                candidates.append(a)
        if not candidates:
            result.errors.append(f'{event_id}: 상세 링크 없음 또는 ID 불일치')
            continue
        title = max(candidates, key=lambda a: (node_text(a).startswith('['), len(node_text(a))))
        icon = subject.select_one('img.site_icon, img.st-pf-ico')
        platform = clean((icon.get('alt') or icon.get('title')) if icon else '')
        platform = re.sub(r'\s*이벤트$', '', platform).strip() or '미확인'
        gifts = cells[3].select('[id="event_tag_org"] a.event_tag_key')
        if not gifts:
            gifts = cells[3].select('a.event_tag_key')
            # Fallback is not guaranteed to contain every prize.
            if gifts:
                result.errors.append(f'{event_id}: 경품 원본 태그 없음(축약 가능)')
        prize = ', '.join(dict.fromkeys(node_text(a) for a in gifts if node_text(a))) or '미확인'
        if prize == '미확인':
            result.errors.append(f'{event_id}: 경품 미확인')
        winners = node_text(subject.select_one('.total_prize'))
        row = [target.isoformat(), platform, node_text(cells[1]), node_text(title), prize, BASE+'/cpevent/'+event_id, node_text(cells[5]), winners, event_id] + [''] * 8
        result.rows[event_id] = row
    if not result.actual_ids and not result.empty:
        raise ValueError('실제 이벤트도 명시적 빈 목록 표시도 없음')
    if result.empty and result.actual_ids:
        raise ValueError('빈 목록 표시와 실제 이벤트가 동시에 발견됨')
    return result


def collect(target, today, max_pages, interval, timeout, fetcher, clock=lambda: datetime.now(KST).date(), pace=None, stop=None, notify=None, checkpoint=None):
    stop = stop or (lambda: False)
    pending = {1}
    attempted, seen, rows, signatures = set(), set(), {}, set()
    notes = []
    last = None
    request_failed = False
    confirmed_empty = False
    cancelled = False
    while pending - attempted:
        if stop():
            cancelled = True
            notes.append('사용자가 수집 중지')
            break
        n = min(pending - attempted)
        if n > max_pages:
            notes.append(f'수집 한도({max_pages}쪽) 초과: {n}쪽 이상 미확인')
            break
        if pace is not None:
            pace.wait()
        elif attempted:
            time.sleep(interval)
        if stop():
            cancelled = True
            notes.append('사용자가 수집 중지')
            break
        attempted.add(n)
        try:
            if notify is not None:
                notify(f"{target.isoformat()} | {n}쪽 수집 중")
            elif pace is not None:
                print(f"{target.isoformat()} | {n}쪽 수집 중", flush=True)
            html, final = fetcher(source_url(target, n), timeout)
            # Freeze requested dates, not the meaning of relative labels.
            p = parse_page(html, final, target, clock(), n)
            sig = frozenset(p.actual_ids)
            if sig and sig in signatures:
                raise ValueError('다른 페이지와 동일한 이벤트 ID 집합')
            if sig:
                signatures.add(sig)
            if p.empty and n == 1:
                confirmed_empty = True
                last = 1 if not p.links - {1} else p.last
            elif p.empty:
                raise ValueError('후속 페이지가 빈 목록: 페이지 범위 변동 가능')
            if p.last:
                if last is not None and p.last != last:
                    notes.append(f'{n}쪽: 마지막 페이지 변경({last} → {p.last})')
                last = max(last or 0, p.last)
            pending.update(p.links)
            if last:
                pending.update(range(1, last+1))
            duplicate = set(rows) & set(p.rows)
            if duplicate:
                notes.append(f'{n}쪽: 페이지 간 중복 ID {len(duplicate)}건(목록 변동 가능)')
            rows.update(p.rows)
            if checkpoint is not None:
                checkpoint(target, n, p.rows)
            if p.errors:
                notes.extend(f'{n}쪽: {err}' for err in p.errors)
            else:
                seen.add(n)
            if notify is not None:
                notify(f"{target.isoformat()} | {n}쪽 완료 · 누적 {len(rows)}건 · 마지막 {last or '미확인'}쪽")
        except Exception as exc:
            notes.append(f'{n}쪽: {type(exc).__name__}: {exc}')
            request_failed = True
            # Do not keep requesting after transport errors or access blocks.
            break
    expected = set(range(1, (last or max(pending, default=1))+1))
    missing = sorted(expected - seen)
    complete = bool(last and not missing and not notes and not (pending - seen))
    status = '확인 범위 완료' if complete else ('사용자 중지' if cancelled else ('수집 중단/검증 필요' if request_failed else '부분 수집/검증 필요'))
    if confirmed_empty and complete:
        status = '명시적 빈 목록 확인'
    if not last:
        notes.append('마지막 페이지를 명시적으로 확인하지 못함; 전체 수집 단정 불가')
    return rows, [target.isoformat(), status, len(rows), ', '.join(map(str, sorted(seen))), last or '미확인', ', '.join(map(str, missing)), ' / '.join(notes)]


def style_sheet(sheet, widths):
    sheet.freeze_panes = 'A2'
    # No automatic filter: all events must be visible by default.
    sheet.auto_filter.ref = None
    sheet.sheet_format.defaultRowHeight = 15.75
    for cell, width in zip(sheet[1], widths):
        sheet.column_dimensions[cell.column_letter].width = width
        cell.fill = PatternFill('solid', fgColor='14665B')
        cell.font = Font(color='FFFFFF', bold=True)
    for line in sheet.iter_rows(min_row=2):
        sheet.row_dimensions[line[0].row].height = 15.75
        for cell in line:
            if isinstance(cell.value, str):
                cell.data_type = 's'
            cell.alignment = Alignment(wrap_text=False, vertical='center')


def save(results, out, stamp, *, include_overview=True):
    from multisource import detail_rank
    def with_link_counts(rows, status):
        status = list(status)
        counts = Counter(urlsplit(export_row(row)[6]).hostname or '링크 없음' for row in rows.values())
        if rows:
            direct = sum(bool(export_row(row)[5]) for row in rows.values())
            status[-1] += f' / F열 직접 링크 {direct}/{len(rows)} ({direct/len(rows):.1%})'
        if counts:
            summary = ', '.join(f'{host} {n}건' for host,n in counts.most_common())
            status[-1] = ' / '.join(filter(None,[status[-1], 'G열 상세 링크: '+summary]))
        return rows,status
    results = [with_link_counts(rows,status) for rows,status in results]
    out.mkdir(parents=True, exist_ok=True)
    book = Workbook()
    report = book.active
    report.title = '수합 현황'
    report.append(['날짜', '상태', '고유 이벤트', '검증된 페이지', '마지막 페이지', '미검증 페이지', '비고'])
    for _, status in results:
        report.append(status)
    style_sheet(report, [16, 26, 15, 28, 18, 25, 95])
    # Export observations as-is; semantic merging belongs upstream, never to a
    # dictionary keyed by a source-specific ID. Preserve across dates/sources.
    def rank(row):
        return detail_rank(export_row(row)[6])
    days = [(status[0], sorted(rows.values(), key=rank)) for rows,status in results]
    allrows = [row for _, rows in days for row in rows]
    groups = ([('전체', allrows)] if include_overview else []) + days
    for name, rows in groups:
        sheet = book.create_sheet(name)
        sheet.append(HEADERS)
        for row in rows:
            values = export_row(row)
            sheet.append(values)
            link = sheet.cell(sheet.max_row, 6)
            note = getattr(row, 'note', '')
            if note:
                link.comment = Comment(note[:30000], 'SUTO')
            for col, label in ((6, '참여'), (7, '↗')):
                if values[col-1]:
                    cell = sheet.cell(sheet.max_row, col)
                    cell.hyperlink = values[col-1]
                    cell.value = label
                    cell.style = 'Hyperlink'
        style_sheet(sheet, [12, 10, 8, 38, 20, 6, 4, 5, 14, 5, 14, 11, 11])
    stem = '자동마감_'+stamp
    xlsx = out/(stem+'.xlsx')
    txt = out/(stem+'.txt')
    log = out/(stem+'.log')
    # Empty input is not positive evidence of a successful empty collection.
    confirmed_empty = bool(results) and all(
        status[1] == '명시적 빈 목록 확인' for _, status in results
    )
    if not (allrows or confirmed_empty):
        xlsx = txt = None
    targets = [p for p in (xlsx, txt, log) if p is not None]
    if any(p.exists() for p in targets):
        raise FileExistsError('동일 이름의 기존 산출물 보존: ' + stem)
    # Stage every file before publishing. Never overwrite a prior batch.
    with tempfile.TemporaryDirectory(prefix='.suto-', dir=out) as staging:
        stage = Path(staging)
        if xlsx is not None:
            book.save(stage/xlsx.name)
            with (stage/txt.name).open('w', encoding='utf-8-sig', newline='') as f:
                writer = csv.writer(f, delimiter='\t')
                writer.writerow(HEADERS)
                writer.writerows(export_row(row) for row in allrows)
        with (stage/log.name).open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.writer(f, delimiter='\t')
            writer.writerow(['날짜', '상태', '고유 이벤트', '검증된 페이지', '마지막 페이지', '미검증 페이지', '비고'])
            writer.writerows(status for _, status in results)
            if not results:
                writer.writerow(['', '미시도', 0, '', '미확인', '', '수집 결과 없음: 정상 빈 목록으로 판단하지 않음'])
        published = []
        try:
            for target in targets:
                # Same filesystem, atomic no-clobber publish per file.
                os.link(stage/target.name, target)
                published.append(target)
        except OSError:
            for target in published:
                target.unlink(missing_ok=True)
            raise
    book.close()
    return xlsx, txt, log


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--start', type=date.fromisoformat, help='시작 마감일 YYYY-MM-DD (기본 오늘)')
    ap.add_argument('--end', type=date.fromisoformat, help='종료 마감일 YYYY-MM-DD (기본 시작일)')
    ap.add_argument('--max-pages', type=int, default=40, help='날짜별 최대 수집 페이지')
    ap.add_argument('--interval', type=float, default=DEFAULT_INTERVAL, help='요청 간격(기본 20초, 5~120초)')
    ap.add_argument('--interval-range', nargs=2, type=float, metavar=('MIN','MAX'), help='허용된 요청의 무작위 대기 범위(초)')
    ap.add_argument('--freeticket', type=Path, help='먼저 가져올 프리티켓 MIA JSON')
    ap.add_argument('--allow-freeticket-live', action='store_true', help='허용된 프리티켓 공개 목록 우선 수집')
    ap.add_argument('--allow-moadeuk-live', action='store_true', help='허용된 모아득 공개 목록 수집 (프리티켓 다음)')
    ap.add_argument('--no-interactive', action='store_true', help='키보드 조절 없이 고정 간격 사용')
    ap.add_argument('--timeout', type=float, default=75)
    ap.add_argument('--out', type=Path, default=ROOT/'마감결과')
    ap.add_argument('--import', dest='saved', type=Path, action='append', default=[], help='저장 HTML 또는 MIA JSON (반복 지정)')
    ap.add_argument('--captured-on', type=date.fromisoformat, help='HTML 상대 마감일 기준 캡처일 YYYY-MM-DD')
    ap.add_argument('--allow-suto-live', action='store_true', help='사이트의 명시적 자동 수집 허용 확인 시에만 사용')
    ap.add_argument('--retry-from', type=Path, help='이전 SQLite를 보존하고 선택한 사이트만 재수집')
    ap.add_argument('--resume', type=Path, help='이전 작업의 SQLite 체크포인트 경로')
    ap.add_argument('--allow-eventskr-live', action='store_true', help='이벤트코리아 자동 수집 허용 확인 시만 선택 (robots.txt 검사 필수)')
    ap.add_argument('--include-overview', action='store_true', help='정적 전체 탭도 저장 (Google Sheets 작업 원장에서는 비권장)')
    args = ap.parse_args()
    if args.max_pages < 1 or args.max_pages > 200 or not MIN_INTERVAL <= args.interval <= MAX_INTERVAL or not 1 <= args.timeout <= 120:
        ap.error('max-pages 1~200, interval 5~120, timeout 1~120')
    from range_runner import run_range, validate_range
    today = datetime.now(KST).date()
    start = args.start or today
    end = args.end or (start if args.start else start + timedelta(days=2))
    if not (args.allow_suto_live or args.allow_eventskr_live or args.allow_freeticket_live or args.allow_moadeuk_live or args.saved or args.resume or args.freeticket):
        ap.error('저장 자료 --import 를 지정하세요. 자동 수집은 허용이 확인된 경우에만 선택합니다.')
    try:
        validate_range(start, end)
        pace = RequestPacer(args.interval, interactive=False if args.no_interactive else None,
                            interval_range=args.interval_range)
    except ValueError as exc:
        ap.error(str(exc))
    spacing = ' ~ '.join(map(str,args.interval_range)) if args.interval_range else f'{pace.interval:g}'
    print(f"마감일 {start} ~ {end} | 요청 간격 {spacing}초", flush=True)
    if pace.interactive:
        print('대기 중 + / - 키로 5초씩 조절', flush=True)
    outcome = run_range(start, end, args.out, pace, max_pages=args.max_pages,
                        timeout=args.timeout, notify=lambda msg: print(msg, flush=True),
                        saved_paths=args.saved, freeticket_path=args.freeticket, captured_on=args.captured_on, live_suto=args.allow_suto_live, resume_path=args.resume,retry_from=args.retry_from,
                        include_overview=args.include_overview,live_eventskr=args.allow_eventskr_live,
                        live_freeticket=args.allow_freeticket_live,
                        live_moadeuk=args.allow_moadeuk_live)
    return 0 if outcome.complete else 2


if __name__ == '__main__':
    sys.exit(main())
