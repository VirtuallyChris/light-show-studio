"""A speaker someone cast to from Spotify is theirs: the studio never pauses, stops or plays over it."""
import unittest
from types import SimpleNamespace

from lightshow.studio.cast import CastManager


class FakeChromecast:
    def __init__(self, app_id):
        self.status = SimpleNamespace(app_id=app_id, volume_level=0.4, volume_muted=False)
        self.calls = []
        mc = SimpleNamespace(pause=lambda: self.calls.append("pause"), play=lambda: self.calls.append("play"),
                             stop=lambda: self.calls.append("stop"))
        self.media_controller = mc

    def disconnect(self, timeout=None):
        self.calls.append("disconnect")


class TestTakenSpeaker(unittest.TestCase):
    def manager(self, app_id):
        m = CastManager(None)
        m.cast = FakeChromecast(app_id)
        m.state = "PLAYING"
        return m

    def test_the_studio_stream_and_a_group_member_are_ours(self):
        for app in ("CC1AD845", "705D30C6", None, "E8C28D3C"):
            self.assertFalse(self.manager(app).taken(), app)

    def test_spotify_on_the_speaker_is_left_alone(self):
        m = self.manager("CC32E753")                                  # Spotify, cast from a phone
        self.assertTrue(m.taken())
        c = m.cast
        m.pause(); m.resume(); m.stop()
        released = []
        m.on_release = lambda: released.append(1)
        m.disconnect()
        self.assertEqual(c.calls, ["disconnect"])                     # only let go of: its music plays on

    def test_the_studio_own_stream_is_stopped_when_it_lets_go(self):
        m = self.manager("CC1AD845")
        c = m.cast
        m.disconnect()
        self.assertEqual(c.calls, ["stop", "disconnect"])


if __name__ == "__main__":
    unittest.main()
