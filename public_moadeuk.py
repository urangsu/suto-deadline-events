"""Read Moadeuk's public giveaway list without participation or account actions."""
from datetime import date, datetime, timedelta
import re
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser
from urllib.request import urlopen

from bs4 import BeautifulSoup

from multisource import BASE, KST, clean, make, safe_url
from public_http import public_tls_context

BASE_URL = BASE["moadeuk"]
LIST_URL = BASE_URL + "/giveaways"
DISALLOWED_PREFIXES = ("/admin", "/api/", "/auth/", "/account", "/signup/", "/board/new")


def parse_moadeuk_due(value, today):
    s = clean(value)
    if not s:
        return None
    if "오늘" in s or re.search(r"\bD-?0\b|D-DAY", s, re.I):
        return today
    if "내일" in s or re.search(r"\bD-?1\b", s, re.I):
        return today + timedelta(days=1)
    if "모레" in s or re.search(r"\bD-?2\b", s, re.I):
        return today + timedelta(days=2)
    m_d = re.search(r"\bD-(\d+)\b", s, re.I)
    if m_d:
        return today + timedelta(days=int(m_d.group(1)))
    m_full = re.search(r"(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})", s)
    if m_full:
        try:
            return date(int(m_full.group(1)), int(m_full.group(2)), int(m_full.group(3)))
        except ValueError:
            return None
    m_md = re.search(r"(\d{1,2})[.\-/](\d{1,2})", s)
    if m_md:
        month, day = int(m_md.group(1)), int(m_md.group(2))
        try:
            candidate = date(today.year, month, day)
        except ValueError:
            return None
        if candidate < today - timedelta(days=60):
            try:
                candidate = date(today.year + 1, month, day)
            except ValueError:
                return None
        return candidate
    return None


def parse_page_info(html):
    soup = BeautifulSoup(html, "html.parser")
    nav = soup.select_one('section#giveaway-results nav[aria-label="응모 목록 페이지"]') or soup.select_one("section#giveaway-results nav")
    current_page, total_pages = 1, None
    if nav:
        m_pg = re.search(r"(\d+)\s*/\s*(\d+)\s*페이지", clean(nav.get_text(" ", strip=True)))
        if m_pg:
            current_page, total_pages = int(m_pg.group(1)), int(m_pg.group(2))
        active = nav.select_one('button[aria-current="page"]')
        if active and clean(active.get_text()).isdecimal():
            current_page = int(clean(active.get_text()))
    return current_page, total_pages


def parse_cards(html, start, end, today):
    records = []
    soup = BeautifulSoup(html, "html.parser")
    section = soup.select_one("section#giveaway-results")
    if section is None:
        return []
    for art in section.select("article"):
        links = [a for a in art.select('a[href*="/giveaways/"]') if a.get("href")]
        if not links:
            continue
        title_link = next((a for a in links if clean(a.get_text(" ", strip=True))), links[0])
        detail = safe_url(title_link["href"], BASE_URL)
        if not detail.startswith(BASE_URL + "/giveaways/"):
            continue
        title = clean(title_link.get("title") or title_link.get_text(" ", strip=True))
        host_el = art.select_one('[class*="_host"]')
        host = clean(host_el.get_text(" ", strip=True)) if host_el else ""
        prize_el = art.select_one('p[class*="_prize"]')
        prize = clean((prize_el.get("title") if prize_el else "") or (prize_el.get_text(" ", strip=True) if prize_el else ""))
        tag_el = art.select_one('[class*="_tag"]')
        kind = clean(tag_el.get_text(" ", strip=True)) if tag_el else "기타"
        due_text = ""
        for sp in art.select('[class*="_meta"] > span'):
            txt = clean(sp.get_text(" ", strip=True))
            if sp.select_one(".lucide-calendar-days") or "까지" in txt or re.search(r"\d{1,2}\.\d{1,2}", txt):
                due_text = txt
        badge_el = art.select_one('[class*="_deadline"]')
        badge_text = clean(badge_el.get_text(" ", strip=True)) if badge_el else ""
        due = parse_moadeuk_due(due_text, today) or parse_moadeuk_due(badge_text, today)
        if not due or not start <= due <= end:
            continue
        platform = next((k for k in ("인스타그램", "유튜브", "블로그", "카카오", "틱톡", "페이스북", "엑스", "트위터") if k in title), "미확인")
        rec = make("moadeuk", due, host, title, kind, prize, detail, platform=platform)
        if rec:
            records.append(rec)
    return records


