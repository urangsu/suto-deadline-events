"""Read FreeTicket's public list without participation or account actions."""
import re
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
from urllib.request import urlopen

from bs4 import BeautifulSoup

from multisource import BASE, KST, FREETICKET_DUE_RE, clean, make, safe_url
from public_http import public_tls_context

BASE_URL = BASE["freeticket"]
CARD = "#list article.deal-row[data-deal][data-ends]:not([data-ad])"


def parse_cards(html, start, end, rejected=None):
    records = []
    for card in BeautifulSoup(html, "html.parser").select(CARD):
        def reject(reason):
            if rejected is not None:
                rejected[card["data-deal"]] = (reason, card["data-ends"], clean(card.get_text(" ", strip=True))[:350])
        if card.has_attr("data-shop"):
            reject("쇼핑 카드")
            continue
        organizer = card.select_one(".organizer")
        head = card.select_one(".benefit a[href]")
        steps = card.select_one(".row-steps")
        meta = card.select_one(".row-meta")
        if not all((organizer, head, steps, meta)):
            reject("필수 요소 누락")
            continue
        try:
            instant = datetime.fromisoformat(card["data-ends"])
            if instant.tzinfo is None:
                reject("시간대 누락")
                continue
            due = (instant.astimezone(KST)-timedelta(microseconds=1)).date()
        except ValueError:
            reject("마감 시각 오류")
            continue
        label = meta.get_text(" ", strip=True)
        years = re.findall(r"(\d{4})(?:년|\.)\s*\d{1,2}(?:월|\.)", label)
        label = re.sub(r"\d{4}\.(\d{1,2})\.(\d{1,2})\.?", r"\1월 \2일", label)
        label = re.sub(r"(자정|랭킹)\s*마감", "마감", label)
        dates = [(int(m),int(d)) for m,d in FREETICKET_DUE_RE.findall(label)]
        if dates != [(due.month, due.day)] or any(int(y)!=due.year for y in years):
            reject("표시 마감일 누락 또는 불일치")
            continue
        if not start <= due <= end:
            continue
        host = clean(" ".join(organizer.find_all(string=True, recursive=False)))
        step, gift = (clean(n.get_text(" ", strip=True)) for n in (steps,head))
        detail = safe_url(head["href"], BASE_URL)
        if not (host and step and gift and detail.startswith(BASE_URL+"/deal/")):
            reject("주최사 누락" if not host else "참여 방법·경품·상세 링크 미확인")
            continue
        kind = next((k for k in ("설문","회원가입","방문","댓글","퀴즈") if k in step),"기타")
        platform = next((k for k in ("전시장","인스타그램","유튜브","홈페이지") if k in step),"미확인")
        records.append(make("freeticket",due,host,step,kind,gift,detail,platform=platform,body=str(steps)))
    return [r for r in records if r]


def collect_freeticket(start, end, today, pace, stop, clock, notify, checkpoint, *, max_steps=40, coverage=None, rejected=None):
    from playwright.sync_api import sync_playwright

    def check():
        if stop():
            raise RuntimeError("사용자 중지")

    check()
    robots_url = BASE_URL+"/robots.txt"
    with urlopen(robots_url,timeout=10,context=public_tls_context()) as response:
        if response.geturl() != robots_url:
            raise RuntimeError("robots.txt 주소 변경")
        robots = RobotFileParser()
        robots.parse(response.read(65536).decode("utf-8").splitlines())
    if not all(robots.can_fetch("*",BASE_URL+path) for path in ("/","/?view=soon")):
        raise RuntimeError("robots.txt에서 목록 자동 요청 불허")

    seen = {}
    coverage = coverage if coverage is not None else []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            context=browser.new_context(service_workers="block")
            def guard(route):
                u=urlsplit(route.request.url)
                if u.scheme!="https" or u.hostname!="freeticket.co.kr" or u.path.startswith(("/api/","/go/")) or route.request.method!="GET":
                    route.abort()
                else:
                    route.continue_()
            context.route("**/*",guard)
            page=context.new_page()
            page.set_default_timeout(10000)
            pace.wait()
            check()
            response=page.goto(BASE_URL+"/",wait_until="domcontentloaded",timeout=20000)
            if not response or not response.ok or urlsplit(page.url).hostname!="freeticket.co.kr":
                raise RuntimeError("프리티켓 목록 응답 실패")
            page.locator("#view-tabs").wait_for(state="visible")
            soon=page.locator('button[data-view="soon"]')
            if soon.is_visible():
                pace.wait()
                check()
                soon.click()
                page.wait_for_url(BASE_URL+"/?view=soon")
                page.locator('button[data-view="soon"][aria-pressed="true"]').wait_for(state="visible")
            else:
                notify("프리티켓: 마감 임박 탭 미표시, 전체 목록을 사용합니다.")
            def expand():
                view = "마감 임박" if urlsplit(page.url).query=="view=soon" else "전체"
                include_done=page.locator("#show-done")
                if include_done.is_visible() and not include_done.is_checked():
                    include_done.check()
                more=page.locator("#list-more")
                for clicks in range(max_steps+1):
                    check()
                    visible=page.locator(CARD+":visible")
                    before=visible.count()
                    html=visible.evaluate_all("(cards) => '<div id=\"list\">' + cards.map(c=>c.outerHTML).join('') + '</div>'")
                    parsed=parse_cards(html,date.min,date.max,rejected)
                    selected=[r for r in parsed if start<=r.due<=end]
                    for record in selected:
                        seen[record.fallback]=record
                    checkpoint(list(seen.values()))
                    remaining=more.is_visible()
                    info=(f"프리티켓 {view} | 더 보기 {clicks}회 | 카드 {before}개"
                          f" · 날짜/필드 미확인 {before-len(parsed)}개 · 기간 일치 {len(selected)}개")
                    notify(info)
                    if not remaining:
                        coverage.append(info+" | 더 보기 없음")
                        return
                    if clicks==max_steps:
                        coverage.append(info+" | 더 보기 남음")
                        raise RuntimeError("더 보기 한도 도달")
                    pace.wait()
                    check()
                    more.click()
                    page.wait_for_function("(x) => [...document.querySelectorAll(x[0])].filter(c=>!c.hidden && c.getClientRects().length).length > x[1] || document.querySelector('#list-more').hidden",arg=[CARD,before])
            expand()
            if urlsplit(page.url).query=="view=soon" and end>clock()+timedelta(days=2):
                pace.wait()
                check()
                page.locator('button[data-view=""]').click()
                page.wait_for_url(BASE_URL+"/")
                page.locator('button[data-view=""][aria-pressed="true"]').wait_for(state="visible")
                expand()
        finally:
            browser.close()
    return list(seen.values())
