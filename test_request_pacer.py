import io
import unittest
from request_pacer import RequestPacer
from test_auto_deadline import fixture, TODAY, TARGET
from auto_deadline import collect

class PacerTests(unittest.TestCase):
    def test_default_and_bounds(self):
        p = RequestPacer(interactive=False)
        self.assertEqual(p.interval, 20)
        self.assertEqual(p.adjust('+'), 25)
        self.assertEqual(p.adjust('-'), 20)
        for _ in range(100): p.adjust('-')
        self.assertEqual(p.interval, 5)
        for _ in range(100): p.adjust('+')
        self.assertEqual(p.interval, 120)
    def test_wait_all_requests_across_collect_calls(self):
        events = []
        p = RequestPacer(interactive=False, sleep=lambda t: events.append(('wait', t)), stream=io.StringIO())
        def fetch(url, timeout):
            n = int(url.split('page=')[-1]) if 'page=' in url else 1; events.append(('fetch', n))
            return fixture(n,str(100+n)), url
        for _ in range(2):
            collect(TARGET,TODAY,40,0,1,fetch,lambda:TODAY,pace=p)
        self.assertEqual(events,[('fetch',1),('wait',20),('fetch',2),('wait',20),('fetch',1),('wait',20),('fetch',2)])
    def test_adjusted_interval_used(self):
        waits=[]
        p=RequestPacer(interactive=False,sleep=waits.append,stream=io.StringIO())
        p.wait(); p.adjust('+'); p.wait(); p.adjust('-'); p.adjust('-'); p.wait()
        self.assertEqual(waits,[25,15])

if __name__ == '__main__': unittest.main()
