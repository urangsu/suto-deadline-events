"""Collect public Moadeuk giveaway lists for a date range."""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import re
import time
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from auto_deadline import KST, clean, node_text

MOADEUK_BASE = 'https://moadeuk.com'
MOADEUK_LIST_URL = MOADEUK_BASE + '/giveaways'


def parse_moadeuk_due(value, today):
    s = clean(value)
    if not s:
        return None
    if '오늘' in s or re.search(r'\bD-?0\b|D-DAY', s, re.I):
        return today
    if '내일' in s or re.search(r'\bD-?1\b', s, re.I):
        return today + timedelta(days=1)
    if '모레' in s or re.search(r'\bD-?2\b', s, re.I):
        return today + timedelta(days=2)
    m_d = re.search(r'\bD-(\d+)\b', s, re.I)
    if m_d:
        return today + timedelta(days=int(m_d.group(1)))
    m_full = re.search(r'(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})', s)
    if m_full:
        try:
            return date(int(m_full.group(1)), int(m_full.group(2)), int(m_full.group(3)))
        except ValueError:
            return None
    m_md = re.search(r'(\d{1,2})[.\-/](\d{1,2})', s)
    if m_md:
        month, day = int(m_md.group(1)), int(m_md.group(2))
        year = today.year
        try:
            candidate = date(year, month, day)
        except ValueError:
            return None
        # Handle year rollover (e.g. today is Dec 2026, due is Jan 2027)
        if candidate < today - timedelta(days=60):
            try:
                candidate = date(year + 1, month, day)
            except ValueError:
                return None
        return candidate
    return None


@dataclass
class MoadeukPage:
    items: list = field(default_factory=list)
    current_page: int = 1
    total_pages: int | None = None
    empty: bool = False


def parse_moadeuk_page(html, today):
    doc = BeautifulSoup(html, 'html.parser')
    section = doc.select_one('section#giveaway-results')
    if section is None:
        raise ValueError('모아득 이벤트 목록 섹션(#giveaway-results)을 찾을 수 없습니다.')

    result = MoadeukPage()
    nav = section.select_one('nav[aria-label="응모 목록 페이지"]') or section.select_one('nav')
    if nav:
        nav_text = node_text(nav)
        m_pg = re.search(r'(\d+)\s*/\s*(\d+)\s*페이지', nav_text)
        if m_pg:
            result.current_page = int(m_pg.group(1))
            result.total_pages = int(m_pg.group(2))
        active = nav.select_one('button[aria-current="page"]')
        if active and node_text(active).isdecimal():
            result.current_page = int(node_text(active))

    articles = section.select('article')
    if not articles:
        if re.search(r'이벤트가 없|결과가 없|등록된.*없', node_text(section)):
            result.empty = True
            return result
        raise ValueError('모아득 이벤트 카드(article)를 찾을 수 없습니다.')

    for art in articles:
        links = [a for a in art.select('a[href*="/giveaways/"]') if a.get('href')]
        if not links:
            continue
        title_link = next((a for a in links if node_text(a)), links[0])
        href = urljoin(MOADEUK_BASE, title_link['href'])
        slug = urlsplit(href).path.rstrip('/').split('/')[-1]
        if not slug:
            continue
        title = clean(title_link.get('title') or node_text(title_link)) or '미확인'

        host_el = art.select_one('[class*="_host"]')
        host = node_text(host_el)
        platform = f'모아득({host})' if host else '모아득'

        prize_el = art.select_one('p[class*="_prize"]')
        prize = clean((prize_el.get('title') if prize_el else '') or node_text(prize_el)) or '미확인'

        tag_el = art.select_one('[class*="_tag"]')
        kind = node_text(tag_el) or '이벤트'

        winners = ''
        due_text = ''
        meta_spans = art.select('[class*="_meta"] > span')
        for sp in meta_spans:
            txt = node_text(sp)
            if sp.select_one('.lucide-calendar-days') or '까지' in txt or re.search(r'\d{1,2}\.\d{1,2}', txt):
                due_text = txt
            elif sp.select_one('.lucide-users') or '명' in txt or '인원' in txt:
                winners = txt

        badge_el = art.select_one('[class*="_deadline"]')
        badge_text = node_text(badge_el)
        due = parse_moadeuk_due(due_text, today) or parse_moadeuk_due(badge_text, today)

        event_id = f'moadeuk:{slug}'
        row = [
            due.isoformat() if due else '',
            platform,
            kind,
            title,
            prize,
            href,
            '',
            winners,
            event_id,
        ] + [''] * 8
        result.items.append((due, event_id, row))

    return result


