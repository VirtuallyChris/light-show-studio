"""Always ready (standby.py, server.py): the studio waits in the background from login, so Light Show Studio is in
Spotify's devices; playing to it opens the window, and closing the window puts it back. Nothing here touches the real
login entries, a speaker or a light: the registry is stood in for, and the Mac and Linux entries go to a temporary home."""

import asyncio
import plistlib
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from lightshow.studio import server, standby


class TestTheLoginEntry(unittest.TestCase):
    def test_from_source_on_windows_the_launcher_starts_it_with_no_console(self):
        cmd = standby.command("win32", frozen=False, root=r"C:\lss")
        self.assertTrue(cmd[0].lower().endswith("wscript.exe"))
        self.assertEqual(cmd[1:], [r"C:\lss\Light Show Studio.vbs", "--standby"])

    def test_a_downloaded_app_starts_itself_and_an_appimage_its_own_file(self):
        self.assertEqual(standby.command("win32", frozen=True, exe=r"C:\Apps\LSS\LightShowStudio.exe", env={}),
                         [r"C:\Apps\LSS\LightShowStudio.exe", "--standby"])
        self.assertEqual(standby.command("linux", frozen=True, exe="/tmp/.mount_x/LightShowStudio", env={"APPIMAGE": "/home/a/LSS.AppImage"}),
                         ["/home/a/LSS.AppImage", "--standby"])

    def test_on_a_mac_a_launch_agent_comes_and_goes(self):
        with tempfile.TemporaryDirectory() as home:
            standby.set_on(True, "darwin", home=home, env={}, cmd=["/Applications/LSS.app/Contents/MacOS/LSS", "--standby"])
            self.assertTrue(standby.is_on("darwin", home=home, env={}))
            with open(standby._mac_plist(home), "rb") as fh:
                plist = plistlib.load(fh)
            self.assertEqual(plist["ProgramArguments"][-1], "--standby")
            self.assertTrue(plist["RunAtLoad"])
            standby.set_on(False, "darwin", home=home, env={})
            self.assertFalse(standby.is_on("darwin", home=home, env={}))

    def test_on_linux_an_autostart_entry_comes_and_goes(self):
        with tempfile.TemporaryDirectory() as home:
            standby.set_on(True, "linux", home=home, env={}, cmd=["/home/a/My Apps/LSS.AppImage", "--standby"])
            with open(standby._linux_desktop(home, {}), encoding="utf-8") as fh:
                text = fh.read()
            self.assertIn('Exec="/home/a/My Apps/LSS.AppImage" --standby', text)
            standby.set_on(False, "linux", home=home, env={})
            self.assertFalse(standby.is_on("linux", home=home, env={}))

    def test_on_windows_it_is_one_value_under_run(self):
        reg = {}

        class Key:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        fake = SimpleNamespace(HKEY_CURRENT_USER="HKCU", REG_SZ=1, CreateKey=lambda root, path: Key(), OpenKey=lambda root, path: Key(),
                               SetValueEx=lambda k, name, _, kind, value: reg.__setitem__(name, value),
                               DeleteValue=lambda k, name: reg.pop(name) if name in reg else (_ for _ in ()).throw(FileNotFoundError()),
                               QueryValueEx=lambda k, name: (reg[name], 1) if name in reg else (_ for _ in ()).throw(OSError()))
        with mock.patch.dict(sys.modules, {"winreg": fake}):
            standby.set_on(True, "win32", cmd=[r"C:\Windows\System32\wscript.exe", r"C:\my lss\Light Show Studio.vbs", "--standby"])
            self.assertEqual(reg["Light Show Studio"], r'C:\Windows\System32\wscript.exe "C:\my lss\Light Show Studio.vbs" --standby')
            self.assertTrue(standby.is_on("win32"))
            standby.set_on(False, "win32")
            standby.set_on(False, "win32")                                     # (already gone: no error)
            self.assertFalse(standby.is_on("win32"))


def studio(on: bool, read_only: bool = False):
    """A Studio with just what the window's closing uses."""
    s = server.Studio.__new__(server.Studio)
    s.read_only, s.standby, s._resting, s.ws_clients, s.port = read_only, True, False, 0, 8799
    s.calls = []
    s._rest = mock.AsyncMock(side_effect=lambda why: s.calls.append("rest"))
    s._quit = mock.AsyncMock(side_effect=lambda why: s.calls.append("quit"))
    return s, mock.patch.object(server, "load_config", return_value={"party_standby": on})


