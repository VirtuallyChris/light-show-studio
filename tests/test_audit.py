"""Faults found going through the whole code (December 2026), each with a test that fails without its fix. Everything is
fake: no speaker, no light, no bridge, and only temporary files."""

import json
import os
import socket
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from aiohttp.test_utils import TestClient, TestServer

from lightshow import dtls_psk, govee_lan
from lightshow.studio import party, server
from lightshow.studio.rooms import Rooms
from tests.test_rooms import FakeCast, FakeSpeaker, Store

OFFICE = {"id": "office", "name": "Office", "on": False, "lights": ["L1"], "speakers": ["Office"]}
GAME = {"id": "game", "name": "Game", "on": True, "lights": ["L2"], "speakers": ["Game"]}


class TestRoomsMuteEveryTime(unittest.TestCase):
    def test_a_speaker_let_go_while_it_mutes_is_muted_again_the_next_time(self):
        """Let go in the middle of a mute, it was taken for muted from then on: the Office never muted again."""
        sp, st = FakeSpeaker(0.4), Store({"rooms": [OFFICE]})
        cast = FakeCast({"Office": sp})
        found, go = threading.Event(), threading.Event()
        plain = cast._device

        def slow(name):
            found.set()
            go.wait(5)
            return plain(name)
        cast._device = slow
        rooms = Rooms(st.load, st.save, cast)
        threads = rooms.sync_speakers()
        self.assertTrue(found.wait(5))
        cast._device = plain
        rooms.unmute_all()
        go.set()
        for t in threads:
            t.join(5)
        self.assertFalse(sp.muted)
        for t in rooms.sync_speakers():
            t.join(5)
        self.assertTrue(sp.muted)


class TestTwoPagesOpen(unittest.TestCase):
    def rooms(self, now):
        st = Store({"rooms": now})
        return Rooms(st.load, st.save, touch=False)

    def test_a_page_saves_only_what_it_changed(self):
        was = [dict(OFFICE, on=True), GAME]
        r = self.rooms([OFFICE, dict(GAME, name="Play room"), {"id": "new", "name": "Hall", "on": True, "lights": ["L3"], "speakers": []}])
        out = r.replace([dict(OFFICE, on=True), dict(GAME, on=False)], was)      # it switched the game room off, that is all
        self.assertEqual([(x["name"], x["on"]) for x in out], [("Office", False), ("Play room", False), ("Hall", True)])

    def test_a_light_moved_on_one_page_stands_in_one_room(self):
        r = self.rooms([dict(GAME, name="Play room"), OFFICE])
        out = r.replace([dict(GAME, lights=["L2", "L1"]), dict(OFFICE, lights=[])], [GAME, OFFICE])
        self.assertEqual([(x["name"], x["lights"]) for x in out], [("Play room", ["L2", "L1"]), ("Office", [])])
        out = r.replace([dict(GAME, lights=["L2", "L1"])], [dict(GAME, lights=["L2", "L1"]), dict(OFFICE, lights=[])])
        self.assertEqual([x["id"] for x in out], ["game"])                        # deleted on the page


