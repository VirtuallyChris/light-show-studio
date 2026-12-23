"""The party, tested without a sound: run with  .venv\\Scripts\\python -m unittest tests.test_party -v

A fake clock, a fake Spotify, synthetic songs fed in place of the sound card and
an imaginary perfect speaker. Nothing is played, no lights are driven and the
network is never touched.
"""

import json
import os
import shutil
import struct
import tempfile
import types
import unittest
import urllib.parse
import warnings

import numpy as np

from lightshow.studio.party import PartyEngine, PartyLibrary, PartySettings, VirtualOutput, align_start, live_bands
from lightshow.studio.loopback import FileCapture, Gate
from lightshow.studio.relay import Relay, wav_stream_header
from lightshow.studio.spotify import NowPlaying, SpotifyClient, Track
from tests.synth import make_song

warnings.filterwarnings("ignore")
SR = 22050          # a low capture rate keeps the tests quick; the code is rate-agnostic


def _touch(path, data=b""):
    with open(path, "wb") as fh:
        fh.write(data)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class FakeSpotify:
    """Answers like the real client, from a script the test controls."""

    signed_in = True

    def __init__(self, clock, lag=0.0):
        self.clock, self.lag = clock, lag          # lag: how stale Spotify's answer is, as real ones are
        self.track, self.started, self.playing, self.held = None, 0.0, False, 0.0
        self.upcoming = []

    def play(self, track, at=0.0):
        self.track, self.started, self.playing, self.held = track, self.clock() - at, True, at

    def pause(self):
        if self.playing:
            self.held, self.playing = self.clock() - self.started, False
        return True

    def resume(self):
        if not self.playing:
            self.started, self.playing = self.clock() - self.held, True
        return True

    def now_playing(self):
        if self.track is None:
            return NowPlaying(None, fetched_at=self.clock())
        prog = (self.clock() - self.started) if self.playing else self.held
        return NowPlaying(self.track, max(0.0, prog - self.lag), self.playing, self.clock(), "This PC")

    def queue(self):
        return list(self.upcoming)


class Sim:
    """Steps capture, clock, engine and speaker together, half a second at a time."""

    def __init__(self, shows_dir, target=20.0, lag=0.0, **settings):
        self.clock = Clock()
        self.relay = Relay(sr=SR, channels=2, capacity_s=400, clock=self.clock)
        self.gate = Gate()
        self.spotify = FakeSpotify(self.clock, lag)
        self.out = VirtualOutput(self.clock)
        self.library = PartyLibrary(shows_dir)
        cfg = PartySettings(target_delay=target, analyse_every=14.0, events_every=99, capture_latency=0.0, **settings)
        self.engine = PartyEngine(self.relay, self.spotify, self.library, self.out, self.gate, cfg, self.clock, cache_dir=False)
        self.capture = FileCapture(self.relay, np.zeros((1, 2), dtype=np.float32), self.gate)
        self.did, self.ticks = [], 0

    def play(self, song, track, at=0.0):
        self.capture.load(song["audio"][int(at * SR):])
        self.spotify.play(track, at)

    def run(self, seconds, analyse=True, until=None):
        for _ in range(int(round(seconds / 0.5))):
            self.capture.step(0.5, silent=not self.spotify.playing)
            self.clock.t += 0.5
            self.ticks += 1
            if self.ticks % 2 == 0:
                self.engine.poll()
                if not self.engine.streaming and self.engine.auto_start and self.engine.buffered() >= self.engine.cfg.target_delay:
                    self.engine.start_streaming()
            self.out.pump()
            if analyse and self.ticks % 2 == 0:
                did = self.engine.analyse()
                if did:
                    self.did.append((self.clock.t, did))
            if until and until():
                return


def song(bpm, seed):
    s = make_song(bpm=bpm, sr=SR, seed=seed)
    return s, Track(id=f"trk{seed:04d}", name=f"Test Tune {seed}", artists=["The Synthetics"], duration=s["duration"])


