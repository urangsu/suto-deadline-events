"""Inclusive date-range orchestration, GUI pacing, and honest partial exports."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Event, Lock
import math
import time
from auto_deadline import KST, collect, save
from request_pacer import DEFAULT_INTERVAL, MIN_INTERVAL, MAX_INTERVAL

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
                 clock=time.monotonic):
        self.stop = stop if stop is not None else Event()
        self.notify = notify or (lambda text: None)
        self.clock = clock
        self._interval = interval
        self._lock = Lock()
        self.started = False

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
        previous = None
        while not self.stop.is_set():
            remaining = self.interval - (self.clock() - start)
            if remaining <= 0:
                return
            seconds = math.ceil(remaining)
            state = (seconds, self.interval)
            if state != previous:
                self.notify(f'다음 페이지까지 {seconds}초 · 간격 {self.interval:g}초')
                previous = state
            self.stop.wait(min(remaining, 0.2))


@dataclass
class Outcome:
    results: list
    paths: tuple
    complete: bool
    stopped: bool


def run_range(start, end, out, pace, *, stop=None, notify=None, progress=None,
              max_pages=40, timeout=75, browser_factory=None, now=None, clock=None):
    days = dates_between(start, end)
    stop = stop or (lambda: False)
    notify = notify or (lambda message: None)
    progress = progress or (lambda finished, total, count: None)
    now = now or datetime.now(KST)
    clock = clock or (lambda: datetime.now(KST).date())
    results = []
    reason = '이전 날짜 수집 중단'
    try:
        if not stop():
            if browser_factory is None:
                from browser_fetch import BrowserFetcher
                browser_factory = lambda: BrowserFetcher(notify=notify)
            with browser_factory() as fetcher:
                for target in days:
                    if stop():
                        reason = '사용자가 수집 중지'
                        break
                    result = collect(target, now.date(), max_pages, pace.interval, timeout,
                                     fetcher=fetcher, clock=clock, pace=pace, stop=stop, notify=notify)
                    results.append(result)
                    notify(f'{target} | {result[1][1]} | {len(result[0])}건' + (f' | {result[1][-1]}' if result[1][-1] else ''))
                    progress(len(results), len(days), sum(len(r) for r, _ in results))
                    if stop() or result[1][1] == '사용자 중지':
                        reason = '사용자가 수집 중지'
                        break
                    if result[1][1] == '수집 중단/검증 필요' or clock() != now.date() or (not result[0] and result[1][1] not in SUCCESS):
                        break
        else:
            reason = '사용자가 수집 중지'
    except KeyboardInterrupt:
        reason = '사용자가 수집 중지'
        notify(reason)
    except Exception as exc:
        reason = f'Chrome 실행/수집 실패: {type(exc).__name__}: {exc}'
        notify(reason)
    for target in days[len(results):]:
        results.append(({}, [target.isoformat(), '미시도', 0, '', '미확인', '', reason]))
    stamp = f'{start:%Y%m%d}-{end:%Y%m%d}_{now:%Y%m%d_%H%M%S_%f}'
    paths = save(results, Path(out), stamp)
    for path in paths:
        if path is not None:
            notify(f'저장: {path}')
    complete = all(s[1] in SUCCESS for _, s in results)
    return Outcome(results, paths, complete, stop() or reason == '사용자가 수집 중지')