class TestSettings(unittest.TestCase):
    def test_two_saves_at_once_keep_both_changes(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(server, "CONFIG_PATH", os.path.join(d, "config.json")), \
                mock.patch.object(server, "_CONFIG_SCRATCH", None):
            server.save_config({"a": 1, "n": {"x": 1}})
            one, two = server.load_config(), server.load_config()
            one["a"], two["b"], two["n"]["y"] = 2, 3, 4
            server.save_config(one)
            server.save_config(two)
            got = server.load_config()
            self.assertEqual((got["a"], got["b"], got["n"]), (2, 3, {"x": 1, "y": 4}))

    def test_a_file_that_cannot_be_read_right_now_is_not_taken_for_empty(self):
        with mock.patch("builtins.open", side_effect=PermissionError("in use")), mock.patch.object(party.time, "sleep"):
            with self.assertRaises(PermissionError):
                party._load_json("reviews.json", {})

    def test_a_damaged_file_is_kept(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "reviews.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write('{"song": ')
            self.assertEqual(party._load_json(path, {}), {})
            self.assertEqual(len([f for f in os.listdir(d) if ".damaged-" in f]), 1)


class TestOtherWebsites(unittest.TestCase):
    def ours(self, **headers):
        return server.from_our_pages(SimpleNamespace(headers=headers))

    def test_only_our_own_pages_may_change_things(self):
        with mock.patch.object(server, "load_config", lambda: {"allowed_hosts": ["lights.example.com"]}):
            self.assertTrue(self.ours(Host="127.0.0.1:8765", Origin="http://127.0.0.1:8765"))
            self.assertTrue(self.ours(Host="192.168.1.11:8765", Origin="http://192.168.1.11:8765"))
            self.assertTrue(self.ours(Host="192.168.1.11:8765"))                      # a speaker, Home Assistant
            self.assertTrue(self.ours(Host="lights.example.com", Origin="https://lights.example.com"))
            self.assertFalse(self.ours(Host="127.0.0.1:8765", Origin="https://evil.example"))
            self.assertFalse(self.ours(Host="evil.example:8765", Origin="http://evil.example:8765"))


class TestOneStartAtATime(unittest.TestCase):
    def test_two_starts_do_not_overlap(self):
        from lightshow.studio.party_service import PartyService
        inside, most, lock = [0], [0], threading.Lock()

        def begin(body):
            with lock:
                inside[0] += 1
                most[0] = max(most[0], inside[0])
            time.sleep(0.05)
            with lock:
                inside[0] -= 1
            return {}
        svc = SimpleNamespace(closing=False, _start_party=begin, _stop=lambda: None)
        ts = [threading.Thread(target=PartyService._start, args=(svc, {})) for _ in range(3)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(5)
        self.assertEqual(most[0], 1)


class TestOneSpeakerAskedForTwice(unittest.TestCase):
    def test_two_callers_at_once_start_its_connection_once(self):
        """Python ends a thread that is started twice at once; the speaker was then out of reach until a restart."""
        from lightshow.studio.cast import CastManager
        starts = []

        class Link:
            alive = False

            def is_alive(self):
                return self.alive

            def start(self):
                starts.append(1)
                time.sleep(0.05)
                self.alive = True

        class Speaker:                                        # wait() as pychromecast has it
            socket_client, status = Link(), None
            cast_info = SimpleNamespace(friendly_name="Office", cast_type="cast", model_name="x")

            def wait(self, timeout=None):
                if not self.socket_client.is_alive():
                    self.socket_client.start()
        m = CastManager.__new__(CastManager)
        m.casts, m._answered = [Speaker()], lambda c: False
        ts = [threading.Thread(target=m._device, args=("Office",)) for _ in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(5)
        self.assertEqual(len(starts), 1)

    def test_a_speaker_just_let_go_can_be_connected_again(self):
        from lightshow.studio.cast import CastManager

        def speaker():
            link, status = threading.Thread(target=lambda: None), SimpleNamespace(app_id=None, volume_level=0.3)
            link.stop, link.is_connected = threading.Event(), True
            c = SimpleNamespace(socket_client=link, status=status, uuid="1", cast_info=SimpleNamespace(friendly_name="Office", cast_type="cast"))
            c.wait = lambda timeout=None: None if link.ident else link.start()
            return c
        old, new = speaker(), speaker()
        old.socket_client.start()
        old.socket_client.join()
        old.socket_client.stop.set()                          # disconnect() ended it
        old.status = None
        m = CastManager.__new__(CastManager)
        m.casts = [old]
        m.discover = lambda timeout=5.0: setattr(m, "casts", [new])
        self.assertIs(m._device("Office"), new)


class TestGoveeAnswers(unittest.TestCase):
    def test_another_lights_answer_is_not_taken_for_this_one(self):
        said = [("10.0.0.9", {"cmd": "devStatus", "data": {"brightness": 1}}), ("10.0.0.5", {"cmd": "devStatus", "data": {"brightness": 77}})]
        with mock.patch.object(govee_lan, "_listener"), mock.patch.object(govee_lan, "_drain", lambda s, t: iter(said)):
            d = govee_lan.GoveeDevice("10.0.0.5")
            d.send = lambda *a, **k: None
            self.assertEqual(d.status()["brightness"], 77)


class TestHueStreamEnded(unittest.TestCase):
    def test_a_stream_the_bridge_ended_is_noticed(self):
        end = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        end.bind(("127.0.0.1", 0))
        c = dtls_psk.DtlsPskClient("127.0.0.1", end.getsockname()[1], b"u", bytes(16))
        try:
            c.sock.connect(c.addr)
            c.connected, c.epoch = True, 1
            c.write_key, c.write_salt, c.read_key, c.read_salt = bytes(16), bytes(4), bytes(16), bytes(4)
            c.send(b"frame")
            _, back = end.recvfrom(2048)
            end.sendto(c._record(dtls_psk.ALERT, b"\x01\x00"), back)           # close_notify, sealed with the same keys
            with self.assertRaises(dtls_psk.DtlsError):
                for _ in range(40):
                    c.send(b"frame")
                    time.sleep(0.02)
        finally:
            c.sock.close()
            end.close()

    def test_an_area_the_bridge_dropped_without_a_word_is_started_again(self):
        from lightshow import hue
        starts, frames = [], []
        api = SimpleNamespace(ip="x", username="u", put=lambda kind, rid, body: starts.append(body["action"]),
                              resource=lambda kind, rid="": [{"id": rid, "status": "inactive" if starts.count("start") < 2 else "active"}])
        conn = SimpleNamespace(send=frames.append, close=lambda: None)
        s = hue.HueStream(api, "area", "00", transport=lambda *a: conn)
        s.CHECK_S = 0.1
        with mock.patch.object(hue, "log"):
            s.enable("light", True)
            until = time.monotonic() + 6
            while starts.count("start") < 2 and time.monotonic() < until:
                s.set({0: (1, 2, 3)})
                time.sleep(0.05)
            self.assertEqual(starts.count("start"), 2)
            s.enable("light", False)
        self.assertEqual(starts[-1], "stop")


class TestBulbStudio(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from bulbstudio.server import App
        self.dir = tempfile.TemporaryDirectory()
        d = self.dir.name
        self.app = App(port=0, shows_dir=os.path.join(d, "shows"), config_path=os.path.join(d, "config.json"), lights=False, cast=False)
        self.client = TestClient(TestServer(self.app.app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        self.dir.cleanup()

    async def test_another_website_changes_nothing(self):
        r = await self.client.post("/api/shows", json={"name": "x"}, headers={"Origin": "https://evil.example"})
        self.assertEqual(r.status, 403)
        self.assertEqual((await self.client.post("/api/shows", json={"name": "x"})).status, 200)

    async def test_it_quits_even_if_it_cannot_save(self):
        ended = []
        self.app.exit = lambda: ended.append(1)
        self.app.usage.save = mock.Mock(side_effect=PermissionError("in use"))
        try:
            await self.app.quit("test")
        except PermissionError:
            pass
        self.assertEqual(ended, [1])
        self.app.usage.save = lambda: None

    async def test_settings_in_use_are_not_wiped(self):
        self.app._update_config(govee_api_key="k")
        real, tries = open, []

        def busy(path, *a, **k):
            if str(path).endswith("config.json") and len(tries) < 2:
                tries.append(1)
                raise PermissionError("in use")
            return real(path, *a, **k)
        with mock.patch("builtins.open", busy):
            self.app._update_config(cloud_usage={"count": 1})
        with real(self.app.config_path, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh).get("govee_api_key"), "k")


class TestBulbShowSpeakerTaken(unittest.TestCase):
    def test_the_bulb_does_not_play_on_to_someone_elses_music(self):
        from bulbstudio.runner import SpeakerLost
        from tests.test_bulbstudio import RunnerTest
        r = RunnerTest().runner(start_at=0.0)
        cast = r.speakers.open("Office Home 2")
        r.speakers = SimpleNamespace(open=lambda name: cast)
        failed = []

        def play():
            try:
                r._play(0.0, False)
            except SpeakerLost as e:
                failed.append(str(e))
        t = threading.Thread(target=play)
        t.start()
        time.sleep(0.2)
        cast.holder = "Spotify"                                    # and it still says PLAYING
        t.join(2)
        r._stop.set()
        t.join(2)
        self.assertTrue(failed and "Spotify" in failed[0], failed)


if __name__ == "__main__":
    unittest.main()
