"""Pauses, stops and seeks as the speakers live them: a Cast speaker that reads as far ahead as it may."""
import tempfile
import threading
import unittest
from types import SimpleNamespace

import numpy as np

from lightshow.studio import relay as relay_mod
from lightshow.studio.loopback import Gate
from lightshow.studio.party import CastOutput, PartyEngine, PartyLibrary, PartySettings
from lightshow.studio.relay import Relay
from lightshow.studio.spotify import NowPlaying, Track

SR = 8000


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Spot:
    signed_in = True

    def __init__(self, clock):
        self.clock, self.track, self.playing, self.held, self.started = clock, None, False, 0.0, 0.0

    def play(self, track, at=0.0):
        self.track, self.started, self.playing = track, self.clock() - at, True

    def pause(self):
        if self.playing:
            self.held, self.playing = self.clock() - self.started, False
        return True

    def resume(self):
        if not self.playing:
            self.started, self.playing = self.clock() - self.held, True
        return True

    def pos(self):
        return self.clock() - self.started if self.playing else self.held

    def now_playing(self):
        return NowPlaying(self.track, max(0.0, self.pos()), self.playing, self.clock(), "Light Show Studio")

    def queue(self):
        return []


class Speaker:
    """Pulls everything the stream lets it have, plays from what it holds, a second to start."""
    name = "Everywhere"

    def __init__(self, clock):
        self.clock, self.state, self.p, self.at, self.calls = clock, "IDLE", 0.0, 0.0, []

    def play_stream(self, *a):
        self.state, self.p, self.at = "BUFFERING", 0.0, self.clock()
        self.calls.append("play")

    def pause(self):
        self.state = "PAUSED"
        self.calls.append("pause")

    def resume(self):
        self.state = "PLAYING"
        self.calls.append("resume")

    def stop(self):
        self.state = "IDLE"

    def status(self):
        return {"position": self.p, "state": self.state}

    def tick(self, dt, stream):
        while stream is not None and stream.read(4096, timeout=0):
            pass
        if stream is None or self.state not in ("PLAYING", "BUFFERING"):
            return
        have = stream.sent / SR - self.p
        if have < dt or (self.state == "BUFFERING" and self.clock() - self.at < 1.0):
            self.state = "BUFFERING"
            return
        self.state, self.p = "PLAYING", self.p + dt


class Room:
    """The party engine, a speaker and Spotify on one pretend clock. The music is numbered: what a frame says
    is where in the song it is."""

    def __init__(self, tmp):
        self.clock = Clock()
        self.relay, self.gate, self.spotify = Relay(SR, 2, 300, clock=self.clock), Gate(), Spot(self.clock)
        self.speaker = Speaker(self.clock)
        self.out = CastOutput(self.speaker, lambda i: "x")
        self.engine = PartyEngine(self.relay, self.spotify, PartyLibrary(tmp), self.out, self.gate,
                                  PartySettings(target_delay=5.0, light_live=True, capture_latency=0.0), self.clock, cache_dir=False)
        self.engine.say = lambda m: None
        self.k = 0

    def run(self, seconds, dt=0.05):
        for _ in range(round(seconds / dt)):
            self.clock.t += dt
            self.k += 1
            n = int(dt * SR)
            if self.spotify.playing:
                ms = int(max(0.0, self.spotify.pos()) * 100) % 20000
                block = np.full((n, 2), 1000 + ms, dtype=np.int16)
            else:
                block = np.zeros((n, 2), dtype=np.int16)
            if self.gate.admit(block):
                self.relay.write(block)
            self.speaker.tick(dt, self.out.stream)
            if self.k % 20 == 0:
                self.poll()

    def poll(self):
        e = self.engine
        e.poll()
        e.keep_playing()
        e.plan_levels()
        if not e.streaming and e.auto_start and e.buffered() >= e.cfg.target_delay:
            e.start_streaming()

    def error(self):
        """How far the current song's start (its show's clock) is from where the music really is."""
        return self.engine.current.start - (self.relay.capture_time - self.spotify.pos())