# ============================================================================== relay
class TestRelay(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.relay = Relay(sr=1000, channels=2, capacity_s=10, clock=self.clock)

    def ramp(self, n, start=0):
        v = (np.arange(start, start + n) % 30000).astype(np.int16)
        return np.stack([v, v], axis=1)

    def test_stream_is_the_capture_delayed(self):
        self.relay.write(self.ramp(5000))
        s = self.relay.open_stream(2.0, pace=False)
        got = np.frombuffer(s.read(1000), dtype=np.int16).reshape(-1, 2)
        self.assertEqual(got[0, 0], 2000)
        self.assertAlmostEqual(s.capture_time_at(0.5), 2.5, places=3)

    def test_time_before_the_recording_can_be_asked_for_as_silence(self):
        self.relay.write(self.ramp(3000, start=1))
        self.assertEqual(len(self.relay.frames(-1.0, 1.0)), 1000)               # clipped, as before
        x = self.relay.frames(-1.0, 1.0, pad=True)
        self.assertEqual(len(x), 2000)
        self.assertEqual((int(x[:1000].max()), int(x[1000, 0])), (0, 1))        # silence, then the first frame

    def test_never_reads_past_the_capture_head(self):
        self.relay.write(self.ramp(1000))
        s = self.relay.open_stream(0.0, pace=False)
        self.assertEqual(len(s.read(5000, timeout=0)) // 4, 1000)
        tail = s.read(5000, timeout=0)                 # caught up: silence, not a stall
        self.assertTrue(len(tail) > 0 and not any(tail))

    def test_gap_pushes_the_room_further_behind(self):
        self.relay.write(self.ramp(6000))
        s = self.relay.open_stream(0.0, pace=False)
        s.add_gap(2.0, 1.5)
        while s.cursor < 4000:
            s.read(700, timeout=0)
        self.assertAlmostEqual(s.capture_time_at(1.0), 1.0, places=2)
        self.assertIsNone(s.capture_time_at(2.5))       # inside the inserted silence
        self.assertAlmostEqual(s.capture_time_at(4.5), 3.0, places=2)   # 1.5 s later than it would have been

    def test_wraps_around_without_losing_order(self):
        for k in range(25):
            self.relay.write(self.ramp(1000, k * 1000))
        self.assertAlmostEqual(self.relay.oldest_time, 15.0)
        x = self.relay.frames(20.0, 20.01)
        self.assertEqual(int(x[0, 0]), 20000)

    def test_trims_trailing_silence_but_not_music(self):
        self.relay.write(self.ramp(3000, 100))
        self.relay.write(np.zeros((1500, 2), dtype=np.int16))
        cut = self.relay.trim_tail_silence(max_seconds=3.0)
        self.assertGreater(cut, 1.4)
        self.assertLess(cut, 1.6)
        self.assertGreater(int(np.abs(self.relay.frames(2.9, 3.0)).max()), 0)

    def test_header_is_an_endless_pcm_wav(self):
        h = wav_stream_header(44100, 2)
        self.assertEqual(h[:4] + h[8:16], b"RIFFWAVEfmt ")
        fmt, ch, sr = struct.unpack("<HHI", h[20:28])
        self.assertEqual((fmt, ch, sr, len(h)), (1, 2, 44100, 44))


# ============================================================================ spotify
class TestSpotify(unittest.TestCase):
    def client(self, responses):
        self.calls = []

        def transport(method, url, headers, body):
            self.calls.append((method, url, headers, body))
            return responses.pop(0)

        self.store = {"client_id": "abc123"}
        return SpotifyClient(self.store, transport=transport, clock=Clock())

    def test_sign_in_uses_pkce_and_no_secret(self):
        c = self.client([(200, json.dumps({"access_token": "A", "refresh_token": "R", "expires_in": 3600}).encode())])
        q = urllib.parse.parse_qs(urllib.parse.urlparse(c.auth_url("http://127.0.0.1:8765/api/spotify/callback")).query)
        self.assertEqual(q["code_challenge_method"], ["S256"])
        self.assertNotIn("client_secret", q)
        c.finish_auth("thecode", q["state"][0], "http://127.0.0.1:8765/api/spotify/callback")
        form = urllib.parse.parse_qs(self.calls[0][3].decode())
        self.assertIn("code_verifier", form)
        self.assertNotIn("client_secret", form)
        self.assertEqual(self.store["refresh_token"], "R")

    def test_rejects_a_callback_it_did_not_start(self):
        c = self.client([])
        c.auth_url("http://127.0.0.1:8765/cb")
        with self.assertRaises(PermissionError):
            c.finish_auth("code", "not-the-state", "http://127.0.0.1:8765/cb")

    def test_reads_now_playing_and_refreshes_a_dead_token(self):
        item = {"id": "t1", "type": "track", "name": "Song", "artists": [{"name": "Band"}], "duration_ms": 200000}
        c = self.client([(200, b'{"access_token":"A1","expires_in":3600}'), (401, b"{}"),
                         (200, b'{"access_token":"A2","expires_in":3600}'),
                         (200, json.dumps({"item": item, "progress_ms": 61500, "is_playing": True, "device": {"name": "PC"}}).encode())])
        self.store["refresh_token"] = "R"
        n = c.now_playing()
        self.assertEqual((n.track.id, n.track.label, n.progress, n.playing, n.device), ("t1", "Band - Song", 61.5, True, "PC"))
        self.assertEqual(self.calls[-1][2]["Authorization"], "Bearer A2")

    def test_nothing_playing_is_not_an_error(self):
        c = self.client([(200, b'{"access_token":"A","expires_in":3600}'), (204, b"")])
        self.store["refresh_token"] = "R"
        self.assertIsNone(c.now_playing().track)

    def test_resume_on_the_studio_player_wakes_it_when_spotify_let_it_go(self):
        tok = (200, b'{"access_token":"A","expires_in":3600}')
        c = self.client([tok, (404, b'{"error":{"message":"No active device found"}}'), (204, b"")])
        self.store["refresh_token"] = "R"
        self.assertTrue(c.resume_on("dev1"))
        self.assertIn("/me/player/play?device_id=dev1", self.calls[1][1])
        self.assertTrue(self.calls[2][1].endswith("/me/player") and b"dev1" in self.calls[2][3])   # handed to it instead

    def test_reads_the_playlist_or_album_it_plays_from(self):
        tok = (200, b'{"access_token":"A","expires_in":3600}')
        player = lambda ctx, shuffle=False: (200, json.dumps({"context": ctx, "shuffle_state": shuffle}).encode())
        c = self.client([tok, player({"type": "playlist", "uri": "spotify:playlist:P1"}, True)])
        self.store["refresh_token"] = "R"
        self.assertEqual(c.context(), ("spotify:playlist:P1", True))
        c = self.client([tok, player({"type": "artist", "uri": "spotify:artist:A1"})])
        self.store["refresh_token"] = "R"
        self.assertIsNone(c.context())                                     # an artist's songs: no set order to follow
        song = lambda i: {"id": f"t{i}", "type": "track", "name": f"S{i}", "artists": [{"name": "B"}], "duration_ms": 1000, "uri": f"spotify:track:t{i}"}
        c = self.client([tok, (200, json.dumps({"items": [song(1), song(2)], "next": "more"}).encode()),
                         (200, json.dumps({"items": [song(3)], "next": None}).encode())])
        self.store["refresh_token"] = "R"
        self.assertEqual([t.id for t in c.context_tracks("spotify:album:AL")], ["t1", "t2", "t3"])
        self.assertIn("/albums/AL/tracks?limit=50&offset=50", self.calls[-1][1])


# ============================================================================ library
class TestLibrary(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        for name in ("Porter Robinson - Cheerleader (Lyrics)", "Great Good Fine Ok - Holding You", "If Youre Too Shy (Let Me Know)"):
            os.makedirs(os.path.join(self.dir, name))
            _touch(os.path.join(self.dir, name, "project.json"), b"{}")
            _touch(os.path.join(self.dir, name, "song.mp3"))
        self.lib = PartyLibrary(self.dir)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_matches_saved_shows_by_title_and_artist(self):
        m = self.lib.match_project
        self.assertEqual(m(Track("1", "Cheerleader", ["Porter Robinson"], 200)), "Porter Robinson - Cheerleader (Lyrics)")
        self.assertEqual(m(Track("2", "Holding You", ["Great Good Fine Ok"], 200)), "Great Good Fine Ok - Holding You")
        self.assertIsNone(m(Track("3", "Cheerleader", ["OMI"], 180)))          # same title, different song
        self.assertIsNone(m(Track("4", "Something Else", ["Porter Robinson"], 200)))

    def test_a_manual_link_wins_and_can_say_no(self):
        t = Track("9", "If You're Too Shy (Let Me Know)", ["The 1975"], 300)
        self.assertIsNone(self.lib.match_project(t))                           # artist is not in the folder name
        self.lib.link("9", "If Youre Too Shy (Let Me Know)")
        self.assertEqual(PartyLibrary(self.dir).match_project(t), "If Youre Too Shy (Let Me Know)")
        self.lib.link("9", "")
        self.assertIsNone(self.lib.match_project(t))

    def test_learning_keeps_numbers_not_audio(self):
        t = Track("77", "Tune", ["Band"], 60)
        self.lib.save_learned(t, {"bpm": 128.0, "beats": [0.0, 0.47], "align_bands": [[0.1, 0.2]], "sections": []})
        doc = self.lib.learned("77")
        self.assertEqual(doc["plays"], 1)
        self.assertEqual(doc["analysis"]["bpm"], 128.0)
        self.assertFalse(any(k in doc["analysis"] for k in ("audio", "samples", "pcm", "y")))
        self.assertEqual([f for f in os.listdir(self.lib.learned_dir) if not f.endswith(".json")], [])


# ============================================================================= by ear
class TestLearnedTwins(unittest.TestCase):
    """One recording under two Spotify ids (the single and the album): learned once, known under both."""

    def test_a_twin_is_found_by_artist_name_and_length_and_adopted(self):
        lib = PartyLibrary(tempfile.mkdtemp())
        lib.save_learned(Track("single1", "Set It on Fire", ["Knox Hamilton"], 206.6), {"bpm": 120.0, "problems": []}, source="youtube")
        album = Track("album2", "Set It on Fire", ["Knox Hamilton", "Someone"], 206.7)
        self.assertEqual(lib.twin_of(album), "single1")
        self.assertIsNone(lib.twin_of(Track("x3", "Set It on Fire", ["Other Band"], 206.6)))      # another artist's song
        self.assertIsNone(lib.twin_of(Track("x4", "Set It on Fire", ["Knox Hamilton"], 240.0)))   # another take
        self.assertFalse(lib.has_learned("album2"))
        self.assertEqual(lib.adopt_twin(album), "single1")
        doc = lib.learned("album2")
        self.assertEqual((doc["analysis"]["bpm"], doc["track"]["id"], doc["twin_of"]), (120.0, "album2", "single1"))
        self.assertIsNone(lib.twin_of(album))                                                      # learned now itself


class TestAlignment(unittest.TestCase):
    def test_finds_a_known_track_by_ear(self):
        s, _ = song(124.0, 3)
        mono = s["audio"].mean(axis=1)
        ref = live_bands(mono[: int(45 * SR)])
        fps = SR / 512
        true_start = 1.37                                                      # the track begins here in the capture
        live = np.concatenate([np.zeros(int(true_start * SR), dtype=np.float32), mono[: int(24 * SR)]])
        start, peak, edge = align_start(live_bands(live), ref, 0.0, fps)
        self.assertAlmostEqual(start, true_start, delta=0.03)
        self.assertGreater(peak, 0.9)
        self.assertGreater(edge, 0.01)


# ============================================================================= engine
class TestEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a, cls.ta = song(128.0, 1)
        cls.b, cls.tb = song(120.0, 2)

    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_first_listen_sees_the_drop_coming_then_learns_the_song(self):
        sim = Sim(self.dir, target=20.0)
        e = sim.engine
        sim.play(self.a, self.ta)
        first_drop = self.a["drops"][0]
        seen_at = {}

        def watch():
            t = e.current
            if t and t.analysis and "lookahead" not in seen_at:
                if any(abs(d - first_drop) < 1.0 for d in t.analysis["drops"]):
                    rc = e.room_capture_time()
                    seen_at["lookahead"] = first_drop - ((rc - t.start) if rc is not None else -e.buffered())
            return False

        sim.run(self.a["duration"] - 1, until=watch)
        self.assertTrue(e.streaming)
        self.assertAlmostEqual(e.delay(), 20.0, delta=1.0)                       # the room sits the target behind
        st = e.state()
        self.assertEqual(st["room"]["kind"], "live")
        self.assertAlmostEqual(st["room"]["position"], st["ahead"] and (sim.relay.capture_time - e.delay() - e.current.start), delta=0.2)
        self.assertIn("lookahead", seen_at, f"the first drop was never found; analysis log: {sim.did}")
        self.assertGreater(seen_at["lookahead"], 4.0)                            # known seconds before the room got there
        self.assertAlmostEqual(e.current.analysis["bpm"], 128.0, delta=1.0)

        # what the studio is sent for a first listen, part way through
        doc = e.analysis_json(e.current.key)["analysis"]
        self.assertTrue(doc["provisional"])
        self.assertEqual(len(doc["energy"]), int(self.a["duration"] * 30))
        self.assertAlmostEqual(doc["sections"][-1]["end"], self.a["duration"], places=3)
        self.assertGreater(doc["beats"][-1], self.a["duration"] - 1.0)           # the grid runs on past what was analysed
        for s0, s1 in zip(doc["sections"], doc["sections"][1:]):
            self.assertAlmostEqual(s0["end"], s1["start"], places=2)

        sim.play(self.b, self.tb)                                                # the next song follows naturally
        sim.run(30)
        self.assertEqual(sim.out.starts, 1)                                      # no flush for a natural change
        learned = sim.library.learned(self.ta.id)
        self.assertIsNotNone(learned, f"nothing was learned; analysis log: {sim.did}")
        self.assertIn("align_bands", learned["analysis"])
        self.assertLess(os.path.getsize(sim.library._learned_path(self.ta.id)), 1_500_000)
        self.assertEqual([f for f in os.listdir(sim.library.learned_dir) if not f.endswith(".json")], [])

    def test_a_copy_that_is_not_what_spotify_plays_is_dropped_and_built_live(self):
        from lightshow.studio.analysis import analyze_audio

        # learned ahead from a "copy" that is really another recording (here: the other song)
        other = analyze_audio(self.b["audio"].mean(axis=1), SR, events=False)
        PartyLibrary(self.dir).save_learned(self.ta, other, source="youtube")
        sim = Sim(self.dir, target=20.0)
        told = []
        sim.engine.on_mismatch = told.append
        sim.play(self.a, self.ta)
        sim.run(48)                                                               # searched further first (from 30 s in)
        t = sim.engine.current
        self.assertEqual(t.kind, "live")                                          # built as it plays, from Spotify's audio
        self.assertEqual([x.id for x in told], [self.ta.id])                      # the copy is not fetched again
        self.assertGreater(t.passes, 0)
        self.assertNotEqual(sim.library.learned(self.ta.id) and sim.library.learned(self.ta.id).get("source"), "youtube")

    def test_a_song_learned_ahead_is_lined_up_before_a_room_ten_seconds_behind_hears_it(self):
        from lightshow.studio.analysis import analyze_audio

        PartyLibrary(self.dir).save_learned(self.ta, analyze_audio(self.a["audio"].mean(axis=1), SR, events=False), source="youtube")
        sim = Sim(self.dir, target=10.0, lag=0.35)                                # Spotify's answers run 350 ms stale
        sim.run(3.0, analyse=False)
        true_start = sim.relay.capture_time
        sim.play(self.a, self.ta)
        sim.run(9.0)                                                              # 9 s in: the room has not heard it yet
        t = sim.engine.current
        self.assertTrue(t.aligned, f"not lined up 9 s in: match {t.align_peak}, edge {t.align_edge}")
        self.assertAlmostEqual(t.start, true_start, delta=0.04)
        sim.run(60.0)                                                             # checked again as it plays: still the same
        self.assertEqual(t.kind, "learned")
        self.assertAlmostEqual(t.start, true_start, delta=0.06)

    def test_a_song_that_stops_matching_its_copy_part_way_is_built_live_from_there(self):
        from lightshow.studio.analysis import analyze_audio

        from lightshow.studio.analysis import HOP
        from lightshow.studio.matching import match_features
        mono = self.a["audio"].mean(axis=1)
        copy = analyze_audio(mono, SR, events=False)
        copy["align_bands"] = match_features(mono, SR, HOP).tolist()               # learned from a copy: the whole song
        PartyLibrary(self.dir).save_learned(self.ta, copy, source="youtube")
        sim = Sim(self.dir, target=10.0)
        told = []
        sim.engine.on_mismatch = told.append
        sim.play(self.a, self.ta)
        sim.run(30.0)
        t = sim.engine.current
        self.assertEqual(t.kind, "learned")
        sim.capture.load(self.b["audio"])                                         # Spotify's edit goes another way from here
        sim.run(45.0)
        self.assertEqual(t.kind, "live")
        self.assertEqual([x.id for x in told], [self.ta.id])

    def test_learning_ahead_a_song_that_stops_matching_keeps_its_show(self):
        # learning ahead nothing is built as it plays (an unlearned song only glows): a mismatch used to throw
        # the show away and set the copy aside, and the song glowed all night (Panic Room)
        from lightshow.studio.analysis import HOP, analyze_audio
        from lightshow.studio.matching import match_features
        mono = self.a["audio"].mean(axis=1)
        copy = analyze_audio(mono, SR, events=False)
        copy["align_bands"] = match_features(mono, SR, HOP).tolist()
        PartyLibrary(self.dir).save_learned(self.ta, copy, source="youtube")
        sim = Sim(self.dir, target=10.0, light_live=True)
        told = []
        sim.engine.on_mismatch = told.append
        sim.play(self.a, self.ta)
        sim.run(30.0)
        t = sim.engine.current
        self.assertEqual(t.kind, "learned")
        sim.capture.load(self.b["audio"])                                         # Spotify's edit goes another way from here
        sim.run(45.0)
        self.assertEqual(t.kind, "learned")                                       # its show kept, on Spotify's clock
        self.assertEqual(told, [])                                                # the copy not set aside
        self.assertIsNotNone(sim.library.learned(self.ta.id))

    def test_a_copy_with_a_longer_intro_is_found_further_out_not_dropped(self):
        from lightshow.studio.analysis import HOP, analyze_audio
        from lightshow.studio.matching import match_features
        lead = np.zeros((int(5.0 * SR), 2), dtype=self.a["audio"].dtype)        # the copy: 5 s of intro first
        mono = np.concatenate([lead, self.a["audio"]]).mean(axis=1)
        mono[: int(5.0 * SR)] = 0.02 * np.sin(np.arange(int(5.0 * SR)) * 0.05)
        copy = analyze_audio(mono, SR, events=False)
        copy["align_bands"] = match_features(mono, SR, HOP).tolist()
        PartyLibrary(self.dir).save_learned(self.ta, copy, source="youtube")
        sim = Sim(self.dir, target=3.0)
        told = []
        sim.engine.on_mismatch = told.append
        sim.play(self.a, self.ta)
        true_start = sim.relay.capture_time
        sim.run(40.0)
        t = sim.engine.current
        self.assertEqual(told, [])
        self.assertEqual(t.kind, "learned")
        self.assertTrue(t.aligned)
        self.assertAlmostEqual(t.start, true_start - 5.0, delta=0.08)             # the copy's 0:00 is 5 s before Spotify's

    def test_a_seek_in_a_known_song_keeps_its_show_and_lines_up_again(self):
        from lightshow.studio.analysis import HOP, analyze_audio
        from lightshow.studio.matching import match_features
        mono = self.a["audio"].mean(axis=1)
        copy = analyze_audio(mono, SR, events=False)
        copy["align_bands"] = match_features(mono, SR, HOP).tolist()
        PartyLibrary(self.dir).save_learned(self.ta, copy, source="youtube")
        sim = Sim(self.dir, target=3.0)
        told = []
        sim.engine.on_mismatch = told.append
        sim.play(self.a, self.ta)
        sim.run(20.0)
        first = sim.engine.current
        self.assertTrue(first.aligned)
        sim.play(self.a, self.ta, at=60.0)                                        # seek to 1:00 on the phone
        seek_at = sim.relay.capture_time
        sim.run(16.0)
        t = sim.engine.current
        self.assertIsNot(t, first)                                                # a new stretch of the same song...
        self.assertEqual(t.kind, "learned")                                       # ...with its show, not a first listen
        self.assertEqual(told, [])
        self.assertTrue(t.aligned, f"not lined up after the seek: match {t.align_peak}")
        self.assertAlmostEqual(t.start, seek_at - 60.0, delta=0.06)               # 0:00 where it would be: 1:00 at the seek
        self.assertIs(sim.engine.track_at(seek_at - 1.0), first)                  # the room still hears the old place first

    def test_learning_ahead_a_first_listen_only_glows_and_is_not_kept(self):
        calls = []
        sim = Sim(self.dir, target=5.0, light_live=True)
        sim.engine.analyse_fn = lambda *a, **k: calls.append(1) or self.fail("no full analysis for a stopgap listen")
        sim.engine.genre_fn = lambda y, sr: self.fail("no genre model for a stopgap listen")
        sim.engine.segment_fn = lambda *a, **k: self.fail("no section model for a stopgap listen")
        sim.play(self.a, self.ta)
        sim.run(20)
        t = sim.engine.current
        doc = sim.engine.analysis_json(t.key)
        self.assertTrue(doc["light"])
        a = doc["analysis"]
        # nothing is worked out for it, not even the beat (the lights only glow: party_show.js buildLight): a plain
        # grid, so all the PC's effort goes to learning the song from its copy
        self.assertEqual(a["bpm"], 120.0)
        sim.run(self.a["duration"] - 18)
        sim.play(self.b, self.tb)                                                  # the song ends naturally
        sim.run(12)
        self.assertEqual(calls, [])                                                 # the beat only: no analysis passes at all
        self.assertIsNone(sim.library.learned(self.ta.id))                         # learned from its copy instead

    def test_a_learned_song_is_recognised_and_lined_up_by_ear(self):
        from lightshow.studio.analysis import analyze_audio

        mono = self.a["audio"].mean(axis=1)
        PartyLibrary(self.dir).save_learned(self.ta, analyze_audio(mono, SR, events=False))
        sim = Sim(self.dir, target=20.0, lag=0.35)                                # Spotify's answers run 350 ms stale
        lead_in = 3.0
        sim.run(lead_in, analyse=False)                                           # silence before the music starts
        true_start = sim.relay.capture_time
        sim.play(self.a, self.ta)
        sim.run(30)
        t = sim.engine.current
        self.assertEqual(t.kind, "learned")
        self.assertTrue(t.aligned)
        self.assertGreater(t.align_peak, 0.9)
        self.assertAlmostEqual(t.start, true_start, delta=0.04)                  # the stale clock alone would be 350 ms out
        self.assertEqual(sim.engine.analysis_json(t.key)["analysis"]["bpm"], sim.library.learned(self.ta.id)["analysis"]["bpm"])

    def test_a_locked_song_plays_its_kept_show_and_analysis(self):
        # "Make sure this song doesn't change at all": a locked song's show and the analysis it was built on
        # are served as they were kept, whatever the song's learned analysis says now; unlocked, as before.
        from lightshow.studio.analysis import analyze_audio

        mono = self.a["audio"].mean(axis=1)
        lib = PartyLibrary(self.dir)
        lib.save_learned(self.ta, analyze_audio(mono, SR, events=False))
        kept_analysis = {"bpm": 99.0, "beats": [0.5, 1.1], "sections": [], "drops": [], "duration": 30.0}
        kept_show = {"name": "kept", "lanes": [{"clips": [{"effect": "solid", "start": 0, "len": 4}]}]}
        lib.lock(self.ta.id, kept_show, kept_analysis, "kept")
        self.assertIsNone(lib.locked("someone-else"))
        sim = Sim(self.dir, target=20.0)
        sim.run(3.0, analyse=False)
        sim.play(self.a, self.ta)
        sim.run(20)
        doc = sim.engine.analysis_json(sim.engine.current.key)
        self.assertEqual(doc["locked"], kept_show)
        self.assertEqual(doc["analysis"]["bpm"], 99.0)
        os.remove(lib._locked_path(self.ta.id))                                 # unlocked: the learned show again
        doc = sim.engine.analysis_json(sim.engine.current.key)
        self.assertNotIn("locked", doc)
        self.assertEqual(doc["analysis"]["bpm"], lib.learned(self.ta.id)["analysis"]["bpm"])

    def test_a_song_already_playing_is_measured_from_its_real_start(self):
        # The party begins 15 s into a song. Everything learned must still be in the song's own time.
        sim = Sim(self.dir, target=20.0)
        e = sim.engine
        sim.play(self.a, self.ta, at=15.0)
        sim.run(self.a["duration"] - 15.0 + 2.0)
        jt = e.tracks[0]
        self.assertAlmostEqual(jt.start, -15.0, delta=0.6)
        drops = e.current.analysis["drops"] if e.current is jt else jt.analysis["drops"]
        true = [d for d in self.a["drops"] if d > 20.0]
        self.assertTrue(true)
        for d in true:                                                           # each real drop found where it is
            self.assertLess(min(abs(d - x) for x in drops), 1.0, f"drop at {d:.1f}s, found {drops}")
        self.assertIsNone(sim.library.learned(self.ta.id))                        # half a song is not kept
        doc = e.analysis_json(jt.key) if jt.analysis is not None else None
        if doc and doc.get("analysis") and doc["analysis"].get("energy"):
            self.assertEqual(max(doc["analysis"]["energy"][: int(10 * 30)]), 0.0)  # the unheard opening is silence

    def test_a_learned_song_already_playing_is_lined_up_by_ear(self):
        from lightshow.studio.analysis import analyze_audio

        PartyLibrary(self.dir).save_learned(self.ta, analyze_audio(self.a["audio"].mean(axis=1), SR, events=False))
        sim = Sim(self.dir, target=20.0, lag=0.35)
        true_start = sim.relay.capture_time - 20.0                               # it has been playing for 20 s
        sim.play(self.a, self.ta, at=20.0)
        sim.run(30)
        t = sim.engine.tracks[-1]
        self.assertEqual(t.kind, "learned")
        self.assertTrue(t.aligned)
        self.assertGreater(t.align_peak, 0.9)
        self.assertAlmostEqual(t.start, true_start, delta=0.04)

    def test_a_skip_keeps_the_delay_by_default(self):
        sim = Sim(self.dir, target=20.0)
        e = sim.engine
        sim.play(self.a, self.ta)
        sim.run(40, analyse=False)
        sim.play(self.b, self.tb)                                                # a skip, 40 s into a 75 s song
        sim.run(6, analyse=False)
        self.assertEqual((sim.out.starts, e.flushes), (1, 0))                    # nothing thrown away
        self.assertTrue(e.tracks[-2].skipped)                                    # still a skip: the song is not learned
        self.assertAlmostEqual(e.delay(), 20.0, delta=1.0)
        self.assertEqual(e.state()["room"]["id"], self.ta.id)                    # the room is still on the old song
        sim.run(16, analyse=False)
        self.assertEqual(e.state()["room"]["id"], self.tb.id)                    # and reaches the skip a delay later
        self.assertAlmostEqual(e.delay(), 20.0, delta=1.0)

    def test_a_skip_can_jump_and_the_delay_grows_back_between_songs(self):
        sim = Sim(self.dir, target=20.0, max_gap=6.0, skip_jumps=True)
        e = sim.engine
        sim.play(self.a, self.ta)
        sim.run(40, analyse=False)
        self.assertAlmostEqual(e.delay(), 20.0, delta=1.0)
        sim.play(self.b, self.tb)                                                # a skip, 40 s into a 75 s song
        sim.run(6, analyse=False)
        self.assertEqual(sim.out.starts, 2)                                      # the stream was restarted
        self.assertEqual(e.flushes, 1)
        self.assertLess(e.delay(), 5.0)
        self.assertEqual(e.state()["room"]["id"], self.tb.id)                    # the room is on the new song already
        self.assertTrue(e.tracks[-2].skipped)
        before = e.delay()
        sim.run(self.b["duration"] - 6 - 1, analyse=False)
        sim.play(self.a, self.ta)                                                # then a natural change
        sim.run(before + 6 + 8, analyse=False)
        self.assertEqual(sim.out.starts, 2)
        self.assertAlmostEqual(e.delay() - before, 6.0, delta=0.7)               # one gap's worth further behind
        self.assertIsNone(sim.library.learned(self.ta.id))                        # a skipped song is not learned

    def test_a_change_near_the_end_is_the_song_ending_and_keeps_the_delay(self):
        # a change in a song's last stretch is taken as its end
        for early, outro, expect_flush in ((8.0, 30.0, False), (20.0, 30.0, False), (8.0, 0.0, True)):
            sim = Sim(self.dir, target=20.0, outro=outro, skip_jumps=True)
            sim.play(self.a, self.ta)
            sim.run(self.a["duration"] - early, analyse=False)
            sim.play(self.b, self.tb)
            sim.run(5, analyse=False)
            self.assertEqual(sim.engine.flushes, 1 if expect_flush else 0, f"{early} s early, outro {outro}")
            self.assertEqual(sim.engine.tracks[-2].skipped, expect_flush)
            if not expect_flush:
                self.assertGreater(sim.engine.delay(), 19.0)                     # the room is still the full delay behind
                self.assertEqual(sim.engine.state()["room"]["id"], self.ta.id)   # and still on the old song's ending

    def test_pausing_on_the_phone_holds_the_buffer(self):
        sim = Sim(self.dir, target=20.0)
        e = sim.engine
        sim.play(self.a, self.ta)
        sim.run(35, analyse=False)
        before, head = e.delay(), sim.relay.capture_time
        sim.spotify.pause()
        sim.run(12, analyse=False)
        self.assertTrue(e.gate.paused)
        self.assertIsNotNone(sim.out.paused_at)                                  # the speakers stopped too
        self.assertLess(sim.relay.capture_time - head, 1.6)                      # the silence was not recorded
        sim.spotify.resume()
        sim.capture.pos = int((35.0) * SR)                                        # the music carries on from where it was
        sim.run(10, analyse=False)
        self.assertFalse(e.gate.paused)
        self.assertIsNone(sim.out.paused_at)
        self.assertAlmostEqual(e.delay(), before, delta=1.0)                      # the room is as far behind as before
        self.assertEqual(sim.out.starts, 1)

    def test_a_room_far_behind_stays_behind_and_nothing_is_skipped(self):
        """The user: "I don't want anything to skip, I'd rather it lag more and more". It used to leave out the end
        of a song to get back to the target delay, at every song change."""
        sim = Sim(self.dir, target=20.0, lag=0.25)
        sim.play(self.a, self.ta)
        sim.run(46, analyse=False)                                   # streaming at 20 s behind, settled
        e = sim.engine
        self.assertAlmostEqual(e.delay(), 20.0, delta=1.5)
        e.cfg.target_delay = 5.0                                     # 20 s is now 15 past the target
        starts = sim.out.starts
        sim.run(self.a["duration"] - 46, analyse=False)
        sim.play(self.b, self.tb)                                    # on into the next song, and well into it
        sim.run(45, analyse=False)
        self.assertEqual(sim.out.starts, starts)                     # the speakers kept their one stream
        self.assertAlmostEqual(e.delay(), 20.0, delta=1.5)           # as far behind as it was
        self.assertEqual(e.state()["room"]["id"], self.tb.id)        # and on the next song
        played = [s for s in sim.out.stream.segments if s[1] >= 0]
        for x, y in zip(played, played[1:]):
            self.assertEqual(y[1], x[1] + x[2])                      # every moment recorded was handed to the speakers

    def test_a_saved_show_is_chosen_for_its_song(self):
        name = "The Synthetics - Test Tune 1"
        os.makedirs(os.path.join(self.dir, name))
        _touch(os.path.join(self.dir, name, "project.json"), b"{}")
        _touch(os.path.join(self.dir, name, "song.mp3"))
        sim = Sim(self.dir, target=20.0, lag=0.25)
        ref = live_bands(self.a["audio"].mean(axis=1)[: int(45 * SR)])
        sim.engine._reference = lambda jt: (ref, SR / 512)                        # stands in for the saved show's own analysis
        sim.run(2.0, analyse=False)
        true_start = sim.relay.capture_time
        sim.play(self.a, self.ta)
        sim.spotify.upcoming = [self.tb]
        sim.run(28)
        sim.engine.refresh_queue()
        t = sim.engine.current
        self.assertEqual((t.kind, t.project), ("custom", name))
        self.assertAlmostEqual(t.start, true_start, delta=0.04)
        st = sim.engine.state()
        self.assertEqual(st["room"]["project"], name)
        self.assertEqual([q["kind"] for q in st["queue"]], ["live"])
        self.assertNotIn("analysis", sim.engine.analysis_json(t.key))             # the studio loads the saved show itself

        # The studio asks for the state every second, on the server that also feeds the lights.
        # It must not touch the disk: re-measuring every saved song each time stalled the lights.
        from unittest import mock
        with mock.patch("lightshow.studio.audiotrim.total_duration", side_effect=AssertionError("song re-measured")), \
                mock.patch("builtins.open", side_effect=AssertionError("file opened")):
            for _ in range(3):
                sim.engine.state()
            sim.engine.library.match_project(self.tb)                            # listed a moment ago: served from memory


# =========================================================================== hand-over
class TestLookAhead(unittest.TestCase):
    """Learn ahead gets all of Spotify's queue, then the rest of the playlist it plays from."""

    def engine(self, queue, ctx, songs):
        import threading
        from types import SimpleNamespace
        e = PartyEngine.__new__(PartyEngine)
        e.lock, e.tracks, e.queue, e._context_uri = threading.RLock(), [], [], None
        e.library = SimpleNamespace(match_project=lambda t: None, has_learned=lambda tid: False)
        e.say = lambda msg: None
        self.reads = []
        e.spotify = SimpleNamespace(queue=lambda: list(queue), context=lambda: ctx,
                                    context_tracks=lambda uri: self.reads.append(uri) or list(songs))
        self.got = {"queue": None, "context": []}
        e.on_queue = lambda tracks, now=None: self.got.__setitem__("queue", [t.id for t in tracks])
        e.on_context = lambda tracks: self.got["context"].append([t.id for t in tracks])
        return e

    def wait(self):
        import threading
        import time
        for _ in range(100):
            if not any(t.name == "learn-further" for t in threading.enumerate()):
                return
            time.sleep(0.01)

    def test_the_whole_queue_then_the_playlist_from_the_next_song_around(self):
        song = lambda i: Track(f"t{i}", f"S{i}", ["B"], 100.0)
        e = self.engine([song(i) for i in range(20)], ("spotify:playlist:P", False), [song(i) for i in range(30, 36)])
        e.tracks = [type("JT", (), {"track": song(33), "end": None, "kind": "learned"})()]
        e.refresh_queue()
        self.wait()
        self.assertEqual(len(self.got["queue"]), 20)                       # all of it, not the 12 shown
        self.assertEqual(len(e.queue), 12)
        self.assertEqual(self.got["context"], [["t34", "t35", "t30", "t31", "t32"]])
        e.refresh_queue()                                                  # the same playlist: not read again
        self.wait()
        self.assertEqual(self.reads, ["spotify:playlist:P"])

    def test_shuffled_keeps_the_playlist_order_and_loose_songs_read_nothing(self):
        song = lambda i: Track(f"t{i}", f"S{i}", ["B"], 100.0)
        e = self.engine([], ("spotify:album:A", True), [song(1), song(2), song(3)])
        e.tracks = [type("JT", (), {"track": song(2), "end": None, "kind": "learned"})()]
        e.refresh_queue()
        self.wait()
        self.assertEqual(self.got["context"], [["t1", "t2", "t3"]])
        e = self.engine([], None, [song(1)])
        e.refresh_queue()
        self.wait()
        self.assertEqual((self.got["context"], self.reads), ([], []))


class TestPauseEveryWay(unittest.TestCase):
    """Pause and resume, short, long, twice fast, with Spotify's answers late: the room's delay holds, the
    speakers are never restarted, and nothing is taken for a skip."""

    def test_pausing_and_resuming_keeps_the_room_where_it_was(self):
        import tempfile
        a, ta = song(122, 1)
        for name, steps, lag in [("short", [8], 0.35), ("long", [60], 0.35), ("a second", [1], 0.35), ("twice fast", [2, 3], 0.35), ("late answers", [8], 1.0)]:
            sim = Sim(tempfile.mkdtemp(), target=5.0, lag=lag, light_live=True)
            sim.play(a, ta)
            sim.run(30.0, analyse=False)
            before = sim.engine.delay()
            for held in steps:
                sim.spotify.pause(); sim.run(held, analyse=False)
                self.assertTrue(sim.engine.gate.paused, name)
                sim.spotify.resume(); sim.run(2.0, analyse=False)
                self.assertFalse(sim.engine.gate.paused, name)
            sim.run(20.0, analyse=False)
            self.assertAlmostEqual(sim.engine.delay(), before, delta=0.3, msg=name)
            self.assertEqual(sim.out.starts, 1, name)                               # never a fresh stream
            self.assertEqual(len(sim.engine.tracks), 1, name)                       # not taken for a skip
            self.assertFalse(any("drifted" in line for line in sim.engine.log), name)


class TestUpNext(unittest.TestCase):
    def test_the_song_spotify_moved_on_to_is_not_listed_twice(self):
        import tempfile
        a, ta = song(122, 1); b, tb = song(128, 2); c, tc = song(118, 3)
        sim = Sim(tempfile.mkdtemp(), target=6.0, lag=0.35, light_live=True)
        sim.spotify.upcoming = [tb, tc]
        sim.play(a, ta); sim.run(30.0, analyse=False)
        sim.engine.refresh_queue()                                               # read every 6 s
        sim.play(b, tb); sim.spotify.upcoming = [tc]                             # Spotify moves on, before the next read
        sim.run(2.0, analyse=False)
        st = sim.engine.state()
        self.assertEqual(st["ahead"]["name"], "Test Tune 2")
        self.assertEqual([q["name"] for q in st["queue"]], ["Test Tune 3"])     # (it opened with Test Tune 2 again)


class TestMusicOnTheStudio(unittest.TestCase):
    """The party's music resumed somewhere else (the phone itself) is handed back to the studio's player."""

    def service(self, device, playing=True, source="studio"):
        from types import SimpleNamespace
        from lightshow.studio.party_service import PartyService
        svc = PartyService.__new__(PartyService)
        svc.source, svc.player, svc.auto_started = source, SimpleNamespace(device_id="studio-dev"), False
        self.closed = []
        svc.studio = SimpleNamespace(close_window=self.closed.append)
        self.moved = []
        svc.spotify = SimpleNamespace(transfer_playback=lambda dev, play=True: self.moved.append(dev) or True)
        eng = SimpleNamespace(now=NowPlaying(Track("t", "S", ["B"], 100.0), 10.0, playing, 0.0, device), log=[])
        eng.say = eng.log.append
        return svc, eng

    def test_playing_on_the_phone_is_brought_back_once(self):
        svc, eng = self.service("iPhone")
        last = svc.keep_on_studio_once(eng, -1e9, 100.0)
        self.assertEqual(self.moved, ["studio-dev"])
        svc.keep_on_studio_once(eng, last, 105.0)                                  # not again within 15 s
        self.assertEqual(self.moved, ["studio-dev"])

    def test_a_party_started_from_spotify_ends_when_the_music_moves_away(self):
        svc, eng = self.service("iPhone")
        svc.auto_started = True
        svc.keep_on_studio_once(eng, -1e9, 100.0)
        self.assertEqual(self.closed, [])                                          # once could be Spotify catching up
        svc.keep_on_studio_once(eng, -1e9, 102.0)
        self.assertEqual((self.moved, len(self.closed)), ([], 1))                  # not brought back: over, window closed
        svc.keep_on_studio_once(eng, -1e9, 104.0)
        self.assertEqual(len(self.closed), 1)

    def test_a_moment_away_and_back_is_not_the_end(self):
        svc, eng = self.service("iPhone")
        svc.auto_started = True
        svc.keep_on_studio_once(eng, -1e9, 100.0)
        eng.now = types.SimpleNamespace(playing=True, device="Light Show Studio")
        svc.keep_on_studio_once(eng, -1e9, 102.0)
        eng.now = types.SimpleNamespace(playing=True, device="iPhone")
        svc.keep_on_studio_once(eng, -1e9, 104.0)
        self.assertEqual(self.closed, [])

    def test_left_alone_on_the_studio_paused_or_a_party_from_the_phone(self):
        for device, playing, source in [("Light Show Studio", True, "studio"), ("iPhone", False, "studio"), ("iPhone", True, "app")]:
            svc, eng = self.service(device, playing, source)
            svc.keep_on_studio_once(eng, -1e9, 100.0)
            self.assertEqual(self.moved, [], (device, playing, source))


class TestSpeakerPause(unittest.TestCase):
    """A pause on the speaker itself does not pause the party; Spotify's pause, a moment or closing does."""

    def engine(self, state):
        import threading
        from types import SimpleNamespace
        from lightshow.studio.party import CastOutput
        self.calls = []
        cast = SimpleNamespace(state=state, resume=lambda: self.calls.append("resume"), name="Speaker")
        e = PartyEngine.__new__(PartyEngine)
        e.lock, e.streaming, e.show_moment_hold, e._streamed_at = threading.RLock(), True, False, -1e9
        e._paused_room, e._speaker_dropped, e._paused_at, e._resume_watch, e._heard_at = None, False, None, None, None
        e._dry, e._delay_said, e.held_at = None, None, None
        self.now, self.room = 100.0, None
        e.gate, e.cfg, e.clock, e.log = SimpleNamespace(paused=False), SimpleNamespace(target_delay=5.0), lambda: self.now, []
        e.room_capture_time = lambda: self.room
        e.say = lambda m: e.log.append(m)
        e.output = CastOutput(cast, lambda sid: "http://x")
        e.output.stream = SimpleNamespace(paused_at=None, pause=lambda: None, resume=lambda: None)
        e.output.start_stream = lambda stream: self.calls.append("fresh stream")
        e.relay = SimpleNamespace(oldest_time=0.0, capture_time=60.0, open_stream=lambda t, pace=True: ("stream", t))
        return e, cast

    def test_paused_on_the_speaker_plays_on(self):
        e, cast = self.engine("PAUSED")
        self.assertEqual(e.keep_playing(), "resumed the speaker")
        self.assertEqual(self.calls, ["resume"])

    def test_the_party_paused_on_spotify_or_by_a_show_moment_stays_paused(self):
        e, cast = self.engine("PAUSED")
        e.gate.paused = True
        self.assertIsNone(e.keep_playing())
        e.gate.paused, e.show_moment_hold = False, True
        self.assertIsNone(e.keep_playing())
        self.assertEqual(self.calls, [])

    def test_speakers_spotify_was_cast_to_are_never_played_over(self):
        """The user picked the speakers in Spotify on the phone: the party's stream must not take them back."""
        e, cast = self.engine("IDLE")
        cast.taken = lambda: True
        for _ in range(4):
            self.assertIsNone(e.keep_playing())
        cast.state = "PAUSED"
        self.assertIsNone(e.keep_playing())
        self.assertEqual(self.calls, [])
        self.assertEqual(sum("another app took the speaker" in m for m in e.log), 1)      # said once

    def test_stopped_on_the_speaker_gets_a_fresh_stream(self):
        e, cast = self.engine("IDLE")
        self.assertIsNone(e.keep_playing())
        self.assertEqual(e.keep_playing(), "restarted the speaker")
        self.assertEqual(self.calls, ["fresh stream"])
        cast.state = "PLAYING"
        self.assertIsNone(e.keep_playing())

    def test_stopped_on_the_speaker_it_carries_on_from_where_it_was_skipping_nothing(self):
        """14 s behind with a 5 s target: it restarted 6 s behind, so 8 s of the song were lost."""
        e, cast = self.engine("PLAYING")
        e.output.start_stream = lambda stream: self.calls.append(("fresh stream", stream[1]))
        self.room = 46.0                                               # (recorded up to 60 s)
        self.assertIsNone(e.keep_playing())
        cast.state, self.room = "IDLE", 3.0                            # stopped, its position reads 0: not a place to go back to
        e.keep_playing()
        self.assertEqual(e.keep_playing(), "restarted the speaker")
        self.assertEqual(self.calls, [("fresh stream", 46.0)])
        self.room = None                                               # and any other restart, its place unknown
        self.assertEqual(e.where_stopped(), 46.0)

    def test_a_speaker_that_stopped_answering_restarts_from_where_it_was_last_heard(self):
        """Off the network it is taken to play on: started again from there, what it never played was left out."""
        e, cast = self.engine("PLAYING")
        cast.answering = lambda: True
        self.room = 46.0
        e.keep_playing()
        cast.answering, self.room = (lambda: False), 58.0              # (12 s on, by guess)
        e.keep_playing()
        self.assertEqual(e.where_stopped(), 46.0)

    def test_the_log_says_how_far_behind_and_why_and_when_the_speakers_run_dry(self):
        from types import SimpleNamespace
        e, cast = self.engine("PLAYING")
        e.output.stream = SimpleNamespace(opened_behind=6.0, sent=9000, relay=SimpleNamespace(sr=1000))
        cast.status = lambda: {"position": 8.0}
        e._streamed_at, self.room = self.now - 25.0, 48.0              # 12 s behind Spotify at 60
        e.keep_playing()
        self.assertEqual(e.log, ["the room is 12s behind Spotify: 6s when its stream began, 6s for the speakers to start"])
        e.keep_playing()
        self.assertEqual(len(e.log), 1)                                # said once
        cast.state = "BUFFERING"
        e.keep_playing()
        self.now += 3.0
        e.keep_playing()
        cast.state, self.room = "PLAYING", 45.0
        e.keep_playing()
        self.assertEqual(e.log[1:], ["the speakers stopped to buffer for about 3s (they had been sent 1s more than they had played)",
                                     "the room fell further behind: 12s -> 15s (the speakers waited, or Spotify was paused)"])

    def test_a_speaker_that_let_go_during_a_long_pause_restarts_where_the_room_stopped(self):
        e, cast = self.engine("PAUSED")
        e.output.start_stream = lambda stream: self.calls.append(("fresh stream", stream[1]))
        e.gate.paused, e._paused_room = True, 42.0                     # Spotify paused, the room stopped at 42 s
        self.assertIsNone(e.keep_playing())
        self.assertFalse(e._speaker_dropped)                          # still paused on the speaker: nothing to do
        cast.state = "UNKNOWN"                                        # its Cast session ended (the chime)
        e.keep_playing()
        self.assertTrue(e._speaker_dropped)
        e.gate.paused = False
        e._resume_output()
        self.assertEqual(self.calls, [("fresh stream", 42.0)])         # a new stream: a new sync check follows
        self.assertFalse(e._speaker_dropped)

    def test_a_short_pause_just_resumes(self):
        e, cast = self.engine("PAUSED")
        e.output.resume = lambda: self.calls.append("resume")
        e._paused_room, e._paused_at = 42.0, self.now - 4.0
        e._resume_output()
        self.assertEqual(self.calls, ["resume"])

    def test_a_long_pause_resumes_with_a_fresh_stream_from_where_the_room_stopped(self):
        """Paused 9 minutes on the phone: the speaker, told to play on, sat silent for half a minute, the room fell
        36 s behind and jumped ahead, losing half a minute of the song (the user)."""
        e, cast = self.engine("PAUSED")
        e.output.resume = lambda: self.calls.append("resume")
        e.output.start_stream = lambda stream: self.calls.append(("fresh stream", stream[1]))
        e._paused_room, e._paused_at = 42.0, self.now - 540.0
        e._resume_output()
        self.assertEqual(self.calls, [("fresh stream", 42.0)])         # from the paused spot: nothing skipped
        self.assertTrue(any("paused 540s" in line for line in e.log))

    def test_a_resume_the_speaker_does_not_pick_up_gets_a_fresh_stream_not_a_jump(self):
        e, cast = self.engine("PAUSED")
        e.output.resume = lambda: self.calls.append("resume")
        e.output.start_stream = lambda stream: self.calls.append(("fresh stream", stream[1]))
        e._paused_room, e._paused_at, self.room = 42.0, self.now - 3.0, 42.0
        e._resume_output()
        cast.state = "BUFFERING"
        self.now += 2.0
        self.assertIsNone(e.keep_playing())                            # a moment to start
        self.now += 4.0                                                # 6 s on, the room still at 42 s
        self.assertEqual(e.keep_playing(), "restarted the speaker after the pause")
        self.assertEqual(self.calls, ["resume", ("fresh stream", 42.0)])

    def test_a_resume_just_after_a_fresh_stream_leaves_it_be(self):
        """A moment over: release gave the speakers a fresh stream, then Spotify resumed. Watching that resume and giving
        another fresh stream to speakers still starting the first was the glitch on the way back."""
        e, cast = self.engine("BUFFERING")
        e.output.resume = lambda: self.calls.append("resume")
        e._paused_room, e._paused_at, e._streamed_at = 42.0, self.now - 9.0, self.now - 1.0
        e._resume_output()
        self.assertEqual(self.calls, [])
        self.assertIsNone(e._resume_watch)
        self.now += 6.0
        self.assertIsNone(e.keep_playing())
        self.assertEqual(self.calls, [])

    def test_a_watch_is_dropped_by_a_fresh_stream_since(self):
        e, cast = self.engine("PAUSED")
        e.output.resume = lambda: self.calls.append("resume")
        e.output.start_stream = lambda stream: self.calls.append(("fresh stream", stream[1]))
        e._paused_room, e._paused_at, self.room = 42.0, self.now - 3.0, 42.0
        e._resume_output()
        e._streamed_at = self.now + 1.0                                # something else gave a fresh stream
        cast.state = "BUFFERING"
        self.now += 6.0
        self.assertIsNone(e.keep_playing())
        self.assertEqual(self.calls, ["resume"])

    def test_a_resume_the_speaker_picks_up_is_left_alone(self):
        e, cast = self.engine("PAUSED")
        e.output.resume = lambda: self.calls.append("resume")
        e._paused_room, e._paused_at, self.room = 42.0, self.now - 3.0, 42.0
        e._resume_output()
        cast.state = "PLAYING"
        self.now += 6.0
        self.room = 47.8                                               # it played on
        self.assertIsNone(e.keep_playing())
        self.assertEqual(self.calls, ["resume"])


class TestClosingHush(unittest.TestCase):
    """Closing the studio stops the music at once; a reload brings it back."""

    def test_hush_holds_the_room_and_a_reload_releases_it(self):
        from lightshow.studio.party_service import PartyService
        calls = []

        class Eng:
            show_moment_hold = False

            def hold(self, why=""):
                calls.append(("hold", why)); self.show_moment_hold = True

            def release(self, restart, fade_in=0.0):
                calls.append(("release", restart)); self.show_moment_hold = False
        svc = PartyService.__new__(PartyService)
        svc.engine = Eng()
        self.assertTrue(svc.hush())
        self.assertEqual(calls[0][0], "hold")
        svc.unhush()
        self.assertEqual(calls[-1], ("release", False))
        svc.unhush()                                                       # once only
        self.assertEqual(len(calls), 2)
        svc.engine.show_moment_hold = True                                         # a moment holds the room: left to it
        self.assertFalse(svc.hush())
        svc.engine = None
        self.assertFalse(svc.hush())                                       # no party: nothing to stop

    def test_cuts_in_the_music_are_said_with_how_long_they_were(self):
        from lightshow.studio.party_service import PartyService
        said = []
        eng = types.SimpleNamespace(gate=types.SimpleNamespace(paused=False), say=said.append)
        svc = PartyService.__new__(PartyService)
        svc.capture = types.SimpleNamespace(filled=0.0)
        svc._say_gaps(eng)
        svc.capture.filled = 1.2
        svc._say_gaps(eng); svc._say_gaps(eng)                             # said once for each stretch
        self.assertEqual(len(said), 1)
        self.assertIn("1.2 s", said[0])

    def test_a_party_over_because_the_music_moved_leaves_spotify_playing(self):
        from lightshow.studio.party_service import PartyService
        calls = []

        class Eng:
            show_moment_hold = False

            def hold(self, why="", pause_spotify=True):
                calls.append(pause_spotify)
        svc = PartyService.__new__(PartyService)
        svc.engine, svc.moved_away = Eng(), True
        self.assertTrue(svc.hush())
        self.assertEqual(calls, [False])                                   # the phone's music plays on


class TestPausedSpeakerAsksAgain(unittest.TestCase):
    """The party paused: a paused speaker's connection idles out and it asks for the stream again, every ten minutes or
    so. Restarting it there was a cast (the speaker's sound) each time, all night (the user)."""

    def request(self, svc, out):
        import asyncio
        from aiohttp import web
        from types import SimpleNamespace
        req = SimpleNamespace(query={"sid": out.sid})
        try:
            asyncio.run(svc.stream(req))
        except web.HTTPGone:
            return "gone"
        return "served"

    def service(self, paused):
        import threading
        from types import SimpleNamespace
        from lightshow.studio.party import CastOutput
        from lightshow.studio.party_service import PartyService
        out = CastOutput.__new__(CastOutput)
        out.sid, out.stream, out.position = "s1", object(), lambda: 30.0
        eng = SimpleNamespace(output=out, gate=SimpleNamespace(paused=paused), show_moment_hold=False, _speaker_dropped=False, log=[],
                              lock=threading.RLock())
        eng.say = eng.log.append
        svc = PartyService.__new__(PartyService)
        svc.engine, svc._served = eng, {"s1": 30.0}
        svc._restart_cast = lambda o, sid='': eng.log.append("RESTARTED")
        return svc, eng, out

    def test_paused_it_is_left_be_and_restarts_with_the_music(self):
        import time
        svc, eng, out = self.service(paused=True)
        self.assertEqual(self.request(svc, out), "gone")
        time.sleep(0.1)
        self.assertNotIn("RESTARTED", eng.log)                             # no cast: no sound
        self.assertTrue(eng._speaker_dropped)                              # a fresh stream when the music plays (_resume_output)
        self.request(svc, out)
        self.assertEqual(len([l for l in eng.log if "let go" in l]), 1)    # said once

    def test_playing_it_is_restarted_where_the_room_was(self):
        import time
        svc, eng, out = self.service(paused=False)
        self.assertEqual(self.request(svc, out), "gone")
        time.sleep(0.2)
        self.assertIn("RESTARTED", eng.log)


class TestHandover(unittest.TestCase):
    def test_opening_song_hands_over_with_the_buffer_full(self):
        d = tempfile.mkdtemp()
        try:
            a, ta = song(128.0, 1)
            sim = Sim(d, target=20.0)
            e = sim.engine
            sim.spotify.play(ta)                      # she has a song up, as she would
            sim.capture.load(a["audio"])
            e.arm_handover()
            self.assertFalse(sim.spotify.playing)     # held while the opening song plays
            remaining = 60.0
            for _ in range(200):
                sim.run(1.0, analyse=False)
                remaining -= 1.0
                e.handover_tick(max(0.0, remaining), remaining > 0)
                if e.streaming:
                    break
            self.assertTrue(sim.spotify.playing)
            self.assertAlmostEqual(remaining, 0.0, delta=1.0)          # took over as the opener ended
            self.assertAlmostEqual(e.delay(), 20.0, delta=1.5)         # with the whole target delay already in hand
            self.assertLess(sim.relay.capture_time, 22.0)              # and nothing captured while Spotify was held
            self.assertIsNone(e.handover)
        finally:
            shutil.rmtree(d, ignore_errors=True)


class TestOpeningSong(unittest.TestCase):
    """A party opens with a saved show: Spotify plays unheard from the start, the room joins as the opener
    ends, a whole song behind. Virtual only: no speaker, no lights."""

    def run_opener(self, sim, opener_s, spotify_late=0.0, show_moment_at=None):
        e = sim.engine
        e.open_with_song()
        t = 0.0
        while t < opener_s + 30:
            if spotify_late and t >= spotify_late and not sim.spotify.playing:
                sim.spotify.resume()
            if show_moment_at is not None and t == show_moment_at[0]:
                e.hold()
            if show_moment_at is not None and t == show_moment_at[1]:
                e.release(restart=True)
            sim.run(1.0, analyse=False)
            t += 1.0
            e.handover_tick(max(0.0, opener_s - t), t < opener_s)
            if e.streaming:
                break
        return t

    def test_the_room_joins_a_whole_song_behind(self):
        d = tempfile.mkdtemp()
        try:
            a, ta = song(128.0, 1)
            sim = Sim(d, target=98.0)                 # the party service aims at the opener's length, less a little
            sim.play(a, ta)                           # Spotify plays from the start, unheard
            t = self.run_opener(sim, 100.0)
            self.assertTrue(sim.engine.streaming)
            self.assertAlmostEqual(t, 100.0, delta=1.0)                     # as the opener ended, not before
            self.assertAlmostEqual(sim.engine.delay(), 100.0, delta=1.5)    # a whole opener behind
            self.assertIsNone(sim.engine.handover)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_spotify_starting_late_never_adds_silence_later(self):
        d = tempfile.mkdtemp()
        try:
            a, ta = song(128.0, 1)
            sim = Sim(d, target=98.0)
            sim.play(a, ta)
            sim.spotify.pause()
            self.run_opener(sim, 100.0, spotify_late=15.0)
            self.assertTrue(sim.engine.streaming)
            self.assertAlmostEqual(sim.engine.delay(), 85.0, delta=1.5)
            self.assertAlmostEqual(sim.engine.cfg.target_delay, 85.0, delta=1.5)   # settles on what it has
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_a_show_moment_during_the_opener_holds_the_hand_over(self):
        d = tempfile.mkdtemp()
        try:
            a, ta = song(128.0, 1)
            sim = Sim(d, target=98.0)
            sim.play(a, ta)
            t = self.run_opener(sim, 100.0, show_moment_at=(95.0, 110.0))
            self.assertGreaterEqual(t, 110.0)         # not while the moment had the speakers
            self.assertTrue(sim.engine.streaming)
        finally:
            shutil.rmtree(d, ignore_errors=True)


class TestColorSets(unittest.TestCase):
    """The party's colors, and named sets of them (a Halloween set) to switch between."""

    def service(self):
        from lightshow.studio.party_service import PartyService

        class Studio:
            port = 0
            class cast:            # noqa: N801
                cast, name, media_path = None, "", ""
        self.cfg = {}
        return PartyService(Studio, ".", lambda: dict(self.cfg), lambda c: self.cfg.update(c), lambda: "127.0.0.1")

    def test_sets_are_saved_switched_and_forgotten(self):
        svc = self.service()
        svc._set_color_settings({"mode": "pick", "primary": "#ff8000", "secondary": "#8000ff"})
        svc._set_color_settings({"save_as": "Halloween"})
        c = svc._color_sets()
        self.assertEqual((c["set"], c["edited"], c["sets"]), ("Halloween", False, ["Halloween"]))
        svc._set_color_settings({"mode": "mix", "pairs": [["#ff0000", "#00ff00"], ["#ffffff", "#ff0000"]], "save_as": "Christmas"})
        svc._set_color_settings({"use": "Halloween"})                         # back to the orange and purple
        c = svc._color_sets()
        self.assertEqual((c["mode"], c["primary"], c["secondary"], c["set"]), ("pick", "#ff8000", "#8000ff", "Halloween"))
        svc._set_color_settings({"secondary": "#00ff00"})                     # changed: the set is marked edited...
        self.assertTrue(svc._color_sets()["edited"])
        svc._set_color_settings({"save": True})                               # ...until it is saved
        self.assertFalse(svc._color_sets()["edited"])
        self.assertEqual(self.cfg["color_sets"]["Halloween"]["secondary"], "#00ff00")
        svc._set_color_settings({"delete": "Halloween"})
        c = svc._color_sets()
        self.assertEqual((c["set"], c["sets"]), ("", ["Christmas"]))
        self.assertEqual(c["primary"], "#ff8000")                         # the colors stay as they are


class TestOpenerService(unittest.TestCase):
    """The service side: which show opens, how far behind the party aims, and what the page plays."""

    def service(self, lengths, cfg=None):
        from lightshow.studio.party_service import PartyService

        class Studio:
            port = 0
            class cast:            # noqa: N801
                cast, name, media_path = None, "", ""
            _show_length = staticmethod(lambda name: lengths.get(name, 0.0))
        self.cfg = dict(cfg or {})
        return PartyService(Studio, ".", lambda: dict(self.cfg), lambda c: self.cfg.update(c), lambda: "127.0.0.1")

    def test_the_show_set_in_config_opens_and_none_unless_one_is(self):
        shy = "If Youre Too Shy (Let Me Know)"
        svc = self.service({shy: 245.0, "Cheerleader": 180.0, "Jingle": 20.0})
        self.assertIsNone(svc._opener_plan({}))                 # a new home: no opening song until one is set
        self.cfg["party_opener"] = shy                            # (one home's choice, kept in its config.json)
        self.assertEqual(svc._opener_choice(), shy)
        self.assertEqual(svc._opener_plan({}), (shy, 245.0))
        self.cfg["party_opener"] = "Cheerleader"
        self.assertEqual(svc._opener_plan({}), ("Cheerleader", 180.0))
        self.cfg["party_opener"] = "Jingle"                   # too short to fill a buffer: no opener
        self.assertEqual(svc._opener_choice(), "")
        self.assertIsNone(svc._opener_plan({}))
        self.cfg["party_opener"] = ""                         # none: the party starts 90 s behind as before
        self.assertIsNone(svc._opener_plan({}))
        self.assertIsNone(self.service({}, {"party_opener": shy})._opener_plan({}))   # not saved here: nothing to open with

    def test_the_page_plays_the_opener_until_the_party_has_the_room(self):
        import time as _time
        svc = self.service({})
        svc.engine = type("E", (), {"streaming": False})()
        svc.opener = {"id": "opener", "name": "Opening song", "show": "Cheerleader", "via": "pc", "device": "",
                      "run": "r1", "t0": _time.monotonic() - 30.0, "dur": 180.0, "rehearsal": False}
        st = svc._room_show_moment()
        self.assertEqual((st["phase"], st["show"], st["via"]), ("show", "Cheerleader", "pc"))
        self.assertAlmostEqual(st["progress"], 30 / 180, delta=0.02)
        left, playing = svc._file_status()                  # this PC's page plays it: its own clock says how much is left
        self.assertAlmostEqual(left, 150.0, delta=1.0)
        self.assertTrue(playing)
        svc.engine.streaming = True                         # the party has the speakers: the opener is over
        self.assertEqual(svc._room_show_moment()["phase"], "done")

    def test_the_phone_shows_the_opening_song_in_the_room(self):
        import time as _time
        svc = self.service({})
        svc.engine = type("E", (), {"streaming": False})()
        svc.opener = {"id": "opener", "name": "Opening song", "show": "If Youre Too Shy (Let Me Know)", "via": "cast", "device": "",
                      "run": "r1", "t0": _time.monotonic() - 60.0, "dur": 319.0, "rehearsal": False}
        room = svc._opener_room()
        self.assertEqual((room["label"], room["kind"], room["opener"]), ("If Youre Too Shy (Let Me Know)", "custom", True))
        self.assertAlmostEqual(room["position"], 60.0, delta=1.0)
        svc.engine.streaming = True                         # the party has the room: Spotify's songs from here
        self.assertIsNone(svc._opener_room())


class TestShowMomentFades(unittest.TestCase):
    """A moment's fades are made in the party's own audio, never on a speaker's volume. Fakes only."""

    def test_the_stream_fades_what_it_hands_out(self):
        clock = Clock()
        relay = Relay(sr=1000, channels=2, capacity_s=60, clock=clock)
        relay.write(np.full((5000, 2), 10000, dtype=np.int16))
        s = relay.open_stream(0.0, pace=False)
        s.fade(2.0, 0.0, start=1.0)                         # out over 2 s
        x = np.frombuffer(s.read(4000, timeout=0), dtype=np.int16).reshape(-1, 2)[:, 0]
        self.assertEqual(x[0], 10000)
        self.assertTrue(np.all(np.diff(x[:2000].astype(int)) <= 0))
        self.assertAlmostEqual(x[1000], 5000, delta=100)  # halfway down halfway through
        self.assertTrue(np.all(x[2000:] == 0))            # and silent after
        s2 = relay.open_stream(0.0, pace=False)
        s2.fade(1.0, 1.0, start=0.0)                       # in over 1 s
        y = np.frombuffer(s2.read(3000, timeout=0), dtype=np.int16).reshape(-1, 2)[:, 0]
        self.assertEqual(y[0], 0)
        self.assertTrue(np.all(y[1000:] == 10000))
        s2.read(500, timeout=0)
        self.assertIsNone(s2.gain)                          # done fading: back to plain copying

    def test_after_a_show_moment_the_music_comes_back_fading_in(self):
        d = tempfile.mkdtemp()
        try:
            a, ta = song(128.0, 1)
            sim = Sim(d, target=10.0)
            sim.play(a, ta)
            sim.run(14.0, analyse=False)
            e = sim.engine
            starts = sim.out.starts
            e.hold()
            e.release(restart=True, fade_in=2.0)
            self.assertEqual(sim.out.starts, starts + 1)    # the room's music back, from where it stopped
            self.assertEqual(sim.out.stream.gain[2:], (0.0, 1.0))
        finally:
            shutil.rmtree(d, ignore_errors=True)


class TestShowMomentInTheStream(unittest.TestCase):
    """A moment's song played inside the party's own stream: straight in, to its end, then the music fading back in.
    Fakes only."""

    def test_the_song_plays_alone_to_its_end_then_the_music_fades_in(self):
        """The user: let it finish fully, then fade back in (the two overlapping each other's ends was a mess)."""
        clock = Clock()
        relay = Relay(sr=1000, channels=2, capacity_s=60, clock=clock)
        relay.write(np.full((10000, 2), 1000, dtype=np.int16))          # the music
        s = relay.open_stream(2.0, pace=False)
        s.insert(np.full((3000, 2), 8000, dtype=np.int16), after=1000)
        x = np.frombuffer(s.read(10000, timeout=0), dtype=np.int16).reshape(-1, 2)[:, 0]
        while len(x) < 6000:
            x = np.concatenate([x, np.frombuffer(s.read(10000, timeout=0), dtype=np.int16).reshape(-1, 2)[:, 0]])
        self.assertTrue(np.all(x[:3000] == 8000))                        # straight into the song, all of it alone
        self.assertLess(x[3000], 50)                                      # then the music, from silence...
        self.assertAlmostEqual(x[3500], 500, delta=60)                   # ...halfway up halfway through
        self.assertTrue(np.all(x[4000:6000] == 1000))                    # ...and on at its level
        self.assertIsNone(s.cut)
        self.assertAlmostEqual(s.capture_time_at(3.0), 2.0, delta=0.01)  # the music picks up exactly where it held
        self.assertIsNone(s.capture_time_at(1.0))                         # the song alone: none of the music

    def test_the_engine_holds_the_music_while_the_song_plays_in_its_stream(self):
        d = tempfile.mkdtemp()
        try:
            a, ta = song(128.0, 1)
            sim = Sim(d, target=10.0)
            sim.play(a, ta)
            sim.run(14.0, analyse=False)
            e = sim.engine
            starts, room = sim.out.starts, e.room_capture_time()
            pcm = np.zeros((SR * 6, 2), dtype=np.int16)
            self.assertTrue(e.show_moment_insert(pcm, 2.0))
            self.assertEqual(sim.out.starts, starts + 1)                 # one fresh stream, as for a skip
            self.assertFalse(sim.spotify.playing)                        # the buffer is held
            self.assertAlmostEqual(e.held_at, room, delta=0.05)
            paused_at = sim.out.paused_at
            sim.run(3.0, analyse=False)
            self.assertEqual(sim.out.paused_at, paused_at)               # the speakers never paused
            self.assertAlmostEqual(e.show_moment_position(), 3.0, delta=0.6)    # the room is 3 s into the song
            sim.run(1.0, analyse=False)
            e.show_moment_over()                                                 # the song over: the music fades back in
            self.assertTrue(sim.spotify.playing)
            sim.run(4.0, analyse=False)
            self.assertFalse(e.gate.paused)
            self.assertEqual(sim.out.starts, starts + 1)                 # no other stream: the music was in this one
            self.assertIsNotNone(e.room_capture_time())
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_the_room_plays_as_soon_as_the_music_is_back_not_when_spotify_is_seen(self):
        """Spotify's resume is seen a poll or two later: the room said paused meanwhile, and the lights fading back
        in after a doorbell went at 5 frames a second, their clock stopped."""
        d = tempfile.mkdtemp()
        try:
            a, ta = song(128.0, 1)
            sim = Sim(d, target=10.0)
            sim.play(a, ta)
            sim.run(14.0, analyse=False)
            e = sim.engine
            e.show_moment_insert(np.zeros((SR * 2, 2), dtype=np.int16), 2.0)
            self.assertFalse(e.state()["room"]["playing"])               # the song alone: the room holds
            sim.run(2.5, analyse=False)
            e.show_moment_over()
            self.assertTrue(e.gate.paused)                               # Spotify not seen playing yet...
            self.assertTrue(e.state()["room"]["playing"])                # ...but the room hears the music
            sim.run(3.0, analyse=False)
            self.assertFalse(e.gate.paused)
            self.assertFalse(e.music_back)
            self.assertTrue(e.state()["room"]["playing"])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_a_show_moment_rung_while_the_speakers_start_a_fresh_stream_still_plays_in_it(self):
        """Rung 2 s after the speakers got a fresh stream: the room's place was not known yet, so the moment was played the old way (loaded on the speakers: a pause, the music back late, glitches)."""
        d = tempfile.mkdtemp()
        try:
            a, ta = song(128.0, 1)
            sim = Sim(d, target=10.0)
            sim.play(a, ta)
            sim.run(14.0, analyse=False)
            e = sim.engine
            e.room_capture_time = lambda: None                           # the speakers' place: not known this moment
            starts = sim.out.starts
            self.assertTrue(e.show_moment_insert(np.zeros((SR * 4, 2), dtype=np.int16), 1.0))
            self.assertEqual(sim.out.starts, starts + 1)
            self.assertAlmostEqual(e.held_at, e.relay.capture_time - 10.0, delta=1.0)   # where the room should be
        finally:
            shutil.rmtree(d, ignore_errors=True)


# ========================================================================== sync check
class FakeMic:
    """A microphone in a room that hears the relay late, quieter, and with noise on top."""

    def __init__(self, sim, extra_delay):
        self.sim, self.extra = sim, extra_delay

    def __call__(self, device, sr):
        self.sr = sr
        return self

    def __enter__(self):
        self.t0 = self.sim.clock()
        self.rc0 = self.sim.engine.room_capture_time()
        return self

    def __exit__(self, *a):
        pass

    def wait(self, seconds):
        self.seconds = seconds
        self.sim.run(seconds, analyse=False)

    def audio(self):
        heard_from = self.rc0 - self.extra                             # the room is really this much further behind
        y = self.sim.relay.audio(heard_from, heard_from + self.seconds, self.sr, mono=True)
        rng = np.random.default_rng(0)
        return (0.3 * y + 0.02 * rng.standard_normal(len(y))).astype(np.float32), self.t0


class TestRelaySyncCheck(unittest.TestCase):
    def test_measures_how_late_the_room_really_is(self):
        from lightshow.studio.calibrate import relay_sync_check

        d = tempfile.mkdtemp()
        try:
            a, ta = song(128.0, 1)
            sim = Sim(d, target=20.0)
            sim.play(a, ta)
            sim.run(45, analyse=False)
            r = relay_sync_check(sim.engine, seconds=7.0, recorder=FakeMic(sim, 0.31), log=lambda *_: None)
            self.assertAlmostEqual(r["offset_ms"], 310, delta=25)
            self.assertGreaterEqual(r["confidence"], 0.5)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_a_muted_microphone_is_told_apart_from_a_hard_song(self):
        from lightshow.studio.calibrate import relay_sync_check

        class MutedMic(FakeMic):
            def audio(self):
                y, t0 = super().audio()
                return np.zeros_like(y), t0                            # what Windows sends from a muted mic

        d = tempfile.mkdtemp()
        try:
            a, ta = song(128.0, 1)
            sim = Sim(d, target=20.0)
            sim.play(a, ta)
            sim.run(45, analyse=False)
            r = relay_sync_check(sim.engine, seconds=7.0, recorder=MutedMic(sim, 0.31), log=lambda *_: None)
            self.assertTrue(r["mic_silent"])
            self.assertEqual(r["confidence"], 0.0)
            self.assertEqual(r["listens"], 1)                          # no point listening six times to nothing
        finally:
            shutil.rmtree(d, ignore_errors=True)


# ============================================================================== routes
class TestStreamRoute(unittest.IsolatedAsyncioTestCase):
    async def test_speakers_are_served_an_endless_wav_of_delayed_audio(self):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer

        from lightshow.studio.party_service import PartyService

        class Studio:
            port = 0
            class cast:            # noqa: N801 - a stand-in with the two attributes the service reads
                cast, name, media_path = None, "", ""

        d = tempfile.mkdtemp()
        try:
            svc = PartyService(Studio, d, lambda: {}, lambda cfg: None, lambda: "127.0.0.1")
            sim = Sim(d, target=5.0)
            a, ta = song(128.0, 1)
            sim.play(a, ta)
            sim.run(12, analyse=False)
            svc.engine = sim.engine
            sim.out.sid = 1
            app = web.Application()
            app.add_routes(svc.routes())
            async with TestClient(TestServer(app)) as client:
                self.assertEqual((await client.get("/api/relay/stream.wav?sid=99")).status, 404)      # a stale speaker request
                resp = await client.get("/api/relay/stream.wav?sid=1")
                self.assertEqual(resp.headers["Content-Type"], "audio/wav")
                head = await resp.content.readexactly(44)
                self.assertEqual(head[:4], b"RIFF")
                body = await resp.content.readexactly(4 * 2000)
                self.assertGreater(int(np.abs(np.frombuffer(body, dtype=np.int16)).max()), 100)   # real audio, not silence
                resp.close()
                st = await (await client.get("/api/relay/state")).json()
                self.assertTrue(st["running"] and st["streaming"])
                self.assertEqual(st["room"]["id"], ta.id)
                doc = await (await client.get("/api/relay/analysis?key=" + st["room"]["key"])).json()
                self.assertEqual(doc["kind"], "live")
        finally:
            shutil.rmtree(d, ignore_errors=True)


class TestDemo(unittest.TestCase):
    def test_the_demo_plays_pauses_and_skips_like_a_phone(self):
        from lightshow.studio.party_demo import DemoSpotify

        relay = Relay(sr=8000, channels=2, capacity_s=30)
        demo = DemoSpotify(relay, Gate())
        first = demo.now_playing().track
        demo.playing = True
        demo.capture.step(2.0)
        demo.position = 2.0
        self.assertAlmostEqual(relay.capture_time, 2.0, places=2)
        demo.skip()
        self.assertNotEqual(demo.now_playing().track.id, first.id)
        self.assertEqual(demo.now_playing().progress, 0.0)
        self.assertEqual(len(demo.queue()), 3)


if __name__ == "__main__":
    unittest.main()


class TestTrackColors(unittest.TestCase):
    def test_a_tracks_colors_are_kept_and_can_be_cleared(self):
        d = tempfile.mkdtemp()
        try:
            PartyLibrary(d).set_colors("abc", "#8000ff", "#00ff00")
            self.assertEqual(PartyLibrary(d).colors(), {"abc": {"primary": "#8000ff", "secondary": "#00ff00"}})   # kept on disk
            lib = PartyLibrary(d)
            lib.set_colors("abc", None, None)                  # back to the party's colors
            self.assertEqual(PartyLibrary(d).colors(), {})
        finally:
            shutil.rmtree(d)

    def test_a_songs_vibe_can_be_picked_by_hand(self):
        d = tempfile.mkdtemp()
        try:
            PartyLibrary(d).set_style("abc", "chill")                       # taken for a rager, but it is chill
            self.assertEqual(PartyLibrary(d).styles(), {"abc": "chill"})     # kept on disk
            PartyLibrary(d).set_style("abc", "banger")                      # not a style: back to the one found
            self.assertEqual(PartyLibrary(d).styles(), {})
        finally:
            shutil.rmtree(d)

    def test_a_song_can_keep_to_just_its_two_colors(self):
        d = tempfile.mkdtemp()
        try:
            PartyLibrary(d).set_colors("abc", "#ff0000", "#ff8000", only=True)     # a red and orange song
            self.assertEqual(PartyLibrary(d).colors(), {"abc": {"primary": "#ff0000", "secondary": "#ff8000", "only": True}})
            PartyLibrary(d).set_colors("abc", "#ff0000", "#ff8000")                # accents allowed again
            self.assertNotIn("only", PartyLibrary(d).colors()["abc"])
        finally:
            shutil.rmtree(d)


class TestPairPerSong(unittest.TestCase):
    """'A different pair each song': stable per track, and never the same pair twice in a row."""

    def service(self, moods=None):
        from types import SimpleNamespace
        from lightshow.studio.party_service import PartyService
        moods = moods or {}
        lib = SimpleNamespace(learned=lambda tid: {"analysis": {"mood": moods[tid]}} if tid in moods else None)
        s = SimpleNamespace(library=lib, _assigned={}, _moods={},
                            _color_settings=lambda: {**PartyService.DEFAULT_COLORS, "mode": "mix"})
        s._vibe_order = lambda tid, n: PartyService._vibe_order(s, tid, n)
        s.assign = lambda tracks: PartyService._assign_colors(s, tracks)
        return s

    def test_neighbors_differ_and_a_track_keeps_its_pair(self):
        s = self.service()
        tracks = [{"id": f"t{i}", "kind": "live"} for i in range(12)]
        first = s.assign(tracks)
        pairs = [tuple(first[t["id"]]) for t in tracks]
        self.assertTrue(all(a != b for a, b in zip(pairs, pairs[1:])))
        self.assertEqual(s.assign(tracks[3:]), {t["id"]: first[t["id"]] for t in tracks[3:]})   # the queue moved on: same pairs
        self.assertGreaterEqual(len(set(pairs)), 3)

    def test_vibe_picks_the_pair_and_a_custom_show_gets_none(self):
        s = self.service({"hard": {"drive": 0.8, "mode": "minor"}, "soft": {"drive": 0.3, "mode": "minor"}})
        out = s.assign([{"id": "hard", "kind": "learned"}, {"id": "mine", "kind": "custom"}, {"id": "soft", "kind": "learned"}])
        self.assertEqual(out["hard"], ["#ff0000", "#0040ff"])              # hard and dark: red/blue
        self.assertEqual(out["soft"], ["#8000ff", "#00ff00"])              # soft and dark: purple/green
        self.assertNotIn("mine", out)


class TestPartyHub(unittest.TestCase):
    def test_the_party_colors_switch_off_for_every_song_or_one(self):
        from types import SimpleNamespace
        from lightshow.studio.party_service import PartyService

        def hub(color_settings, track_colors):
            room = {"id": "a", "label": "A", "kind": "live"}
            st = {"running": True, "room": room, "queue": [{"id": "b", "label": "B", "kind": "live"}],
                  "color_settings": {**PartyService.DEFAULT_COLORS, **color_settings}, "track_colors": track_colors, "assigned_colors": {}}
            fake = SimpleNamespace(_state=lambda: st, party_energy=1.0, studio=SimpleNamespace(rooms=None), _found_style=lambda t: None, _found_genres=lambda t: [])
            return PartyService._party(fake)
        pick = {"mode": "pick", "primary": "#8000ff", "secondary": "#00ff00"}
        on = hub(pick, {})
        self.assertEqual(on["room"]["colors"], ["#8000ff", "#00ff00"])
        self.assertTrue(on["theme_on"])
        self.assertNotIn("extras", on["room"])                             # two colors a song, nothing more
        off = hub({**pick, "on": False}, {"a": {"primary": "#ff0000", "secondary": "#0000ff"}})
        self.assertIsNone(off["room"]["colors"])                           # every song in its cover's colors
        self.assertFalse(off["theme_on"])
        one = hub(pick, {"a": {"off": True}})
        self.assertIsNone(one["room"]["colors"])                           # this song in its cover's
        self.assertTrue(one["room"]["theme_off"])
        self.assertEqual(one["upcoming"][0]["colors"], ["#8000ff", "#00ff00"])   # the rest keep the party's

    def test_only_the_home_network_may_use_it(self):
        from types import SimpleNamespace
        from lightshow.studio.party_service import PartyService
        ok = lambda ip: PartyService._lan(SimpleNamespace(remote=ip))
        self.assertTrue(ok("192.168.1.40"))
        self.assertTrue(ok("10.0.0.7"))
        self.assertTrue(ok("127.0.0.1"))
        self.assertFalse(ok("8.8.8.8"))
        self.assertFalse(ok(""))


class TestShowMomentHold(unittest.TestCase):
    """A phone remote moment holds the room where it is, and gives it back from exactly there."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_the_room_holds_through_a_show_moment_and_carries_on_from_there(self):
        a, ta = song(120, 7)
        sim = Sim(self.dir, target=10.0)
        e = sim.engine
        sim.play(a, ta)
        sim.run(16, analyse=False)
        self.assertTrue(e.streaming)
        rc = e.room_capture_time()
        self.assertEqual(e.hold(), rc)
        self.assertTrue(e.gate.paused)
        self.assertFalse(sim.spotify.playing)
        sim.run(6, analyse=False)                              # the show plays: the room waits where it was
        self.assertEqual(e.room_capture_time(), rc)
        sim.spotify.playing = True                             # Spotify heard playing mid-moment must not let the room go
        sim.run(1, analyse=False)
        self.assertTrue(e.gate.paused)
        sim.spotify.playing = False
        starts = sim.out.starts
        e.release(restart=True)                                # the speakers get the party's stream back...
        self.assertEqual(sim.out.starts, starts + 1)
        sim.out.pump()                                         # the speaker pulls its first second
        self.assertAlmostEqual(e.room_capture_time(), rc, delta=0.05)   # ...from where the room stopped
        self.assertTrue(sim.spotify.playing)
        sim.run(2, analyse=False)
        self.assertFalse(e.gate.paused)
        self.assertGreater(e.room_capture_time(), rc + 1.0)    # and the room runs on


class TestLiveWaveform(unittest.TestCase):
    def test_the_live_waveform_keeps_up_with_the_music(self):
        """Fed in uneven pieces (as the capture arrives), the waveform still covers exactly the time
        captured: it used to lose up to half a peak a piece and end about 8% short of the song."""
        from lightshow.studio.party import FeatureTrack
        from lightshow.studio.analysis import WAVE_PPS
        relay = Relay(sr=22050, channels=2, capacity_s=400)
        ft = FeatureTrack(relay)
        rng = np.random.default_rng(4)
        for k in range(400):                                   # about 200 s, in pieces of 0.3 to 0.7 s
            n = int(22050 * (0.3 + 0.4 * rng.random()))
            relay.write((rng.normal(0, 3000, (n, 2))).astype(np.int16))
            ft.update()
        self.assertAlmostEqual(len(ft.peaks) / WAVE_PPS, ft.done - ft.base, delta=1.5 / WAVE_PPS)
        self.assertGreater(ft.done, 150)
