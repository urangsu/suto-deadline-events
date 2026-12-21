"""Inclusive date-range orchestration, GUI pacing, and honest partial exports."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Event, Lock
import math
import json
import random
from urllib.parse import urlsplit
import time
from auto_deadline import KST, collect, save
from request_pacer import DEFAULT_INTERVAL, MIN_INTERVAL, MAX_INTERVAL, validate_interval_range

SUCCESS = {'확인 범위 완료', '명시적 빈 목록 확인'}


def validate_range(start, end):
    if start > end:
        raise ValueError('종료일은 시작일보다 빠를 수 없습니다.')
    if (end - start).days >= 366:
        raise ValueError('한 번에 최대 366일을 선택할 수 있습니다.')
    return (end - start).days + 1


def dates_between(start, end):
    return [start + timedelta(days=i) for i in range(validate_range(start, end))]


class GuiPacer:
    def __init__(self, interval=DEFAULT_INTERVAL, stop=None, notify=None,
                 clock=time.monotonic, interval_range=None):
        self.stop = stop if stop is not None else Event()
        self.notify = notify or (lambda text: None)
        self.clock = clock
        self._interval = interval
        self._lock = Lock()
        self.started = False
        self.bounds = validate_interval_range(*interval_range) if interval_range is not None else None

    @property
    def interval(self):
        with self._lock:
            return self._interval

    def set_interval(self, value):
        if not MIN_INTERVAL <= value <= MAX_INTERVAL:
            raise ValueError('간격은 5~120초입니다.')
        with self._lock:
            self._interval = value

    def wait(self):
        if not self.started:
            self.started = True
            return
        start = self.clock()
        delay = random.uniform(*self.bounds) if self.bounds else None
        previous = None
        while not self.stop.is_set():
            interval = self.interval if delay is None else delay
            remaining = interval - (self.clock() - start)
            if remaining <= 0:
                return
            seconds = math.ceil(remaining)
            state = (seconds, interval)
            if state != previous:
                self.notify(f'다음 페이지까지 {seconds}초 · 간격 {interval:.1f}초')
                previous = state
            self.stop.wait(min(remaining, 0.2))


@dataclass
class Outcome:
    results: list
    paths: tuple
    complete: bool
    stopped: bool


def run_range(start, end, out, pace, *, stop=None, notify=None, progress=None,
              max_pages=40, timeout=75, browser_factory=None, now=None, clock=None,
              saved_paths=(), captured_on=None, live_suto=True, resume_path=None,
              include_overview=True, live_eventskr=False, freeticket_path=None, live_freeticket=False,
              live_moadeuk=False):
    from batch_journal import BatchJournal
    from multisource import read_saved, combine_imports, import_capture
    days = dates_between(start, end)
    stop = stop or (lambda: False)
    notify = notify or (lambda message: None)
    progress = progress or (lambda finished, total, count: None)
    now = now or datetime.now(KST)
    clock = clock or (lambda: datetime.now(KST).date())
    out = Path(out)
    stamp = f'{start:%Y%m%d}-{end:%Y%m%d}_{now:%Y%m%d_%H%M%S_%f}'
    if resume_path and (live_suto or live_eventskr or live_freeticket or live_moadeuk):
        raise ValueError('복구 모드에서는 자동 요청을 실행하지 않습니다. 저장 자료만 추가하세요.')
    journal_path = Path(resume_path) if resume_path else out/'.suto-checkpoints'/(stamp+'.sqlite3')
    results = []
    records = []
    messages = []
    reason = '이전 날짜 수집 중단' if live_suto else '저장 자료 모드: 실시간 목록 미시도'
    with BatchJournal(journal_path,start,end,resume=bool(resume_path)) as journal:
        notify(f'작업 복구 파일: {journal_path}')
        if resume_path:
            records = journal.recover()
            messages.append(f'이전 체크포인트 {len(records)}건 복구 (현재 상태 미검증)')
        if live_freeticket and not stop() and clock()==now.date():
            from public_freeticket import collect_freeticket
            partial = []
            coverage = []
            def save_freeticket(items):
                partial[:] = items
                journal.record_observations('live:freeticket',items)
            try:
                collect_freeticket(start,end,now.date(),pace,stop,clock,notify,
                                   save_freeticket,max_steps=max_pages,coverage=coverage)
                msg = f'프리티켓 공개 목록: 선택 기간 {len(partial)}건'
            except Exception as exc:
                msg = f'프리티켓 부분/미확인: {len(partial)}건 · {type(exc).__name__}: {exc}'
            records.extend(partial)
            messages.extend(coverage)
            messages.append(msg)
            notify(msg)
        if live_moadeuk and not stop() and clock()==now.date():
            from public_moadeuk import collect_moadeuk
            partial_md = []
            coverage_md = []
            def save_moadeuk(items):
                partial_md[:] = items
                journal.record_observations('live:moadeuk',items)
            try:
                collect_moadeuk(start,end,now.date(),pace,stop,clock,notify,
                                save_moadeuk,max_steps=max_pages,coverage=coverage_md)
                msg = f'모아득 공개 목록: 선택 기간 {len(partial_md)}건'
            except Exception as exc:
                msg = f'모아득 부분/미확인: {len(partial_md)}건 · {type(exc).__name__}: {exc}'
            records.extend(partial_md)
            messages.extend(coverage_md)
            messages.append(msg)
            notify(msg)
        priority = Path(freeticket_path) if freeticket_path else None
        planned = dict.fromkeys(([priority] if priority else []) + [Path(p) for p in saved_paths])
        for path in planned:
            if stop():
                reason = '사용자가 수집 중지'
                break
            try:
                if path == priority:
                    doc = json.loads(path.read_text(encoding='utf-8-sig'))
                    host = urlsplit(doc.get('page', {}).get('url', '')).hostname
                    if host not in ('freeticket.co.kr', 'www.freeticket.co.kr'):
                        raise ValueError('프리티켓 캡처 URL을 확인할 수 없습니다.')
                    imported = import_capture(doc)
                else:
                    imported = read_saved(path,captured_on)
                items = [r for r in imported if start <= r.due <= end]
                journal.record_import(path,items)
                records.extend(items)
                source = '프리티켓 우선 가져오기' if path == priority else path.name
                msg = f'{source}: 파싱 {len(imported)}건 · 대상 기간 {len(items)}건 (전체 범위 미검증)'
            except Exception as exc:
                msg = f'{Path(path).name}: 가져오기 실패 {type(exc).__name__}: {exc}'
            messages.append(msg)
            notify(msg)
        if resume_path:
            # Use current journal contents; replacing an imported file must not
            # leave its previous version in the same batch.
            records = journal.recover()
        try:
            if not stop() and live_suto:
                if browser_factory is None:
                    from browser_fetch import BrowserFetcher
                    browser_factory = lambda: BrowserFetcher(notify=notify)
                with browser_factory() as fetcher:
                    for target in days:
                        if stop():
                            reason = '사용자가 수집 중지'
                            break
                        result = collect(target, now.date(), max_pages, pace.interval, timeout,
                                         fetcher=fetcher, clock=clock, pace=pace, stop=stop, notify=notify,
                                         checkpoint=journal.record_page)
                        results.append(result)
                        notify(f'{target} | {result[1][1]} | {len(result[0])}건' + (f' | {result[1][-1]}' if result[1][-1] else ''))
                        progress(len(results), len(days), sum(len(r) for r, _ in results))
                        if stop() or result[1][1] == '사용자 중지':
                            reason = '사용자가 수집 중지'
                            break
                        if result[1][1] == '수집 중단/검증 필요' or clock() != now.date() or (not result[0] and result[1][1] not in SUCCESS):
                            break
            elif stop():
                reason = '사용자가 수집 중지'
        except KeyboardInterrupt:
            reason = '사용자가 수집 중지'
            notify(reason)
        except Exception as exc:
            reason = f'Chrome 실행/수집 실패: {type(exc).__name__}: {exc}'
            notify(reason)
        for target in days[len(results):]:
            results.append(({}, [target.isoformat(), '미시도', 0, '', '미확인', '', reason]))
        if live_eventskr and not stop() and clock()==now.date():
            try:
                from public_eventskr import collect_eventskr
                extra=collect_eventskr(start,end,now.date(),pace,stop,notify,
                    max_pages=max_pages,timeout=timeout,clock=clock,
                    checkpoint=lambda r:journal.record_observations('live:eventskr',r))
                records.extend(extra.records)
                msg=f'이벤트코리아 | {extra.pages}쪽 · 상세 {extra.details}건 · {len(extra.records)}건 | {extra.note}'
            except Exception as exc:
                msg=f'이벤트코리아 실패: {type(exc).__name__}: {exc}'
            messages.append(msg)
            notify(msg)
        elif live_eventskr:
            messages.append('이벤트코리아 미시도: 중지 또는 날짜 변경')
        results = combine_imports(results, records, start, end, messages)
        # A partial/unknown import is not evidence of a complete run.
        if messages and not records:
            for _,status in results:
                if status[1] in SUCCESS:
                    status[1]='부분 수집/검증 필요'
        paths = save(results, out, stamp, include_overview=include_overview)
    for path in paths:
        if path is not None:
            notify(f'저장: {path}')
    progress(sum(s[1]!='미시도' for _,s in results),len(days),sum(len(r) for r,_ in results))
    complete = all(s[1] in SUCCESS for _, s in results)
    return Outcome(results, paths, complete, stop() or reason == '사용자가 수집 중지')
