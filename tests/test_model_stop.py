"""When the party is over the models stop, and stay stopped: a request under way never starts them again."""
import sys
import threading
import time
import unittest
from unittest import mock

from lightshow.studio import model_worker
from lightshow.studio.model_worker import ModelWorker, kill_all

# a worker that says it is ready, then answers a request only after a minute
SLOW = "import sys,time; print('{\"ready\": true}', flush=True); sys.stdin.readline(); time.sleep(60)"
DIES = "import sys; print('{\"ready\": true}', flush=True); sys.stdin.readline()"


class Worker(ModelWorker):
    hosted = False
    code = SLOW

    def __init__(self):
        self.starts = 0
        super().__init__("tests.fake", "answer", start_timeout=20, request_timeout=30)

    def available(self):
        return True

    def command(self):
        self.starts += 1
        return [sys.executable, "-c", self.code]


class TestStopped(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch.object(model_worker, "WORKERS", []), mock.patch.object(model_worker.HOST, "kill"),
                  mock.patch.object(model_worker, "note"), mock.patch.object(model_worker, "_child_log", lambda what: model_worker.subprocess.DEVNULL)):
            p.start()
            self.addCleanup(p.stop)

    def test_a_request_under_way_is_not_retried_after_the_party(self):
        w, out = Worker(), []
        t = threading.Thread(target=lambda: out.append(w._ask({"path": "x"})))
        t.start()
        for _ in range(500):
            if w.proc is not None and w.starts == 1:
                break
            time.sleep(0.02)
        time.sleep(0.5)                                               # it has the request
        kill_all()
        t.join(10)
        self.assertEqual((out, w.starts, w.proc), ([None], 1, None))   # it had started everything again
        self.assertEqual(w.last_error, model_worker.STOPPED)
        self.assertEqual(w.failed, "")                                # the next party may start it at once

    def test_a_worker_that_dies_during_the_party_is_still_started_once_more(self):
        w = Worker()
        w.code = DIES
        self.assertIsNone(w._ask({"path": "x"}))
        self.assertEqual(w.starts, 2)
        w.kill()

    def test_the_analysis_does_not_carry_on_in_the_studio_itself(self):
        from lightshow.studio import fetch_ahead
        with mock.patch.object(fetch_ahead, "ANALYSER") as a, mock.patch.object(fetch_ahead, "analyze_here") as here:
            a.available.return_value, a._ask.return_value, a.last_error = True, None, model_worker.STOPPED
            with self.assertRaises(RuntimeError):
                fetch_ahead._analyze("x.flac", "cache")
            here.assert_not_called()


class TestLoadedOnlyWhenNeeded(unittest.TestCase):
    def test_a_hidden_start_with_the_computer_loads_no_models(self):
        import inspect

        from lightshow.studio import server
        source = inspect.getsource(server.Studio.__init__)       # (a real studio is never started by a test)
        self.assertRegex(source, r"if lights and not standby:\s+self\.party\.warm_ahead\(\)")


@unittest.skipUnless(sys.platform == "win32", "Windows scheduling")
class TestPlayerFirst(unittest.TestCase):
    def test_the_players_processes_go_before_ordinary_work(self):
        import ctypes
        from ctypes import wintypes

        from lightshow.studio import priority
        p = model_worker.subprocess.Popen([getattr(sys, "_base_executable", sys.executable), "-c", "import time; time.sleep(30)"])
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        k = ctypes.WinDLL("kernel32")
        k.GetPriorityClass.argtypes = [wintypes.HANDLE]
        self.assertEqual(priority.raise_pids([p.pid, 4]), 1)            # (4: Windows' own, refused quietly)
        self.assertEqual(k.GetPriorityClass(int(p._handle)), priority.ABOVE_NORMAL)


if __name__ == "__main__":
    unittest.main()
