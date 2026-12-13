"""The icon in the notification area (tray.py): Windows only, and the studio runs on without it."""
import unittest
from unittest import mock

from lightshow.studio import tray


class TestTheTrayIcon(unittest.TestCase):
    def test_none_off_windows(self):
        with mock.patch("sys.platform", "darwin"):
            self.assertIsNone(tray.start(lambda: None, lambda: None))

    def test_without_pystray_the_studio_runs_on(self):
        with mock.patch("sys.platform", "win32"), mock.patch.dict("sys.modules", {"pystray": None}):
            self.assertIsNone(tray.start(lambda: None, lambda: None))

    def test_stopping_none_is_fine(self):
        tray.stop(None)


if __name__ == "__main__":
    unittest.main()
