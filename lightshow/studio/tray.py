"""The studio's icon in the Windows notification area (the system tray), while it runs: with Always ready on it
waits there unseen, and this is how to open it or quit it for good. A click opens the window; right-click has
Open and Quit. Quit stops it until the next sign-in (Always ready stays on).

Windows only for now (pystray): a Mac menu-bar item needs the main thread, which the server has."""
from __future__ import annotations

import os
import sys
import threading

ICON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "icon.ico")


def start(open_window, quit_app):
    """The icon, on its own thread; None where there is none (not Windows, or pystray missing)."""
    if sys.platform != "win32":
        return None
    try:
        import pystray
        from PIL import Image
        image = Image.open(ICON)
    except Exception as e:  # noqa: BLE001 - the studio runs without it
        print(f"[tray] no icon: {type(e).__name__}: {e}")
        return None

    def quit_(icon, item):
        icon.stop()
        quit_app()

    menu = pystray.Menu(pystray.MenuItem("Open Light Show Studio", lambda icon, item: open_window(), default=True),
                        pystray.MenuItem("Quit", quit_))
    icon = pystray.Icon("Light Show Studio", image, "Light Show Studio", menu)
    threading.Thread(target=icon.run, daemon=True, name="tray").start()
    return icon


def stop(icon) -> None:
    if icon is not None:
        try:
            icon.stop()
        except Exception:  # noqa: BLE001 - going anyway
            pass