class MoadeukBrowserSession:
    """Drive an existing Playwright page on moadeuk.com/giveaways sorted by deadline."""

    def __init__(self, page, notify=None):
        self.page = page
        self.notify = notify or (lambda message: None)
        self._initialized = False

    def fetch_page(self, page_num, timeout):
        if not self._initialized:
            self.notify('모아득 | 목록 페이지 접속 중')
            response = self.page.goto(MOADEUK_LIST_URL, wait_until='domcontentloaded', timeout=timeout * 1000)
            if response is None:
                raise RuntimeError('모아득 페이지 응답 없음')
            if response.status >= 400:
                raise RuntimeError(f'모아득 HTTP {response.status}: 접근 실패')
            self.page.locator('section#giveaway-results article').first.wait_for(
                state='visible', timeout=timeout * 1000
            )
            sort_sel = self.page.locator('select[aria-label="응모 정렬"]').first
            if sort_sel.count() > 0:
                sort_sel.select_option('deadline')
                self.notify('모아득 | 마감 임박순 정렬 적용')
                self.page.wait_for_timeout(1200)
            self._initialized = True
            return self.page.content()

        nav = self.page.locator('nav[aria-label="응모 목록 페이지"]').first
        target_btn = nav.locator(f'button[aria-label="{page_num}페이지"]').first
        next_btn = nav.locator('button[aria-label="다음 페이지"]').first
        if target_btn.count() > 0 and target_btn.is_visible():
            target_btn.click(timeout=timeout * 1000)
        elif next_btn.count() > 0 and next_btn.is_visible() and not next_btn.is_disabled():
            next_btn.click(timeout=timeout * 1000)
        else:
            raise RuntimeError(f'모아득 {page_num}페이지 이동 버튼을 찾을 수 없습니다.')

        self.page.locator(
            f'nav[aria-label="응모 목록 페이지"] button[aria-current="page"]'
        ).filter(has_text=re.compile(rf'^\s*{page_num}\s*$')).first.wait_for(
            state='visible', timeout=timeout * 1000
        )
        self.page.wait_for_timeout(500)
        return self.page.content()


def collect_moadeuk_range(days, today, max_pages, timeout, fetch_page, pace=None, stop=None, notify=None):
    """Collect Moadeuk events matching any date in `days` (sorted ascending)."""
    stop = stop or (lambda: False)
    notify = notify or (lambda message: None)
    start_day, end_day = days[0], days[-1]
    by_day = {d: {} for d in days}
    seen_pages = set()
    total_pages = None
    notes = []
    request_failed = False
    cancelled = False
    reached_past_end = False

    page_num = 1
    while page_num <= max_pages:
        if stop():
            cancelled = True
            notes.append('사용자가 수집 중지')
            break
        if pace is not None:
            pace.wait()
        if stop():
            cancelled = True
            notes.append('사용자가 수집 중지')
            break
        try:
            notify(f'모아득 | {page_num}쪽 수집 중')
            html = fetch_page(page_num, timeout)
            parsed = parse_moadeuk_page(html, today)
            if parsed.total_pages:
                total_pages = parsed.total_pages
            seen_pages.add(page_num)

            page_dues = []
            matched_on_page = 0
            for due, event_id, row in parsed.items:
                if due is not None:
                    page_dues.append(due)
                    if start_day <= due <= end_day:
                        by_day[due][event_id] = row
                        matched_on_page += 1

            total_matched = sum(len(r) for r in by_day.values())
            notify(f"모아득 | {page_num}쪽 완료 · 누적 {total_matched}건 · 전체 {total_pages or '미확인'}쪽")

            if parsed.empty:
                reached_past_end = True
                break
            if page_dues and min(page_dues) > end_day:
                reached_past_end = True
                notify(f'모아득 | {end_day.isoformat()} 이후 마감 항목 도달 · 수집 종료')
                break
            if total_pages and page_num >= total_pages:
                reached_past_end = True
                break
            page_num += 1
        except Exception as exc:
            notes.append(f'{page_num}쪽: {type(exc).__name__}: {exc}')
            request_failed = True
            break

    complete = bool(not cancelled and not request_failed and reached_past_end)
    status_label = (
        '확인 범위 완료'
        if complete
        else ('사용자 중지' if cancelled else ('수집 중단/검증 필요' if request_failed else '부분 수집/검증 필요'))
    )
    seen_str = ', '.join(map(str, sorted(seen_pages)))
    note_str = ' / '.join(notes)
    results = []
    for d in days:
        rows = by_day[d]
        day_status = '명시적 빈 목록 확인' if (complete and not rows) else status_label
        results.append((
            rows,
            [f'{d.isoformat()} (모아득)', day_status, len(rows), seen_str, total_pages or '미확인', '', note_str],
        ))
    return results
