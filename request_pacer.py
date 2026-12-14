"""Single request interval controller for macOS terminals and batch runs."""
import math
import os
import select
import sys
import time

DEFAULT_INTERVAL = 20
MIN_INTERVAL = 5
MAX_INTERVAL = 120
STEP = 5


class RequestPacer:
    def __init__(self, interval=DEFAULT_INTERVAL, *, interactive=None,
                 clock=time.monotonic, sleep=time.sleep, stream=None):
        self.interval = interval
        self.clock = clock
        self.sleep = sleep
        self.stream = stream if stream is not None else sys.stdout
        self.interactive = (os.name == 'posix' and sys.stdin.isatty() and
                            self.stream.isatty()) if interactive is None else interactive
        self.started = False

    def adjust(self, key):
        if key in ('+', '='):
            self.interval = min(MAX_INTERVAL, self.interval + STEP)
        elif key == '-':
            self.interval = max(MIN_INTERVAL, self.interval - STEP)
        return self.interval

    def wait(self):
        # First request is immediate. Every subsequent request waits from this
        # call, which follows the previous response and parsing (even across dates).
        if not self.started:
            self.started = True
            return
        if not self.interactive:
            print(f'다음 요청까지 {self.interval:g}초 대기', file=self.stream, flush=True)
            self.sleep(self.interval)
            return
        import termios
        import tty
        fd = sys.stdin.fileno()
        previous = termios.tcgetattr(fd)
        start = self.clock()
        try:
            tty.setcbreak(fd)
            while True:
                remaining = self.interval - (self.clock() - start)
                if remaining <= 0:
                    break
                print(f'\r\033[2K다음 요청까지 {math.ceil(remaining):3d}초 | 간격 {self.interval:g}초 | +/- 5초 조절',
                      end='', file=self.stream, flush=True)
                ready, _, _ = select.select([fd], [], [], min(remaining, 0.25))
                if ready:
                    key = os.read(fd, 1)
                    if not key:
                        self.sleep(max(0, self.interval - (self.clock() - start)))
                        break
                    self.adjust(key.decode('ascii', errors='ignore'))
        finally:
            termios.tcsetattr(fd, termios.TCSANOW, previous)
            print('\r\033[2K', end='', file=self.stream, flush=True)