class PauseTests(unittest.TestCase):
    def setUp(self):
        self._time, relay_mod.time = relay_mod.time, SimpleNamespace(sleep=lambda s: None, monotonic=relay_mod.time.monotonic)
        self._wait, threading.Condition.wait = threading.Condition.wait, lambda s, timeout=None: False
        self.tmp = tempfile.TemporaryDirectory()
        self.room = Room(self.tmp.name)
        self.room.spotify.play(Track(id="a", name="A", artists=["X"], duration=200.0))

    def tearDown(self):
        relay_mod.time, threading.Condition.wait = self._time, self._wait
        self.tmp.cleanup()

    def test_a_pause_leaves_no_silence_in_the_song(self):
        """Spotify stops up to a second before it says so. A speaker had that silence already, so it stayed: the
        show ran ahead of the song for the rest of it (Whiplash!, Little Secrets, 2026-12-22)."""
        r = self.room
        r.run(30.4)                                         # (stops 0.6 s before it is next asked)
        for _ in range(2):
            r.spotify.pause()
            r.run(8.0)
            r.spotify.resume()
            r.run(20.0)
        self.assertLess(abs(r.error()), 0.12)
        quiet = [n for _, c, n in r.out.stream.segments if c < 0]
        self.assertLess(sum(quiet) / SR, 0.12)

    def test_a_quiet_moment_in_a_song_is_played(self):
        relay = Relay(SR, 2, 60, clock=self.room.clock)
        s = relay.open_stream(0.0)
        relay.write(np.full((SR, 2), 900, dtype=np.int16))
        relay.write(np.zeros((SR * 2, 2), dtype=np.int16))
        got = b"".join(iter(lambda: s.read(4096, timeout=0) or b"", b""))
        self.assertEqual(len(got) // 4, SR)                 # held back: it may be a pause...
        relay.write(np.full((SR, 2), 900, dtype=np.int16))
        got += b"".join(iter(lambda: s.read(4096, timeout=0) or b"", b""))
        self.assertEqual(len(got) // 4, SR * 4)             # ...it was the song's own: all of it, nothing added
        relay.write(np.zeros((SR * 4, 2), dtype=np.int16))
        got += b"".join(iter(lambda: s.read(4096, timeout=0) or b"", b""))
        self.assertEqual(len(got) // 4, SR * 8)             # a long silence goes on as it comes

    def test_a_pause_just_after_the_speakers_start_is_resumed(self):
        """Paused and played again within 8 s of a fresh stream, the speakers' stream stood still for good: the
        room went silent once it had played what it held."""
        r = self.room
        r.run(9.0)
        r.spotify.pause()
        r.run(3.0)
        r.spotify.resume()
        r.run(60.0)
        self.assertIsNone(r.out.stream.paused_at)
        self.assertEqual(r.speaker.state, "PLAYING")
        self.assertLess(r.engine.delay(), 12.0)

    def test_a_stopped_party_never_starts_the_speakers_again(self):
        r = self.room
        r.run(20.0)
        n = r.speaker.calls.count("play")
        r.engine.stop()
        r.poll()                                            # (the poll was waiting on Spotify as Stop was pressed)
        r.engine.start_streaming()
        self.assertFalse(r.engine.streaming)
        self.assertEqual(r.speaker.calls.count("play"), n)

    def test_a_speaker_that_missed_the_pause_is_paused_again(self):
        r = self.room
        r.run(20.0)
        pause, r.speaker.pause = r.speaker.pause, lambda: (_ for _ in ()).throw(TimeoutError("no answer"))
        r.spotify.pause()
        with self.assertRaises(TimeoutError):
            r.run(2.0)
        r.speaker.pause = pause
        r.run(8.0)
        self.assertEqual(r.speaker.state, "PAUSED")

    def test_sought_back_from_its_last_seconds_a_song_keeps_its_own_volume(self):
        r, e = self.room, self.room.engine
        e._level_for = lambda tid: (0.5 if tid == "next" else 1.0, "")
        e.queue = [{"id": "next"}]
        r.spotify.play(r.spotify.track, at=170.0)
        r.run(20.0)
        self.assertEqual(r.relay.level_at(r.relay.written + 30 * SR), 0.5)
        cur = e.current
        cur.kind = "learned"
        e._seek(cur, r.relay.capture_time - 5.0, r.relay.capture_time)
        self.assertEqual(r.relay.level_at(r.relay.written + 30 * SR), 1.0)


if __name__ == "__main__":
    unittest.main()