def collect_moadeuk(start, end, today, pace, stop, clock, notify, checkpoint, *, max_steps=40, coverage=None):
    from playwright.sync_api import sync_playwright

    def check():
        if stop() or clock() != today:
            raise RuntimeError("사용자 중지 또는 KST 날짜 변경")

    check()
    robots_url = BASE_URL + "/robots.txt"
    with urlopen(robots_url, timeout=10, context=public_tls_context()) as response:
        if response.geturl() != robots_url:
            raise RuntimeError("robots.txt 주소 변경")
        robots = RobotFileParser()
        robots.parse(response.read(65536).decode("utf-8").splitlines())
    if not robots.can_fetch("*", LIST_URL):
        raise RuntimeError("robots.txt에서 모아득 목록 자동 요청 불허")

    seen = {}
    coverage = coverage if coverage is not None else []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            context = browser.new_context(service_workers="block")

            def guard(route):
                u = urlsplit(route.request.url)
                host = (u.hostname or "").removeprefix("www.")
                if (
                    u.scheme != "https"
                    or host != "moadeuk.com"
                    or route.request.method != "GET"
                    or u.path.startswith(DISALLOWED_PREFIXES)
                ):
                    route.abort()
                else:
                    route.continue_()

            context.route("**/*", guard)
            page = context.new_page()
            page.set_default_timeout(15000)
            pace.wait()
            check()
            response = page.goto(LIST_URL, wait_until="domcontentloaded", timeout=25000)
            if not response or not response.ok:
                raise RuntimeError("모아득 목록 응답 실패")
            page.locator("section#giveaway-results article").first.wait_for(state="visible")
            sort_sel = page.locator('select[aria-label="응모 정렬"]').first
            if sort_sel.is_visible():
                sort_sel.select_option("deadline")
                notify("모아득 | 마감 임박순 정렬 적용")
                page.wait_for_timeout(1200)

            for page_num in range(1, max_steps + 1):
                check()
                html = page.content()
                _, total_pages = parse_page_info(html)
                all_on_page = parse_cards(html, date.min, date.max, today)
                selected = [r for r in all_on_page if start <= r.due <= end]
                for rec in selected:
                    seen[rec.fallback] = rec
                checkpoint(list(seen.values()))
                info = (
                    f"모아득 | {page_num}/{total_pages or '?'}쪽"
                    f" · 기간 일치 {len(selected)}건 · 누적 {len(seen)}건"
                )
                notify(info)
                page_dues = [r.due for r in all_on_page if r.due is not None]
                if page_dues and min(page_dues) > end:
                    coverage.append(info + f" | {end.isoformat()} 이후 마감 도달")
                    break
                if total_pages and page_num >= total_pages:
                    coverage.append(info + " | 마지막 페이지")
                    break
                if page_num == max_steps:
                    coverage.append(info + " | 페이지 한도 도달")
                    raise RuntimeError("모아득 페이지 한도 도달")

                nav = page.locator('section#giveaway-results nav[aria-label="응모 목록 페이지"]').first
                next_page = page_num + 1
                target_btn = nav.locator(f'button[aria-label="{next_page}페이지"]').first
                next_btn = nav.locator('button[aria-label="다음 페이지"]').first
                pace.wait()
                check()
                if target_btn.count() > 0 and target_btn.is_visible():
                    target_btn.click()
                elif next_btn.count() > 0 and next_btn.is_visible() and not next_btn.is_disabled():
                    next_btn.click()
                else:
                    coverage.append(info + " | 다음 페이지 버튼 없음")
                    break
                nav.locator('button[aria-current="page"]').filter(
                    has_text=re.compile(rf"^\s*{next_page}\s*$")
                ).first.wait_for(state="visible")
                page.wait_for_timeout(500)
        finally:
            browser.close()
    return list(seen.values())
