"""Opt-in EventsKR public read adapter. Never submits forms or follows outlinks.

Requires operator permission in addition to a readable robots.txt. A blocked,
unexpected or unavailable response stops the source, with no retry or bypass.
"""
from dataclasses import dataclass,field
from datetime import datetime
from urllib.parse import urljoin,urlsplit,parse_qs
from urllib.request import Request,build_opener,HTTPRedirectHandler,HTTPSHandler
from public_http import public_tls_context
from urllib.robotparser import RobotFileParser
from urllib.error import HTTPError
import time
import re

from bs4 import BeautifulSoup
from multisource import import_html, canonical, merge_records, KST

BASE="https://events.kr"
START=BASE+"/?filter=deadline_soon"
AGENT="SUTO-PublicReader/1.0"
MAX_BYTES=4*1024*1024

def permitted_path(url):
    u=urlsplit(url)
    if u.scheme!="https" or u.hostname!="events.kr" or u.port not in (None,443) or u.username or u.password:
        return False
    if u.path in ("","/","/index.php","/robots.txt"):
        return True
    return u.path=="/event.php" and len(parse_qs(u.query).get("id",[]))==1 and bool(re.fullmatch(r"\d+",parse_qs(u.query)["id"][0]))

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise HTTPError(req.full_url, code, "리다이렉트 중단: "+str(newurl), headers, fp)

class PublicReader:
    def __init__(self,pace,stop,timeout):
        self.pace=pace
        self.stop=stop
        self.timeout=min(timeout,30)
        self.opener=build_opener(NoRedirect,HTTPSHandler(context=public_tls_context()))
        self.robots=None
        self.delay=0
        self.last=None

    def get(self,url,robots=False):
        if not permitted_path(url):
            raise ValueError("허용된 공개 GET 경로가 아님")
        if self.stop():
            raise InterruptedError("사용자 중지")
        if not robots and (self.robots is None or not self.robots.can_fetch(AGENT,url)):
            raise PermissionError("robots.txt 허용 경로 아님")
        self.pace.wait()
        while self.last is not None and time.monotonic()-self.last<self.delay:
            if self.stop(): raise InterruptedError("사용자 중지")
            time.sleep(min(0.2,self.delay-(time.monotonic()-self.last)))
        if self.stop(): raise InterruptedError("사용자 중지")
        self.last=time.monotonic()
        with self.opener.open(Request(url,headers={"User-Agent":AGENT,"Accept":"text/plain" if robots else "text/html"}),timeout=self.timeout) as response:
            if response.status!=200 or response.geturl()!=url:
                raise ValueError("정상 응답/URL 불일치")
            raw=response.read(MAX_BYTES+1)
            if len(raw)>MAX_BYTES: raise ValueError("응답 크기 한도 초과")
            return raw.decode(response.headers.get_content_charset() or "utf-8",errors="replace")

    def initialize(self):
        raw=self.get(BASE+"/robots.txt",robots=True)
        if "<html" in raw.lower() or not re.search(r"(?im)^\s*user-agent\s*:",raw):
            raise PermissionError("robots.txt 내용 확인 불가")
        parser=RobotFileParser(BASE+"/robots.txt")
        parser.parse(raw.splitlines())
        if not parser.can_fetch(AGENT,START):
            raise PermissionError("robots.txt 목록 접근 불허")
        self.robots=parser
        self.delay=max(parser.crawl_delay(AGENT) or 0,parser.crawl_delay("*") or 0)
        rate=parser.request_rate(AGENT) or parser.request_rate("*")
        if rate and rate.requests:
            self.delay=max(self.delay,rate.seconds/rate.requests)

@dataclass
class PublicResult:
    records:list=field(default_factory=list)
    pages:int=0
    details:int=0
    note:str=""
    complete:bool=False

def next_page(soup,current):
    current_q=parse_qs(urlsplit(current).query)
    current_n=int(current_q.get("page",["1"])[0])
    found=[]
    for a in soup.select("a[href]"):
        text=a.get_text(" ",strip=True)
        if text not in ("다음","Next","›",">",str(current_n+1)): continue
        url=urljoin(current,a["href"])
        if not permitted_path(url): continue
        q=parse_qs(urlsplit(url).query)
        if q.get("filter")!=["deadline_soon"] or q.get("page")!=[str(current_n+1)]: continue
        found.append(url)
    return next(iter(dict.fromkeys(found)),None)

def collect_eventskr(start,end,captured,pace,stop,notify,*,max_pages=40,max_details=200,timeout=30,reader=None,checkpoint=None,clock=None):
    """Read pages and selected-date public detail URLs only after opt-in.

    A normal end is based on observed pagination; coverage remains conservative.
    """
    result=PublicResult()
    clock=clock or (lambda:datetime.now(KST).date())
    reader=reader or PublicReader(pace,stop,timeout)
    visited=set()
    detail_seen=set()
    signatures=set()
    skipped=[]
    current=START
    try:
        reader.initialize()
        while current:
            if stop(): raise InterruptedError("사용자 중지")
            if result.pages>=max_pages: raise ValueError("목록 페이지 한도 도달")
            if current in visited: raise ValueError("동일 목록 URL 반복")
            visited.add(current)
            notify(f"이벤트코리아 | 목록 {result.pages+1}쪽 수집 중")
            html=reader.get(current)
            soup=BeautifulSoup(html,"html.parser")
            if not soup.select("tr.event-list-row"):
                raise ValueError("공개 이벤트 목록 구조 미확인")
            items=import_html(html,current,clock())
            missing = len(soup.select("tr.event-list-row")) - len(items)
            if missing:
                note = f"{result.pages+1}쪽 목록 {missing}건 해석 불가"
                notify("이벤트코리아 | "+note)
                skipped.append(note)
            if not items: raise ValueError("목록 마감일 파싱 실패")
            signature=frozenset((r.key,canonical(r.fallback) if r.fallback else "") for r in items)
            if signature in signatures: raise ValueError("동일 목록 데이터 반복")
            signatures.add(signature)
            result.pages+=1
            chosen=[r for r in items if start<=r.due<=end and r.kind!="세미나"]
            # Persist list rows before individual detail requests.
            result.records.extend(chosen)
            if checkpoint: checkpoint(result.records)
            for row in chosen:
                if stop(): raise InterruptedError("사용자 중지")
                url=row.fallback
                if not url or not permitted_path(url) or urlsplit(url).path!="/event.php" or url in detail_seen:
                    continue
                if result.details>=max_details: raise ValueError("상세 요청 한도 도달")
                detail_seen.add(url)
                detail=import_html(reader.get(url),url,clock())
                result.details+=1
                # Detail must correspond to the same title/organizer/date.
                matched=[r for r in detail if r.key==row.key]
                if len(matched)==1:
                    result.records.append(matched[0])
                else:
                    row.review.append("상세 본문 자연키 일치 미확인")
                if checkpoint: checkpoint(result.records)
            notify(f"이벤트코리아 | {result.pages}쪽 · 상세 {result.details}건 · 후보 {len(result.records)}건")
            following=next_page(soup,current)
            if not following:
                # Do not equate missing/changed pagination controls with complete coverage.
                result.note="다음 페이지 미확인; 전체 범위 단정 불가"
                break
            current=following
        if not result.note: result.note="선택 범위 수집; 전체 범위 검증 필요"
    except Exception as exc:
        result.note=f"{type(exc).__name__}: {exc}"
    if skipped:
        result.note += ' / ' + ' / '.join(skipped)
    result.records=merge_records(result.records)
    return result