class TestTheWindowClosing(unittest.TestCase):
    def test_always_ready_goes_back_to_the_background_once(self):
        s, cfg = studio(True)
        with cfg:
            asyncio.run(s._window_gone())
            asyncio.run(s._window_gone())                                       # the page's word and the watchdog's
        self.assertEqual(s.calls, ["rest"])

    def test_otherwise_it_quits_as_before(self):
        s, cfg = studio(False)
        with cfg:
            asyncio.run(s._window_gone())
        self.assertEqual(s.calls, ["quit"])

    def test_a_test_copy_is_never_always_ready(self):
        s, cfg = studio(True, read_only=True)
        with cfg:
            self.assertFalse(s.always_ready())

    def test_a_test_copy_never_touches_the_login_entry(self):
        s, cfg = studio(True, read_only=True)
        with cfg, mock.patch.object(standby, "set_on") as set_on:
            asyncio.run(s._standby_at_start(None))
        set_on.assert_not_called()

    def test_started_with_the_computer_but_switched_off_it_stops(self):
        s, cfg = studio(False)
        with cfg, mock.patch.object(standby, "set_on") as set_on:
            asyncio.run(s._standby_at_start(None))
        set_on.assert_called_once_with(False)                                   # the stale login entry goes
        self.assertEqual(s.calls, ["quit"])

    def test_the_window_opens_only_when_none_is_open(self):
        s, _ = studio(True)
        with mock.patch.object(server, "open_app_window", return_value=object()) as opened, \
                mock.patch.object(server, "give_window_identity"):
            s.ws_clients = 1
            s.show_window()
            opened.assert_not_called()
            s.ws_clients = 0
            s.show_window()
            opened.assert_called_once_with("http://127.0.0.1:8799/#editor")                 # on the live show


class TestBackInTheBackground(unittest.TestCase):
    """After the window closes, the next music played to it must start a party: the first cast after closing opened nothing."""

    def rest(self, playing):
        s = server.Studio.__new__(server.Studio)
        party = SimpleNamespace(player=SimpleNamespace(ready=True, track="t" if playing else None, paused=False),
                                hush=lambda: None, engine=None, _stop=lambda: None, _hushed=True, auto_armed=True)
        s.party, s.bulbstudio, s.homeassistant = party, SimpleNamespace(quit=lambda: None), SimpleNamespace(release=lambda: None)
        s.cast, s.space = SimpleNamespace(cast=None), SimpleNamespace(halt=lambda: None)
        with mock.patch("lightshow.studio.model_worker.kill_all"), mock.patch("builtins.print"):
            asyncio.run(s._rest("closed"))
        return party

    def test_with_nothing_playing_it_is_ready_at_once(self):
        self.assertTrue(self.rest(playing=False).auto_armed)

    def test_with_music_playing_it_waits_for_that_music_to_stop(self):
        self.assertFalse(self.rest(playing=True).auto_armed)


class TestMusicPlayedToItInTheBackground(unittest.TestCase):
    def test_a_party_started_by_spotify_opens_the_window(self):
        from lightshow.studio.party_service import PartyService
        shown = []
        svc = SimpleNamespace(engine=None, _last=lambda: {}, _fetch_on=lambda: False, _start=lambda body: None, auto_error="x",
                              studio=SimpleNamespace(cast=SimpleNamespace(cast=None), show_window=lambda: shown.append(1)), _connect_chosen_speaker=lambda body: None)
        PartyService._auto_start(svc)
        self.assertEqual((svc.auto_error, shown), ("", [1]))

    def started(self, last, chosen, connected=None):
        from lightshow.studio.party_service import PartyService
        cast = SimpleNamespace(cast=connected, name=connected or "", connects=[])
        cast.connect = lambda name: (cast.connects.append(name), setattr(cast, "cast", name), setattr(cast, "name", name))
        bodies = []
        svc = SimpleNamespace(engine=None, _last=lambda: dict(last), _fetch_on=lambda: False, _start=bodies.append, auto_error="",
                              load_config=lambda: {"party_cast_device": chosen},
                              studio=SimpleNamespace(cast=cast, show_window=lambda: None))
        svc._connect_chosen_speaker = lambda body: PartyService._connect_chosen_speaker(svc, body)
        PartyService._auto_start(svc)
        return cast.connects, bodies[0]["speakers"]

    def test_it_plays_on_the_speakers_picked_under_plays_on(self):
        self.assertEqual(self.started({"speakers": "cast"}, "Everywhere"), (["Everywhere"], "cast"))

    def test_speakers_already_connected_are_left_as_they_are(self):
        self.assertEqual(self.started({"speakers": "cast"}, "Everywhere", connected="Everywhere"), ([], "cast"))

    def test_this_computer_picked_connects_nothing(self):
        self.assertEqual(self.started({"speakers": "pc"}, "Everywhere"), ([], "pc"))

    def test_a_party_that_could_not_start_opens_nothing(self):
        from lightshow.studio.party_service import PartyService
        shown = []

        def fail(body):
            raise PermissionError("sign in to Spotify first")
        svc = SimpleNamespace(engine=None, _last=lambda: {}, _fetch_on=lambda: False, _start=fail, auto_error="",
                              studio=SimpleNamespace(cast=SimpleNamespace(cast=None), show_window=lambda: shown.append(1)), _connect_chosen_speaker=lambda body: None)
        PartyService._auto_start(svc)
        self.assertEqual(shown, [])
        self.assertIn("sign in", svc.auto_error)


class TestUpdatedAtLogin(unittest.TestCase):
    def test_the_new_version_opens_hidden_again(self):
        from lightshow.studio import updates
        self.assertIn('L.exe" studio --standby --no-update', updates.windows_script("up.exe", r"C:\L.exe", "log", ("studio", "--standby", "--no-update")))
        self.assertIn("--args studio --standby --no-update", updates.mac_script("up.dmg", "/Applications/L.app", ("studio", "--standby", "--no-update")))
        self.assertIn('L.exe" studio --no-update', updates.windows_script("up.exe", r"C:\L.exe", "log"))      # opened by hand: a window


if __name__ == "__main__":
    unittest.main()
