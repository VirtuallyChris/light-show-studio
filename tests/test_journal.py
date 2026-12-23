"""What is kept for looking into a problem afterwards: run with  .venv\\Scripts\\python -m unittest tests.test_journal -v

Nothing is played and nothing real is written to: every file goes to a folder of its own.
"""

import contextlib
import csv
import io
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from lightshow.studio import journal

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestStudioLog(unittest.TestCase):
    def test_every_line_has_its_date_and_time_once(self):
        fh = io.StringIO()
        out = journal.Stamped(fh)
        print("one", 1, file=out)
        print("two\nthree", file=out)
        print(file=out)
        lines = fh.getvalue().split("\n")
        stamp = r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d "
        self.assertRegex(lines[0], f"^{stamp}one 1$")
        self.assertRegex(lines[1], f"^{stamp}two$")
        self.assertRegex(lines[2], f"^{stamp}three$")
        self.assertEqual(lines[3], "")

    def _child(self, code, folder):
        return subprocess.Popen([sys.executable, "-c", f"import os, time\nfrom lightshow.studio import journal\n"
                                 f"import sys\nsys.stdout = sys.stderr = journal.open_log(r'{os.path.join(folder, 'studio.log')}')\n" + code], cwd=ROOT,
                                stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)

    def test_a_studio_killed_or_crashed_leaves_what_it_said(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "studio.log")
            read = lambda: open(path, encoding="utf-8").read() if os.path.exists(path) else ""
            p = self._child("print('the last thing said')\ntime.sleep(60)", d)
            end = time.monotonic() + 30
            while "last thing" not in read() and time.monotonic() < end:
                time.sleep(0.05)
            p.kill()
            p.wait()
            self.assertIn("the last thing said", read())
            self._child("import faulthandler\nfaulthandler._sigsegv()", d).wait(timeout=30)
            self.assertRegex(read(), re.compile("fatal|access violation|Segmentation", re.I))       # and where it was


class TestHowItEnded(unittest.TestCase):
    def test_the_next_start_says_when_the_last_never_closed(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(journal, "log_dir", lambda: d):
            def said(fn):
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    fn(8765)
                return out.getvalue()
            self.assertEqual(said(journal.started), "")
            self.assertIn("never closed properly", said(journal.started))      # (no closed() in between)
            self.assertIn("studio closed", said(journal.closed))
            self.assertEqual(said(journal.started), "")


class TestPartyRecord(unittest.TestCase):
    def engine(self):
        track = SimpleNamespace(label="Someone - A Song")
        cast = SimpleNamespace(state="PLAYING", reported=40.5, last_at=time.monotonic(), status=lambda: {"volume": 0.4})
        stream = SimpleNamespace(sent=50_000, relay=SimpleNamespace(sr=1000))
        out = SimpleNamespace(stream=stream, sid=3, cast=cast, position=lambda: 42.0)
        return SimpleNamespace(output=out, gate=SimpleNamespace(paused=False), clock=lambda: 101.0, delay=lambda: 12.0,
                               now=SimpleNamespace(track=track, progress=60.0, fetched_at=100.0, playing=True),
                               room_capture_time=lambda: 49.0, track_at=lambda t: SimpleNamespace(track=track, start=0.0))

    def test_a_row_a_second_on_disk_as_it_happens_and_the_oldest_parties_let_go(self):
        with tempfile.TemporaryDirectory() as d:
            for i in range(journal.KEEP_PARTIES + 5):
                open(os.path.join(d, f"party-20200101-{i:06d}.csv"), "w").close()
            on = threading.Event()
            on.set()
            t = threading.Thread(target=journal.record_party, args=(self.engine(), on.is_set, SimpleNamespace(filled=0.25)),
                                 kwargs={"every": 0.02, "folder": d})
            t.start()
            time.sleep(0.4)
            files = sorted(f for f in os.listdir(d) if f.startswith("party-"))
            self.assertEqual(len(files), journal.KEEP_PARTIES)
            with open(os.path.join(d, files[-1]), encoding="utf-8", newline="") as fh:      # (while the party is still on)
                rows = list(csv.DictReader(fh))
            on.clear()
            t.join()
        self.assertGreater(len(rows), 2)
        r = rows[0]
        self.assertEqual((r["spotify_song"], r["spotify_at"], r["room_at"], r["behind"]), ("Someone - A Song", "61.0", "49.0", "12.0"))
        self.assertEqual((r["speaker"], r["stream"], r["speaker_at"], r["reported_at"], r["in_hand"], r["cut_out"]),
                         ("PLAYING", "3", "42.0", "40.5", "8.0", "0.25"))

    def test_a_moment_with_nothing_to_say_does_not_end_the_record(self):
        with tempfile.TemporaryDirectory() as d:
            e, turns = self.engine(), iter([True, True, True, False])
            e.delay = mock.Mock(side_effect=[RuntimeError("between streams"), 5.0, 6.0])
            path = journal.record_party(e, lambda: next(turns), every=0, folder=d)
            with open(path, encoding="utf-8", newline="") as fh:
                self.assertEqual([r["behind"] for r in csv.DictReader(fh)], ["5.0", "6.0"])


if __name__ == "__main__":
    unittest.main()
