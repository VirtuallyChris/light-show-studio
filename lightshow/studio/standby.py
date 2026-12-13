"""Always ready: the studio starts with the computer, hidden, so Light Show Studio is always in Spotify's list of
devices. Playing to it starts the party and opens the window; closing the window puts the studio back in the
background instead of quitting (server.py). config.json party_standby turns it on, and this module keeps the
login entry that starts it in step with that setting:

    Windows   HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run, value "Light Show Studio"
    macOS     ~/Library/LaunchAgents/com.lightshowstudio.standby.plist
    Linux     ~/.config/autostart/light-show-studio.desktop

Each starts `studio --standby` (from source through the launcher next to the code, or the downloaded app itself)."""

from __future__ import annotations

import ntpath
import os
import plistlib
import sys

from ..appdirs import FROZEN, SOURCE_ROOT

NAME = "Light Show Studio"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
MAC_LABEL = "com.lightshowstudio.standby"


def command(plat: str = sys.platform, frozen: bool = FROZEN, exe: str | None = None, root: str = SOURCE_ROOT,
            env: dict | None = None) -> list[str]:
    """What the login entry runs."""
    env = os.environ if env is None else env
    if frozen:
        # an AppImage runs from a folder mounted for this run only: the file the user downloaded starts it again
        return [env.get("APPIMAGE") or exe or sys.executable, "--standby"]
    if plat == "win32":                                   # no console window: the launcher starts pythonw
        return [os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "wscript.exe"),
                ntpath.join(root, "Light Show Studio.vbs"), "--standby"]
    py = os.path.join(root, ".venv", "bin", "python")
    return [py if os.path.exists(py) else (exe or sys.executable), "-m", "lightshow", "studio", "--standby"]


def _quote(cmd: list[str]) -> str:
    return " ".join(f'"{c}"' if (" " in c or not c) else c for c in cmd)


def _mac_plist(home: str) -> str:
    return os.path.join(home, "Library", "LaunchAgents", MAC_LABEL + ".plist")


def _linux_desktop(home: str, env: dict) -> str:
    base = env.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
    return os.path.join(base, "autostart", "light-show-studio.desktop")


def is_on(plat: str = sys.platform, home: str | None = None, env: dict | None = None) -> bool:
    """Is there a login entry, made by this app?"""
    home, env = home or os.path.expanduser("~"), os.environ if env is None else env
    if plat == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                winreg.QueryValueEx(k, NAME)
            return True
        except OSError:
            return False
    if plat == "darwin":
        return os.path.exists(_mac_plist(home))
    return os.path.exists(_linux_desktop(home, env))


def set_on(on: bool, plat: str = sys.platform, home: str | None = None, env: dict | None = None,
           cmd: list[str] | None = None) -> None:
    """Make (or remove) the login entry. Made again each time, so it follows the app when it moves or updates."""
    home, env = home or os.path.expanduser("~"), os.environ if env is None else env
    cmd = cmd or command(plat, env=env)
    if plat == "win32":
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            if on:
                winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, _quote(cmd))
            else:
                try:
                    winreg.DeleteValue(k, NAME)
                except OSError:
                    pass
        return
    path = _mac_plist(home) if plat == "darwin" else _linux_desktop(home, env)
    if not on:
        try:
            os.remove(path)
        except OSError:
            pass
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    if plat == "darwin":
        with open(tmp, "wb") as fh:
            plistlib.dump({"Label": MAC_LABEL, "ProgramArguments": cmd, "RunAtLoad": True,
                           "WorkingDirectory": SOURCE_ROOT if not FROZEN else home, "ProcessType": "Interactive"}, fh)
    else:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write("[Desktop Entry]\nType=Application\nName=Light Show Studio\n"
                     f"Comment=Ready when you play to Light Show Studio from Spotify\nExec={_quote(cmd)}\n"
                     f"Path={SOURCE_ROOT if not FROZEN else home}\nTerminal=false\nNoDisplay=true\nX-GNOME-Autostart-enabled=true\n")
    os.replace(tmp, path)


def sync(cfg: dict, log=print) -> None:
    """The login entry as the setting says (at every start: the app may have moved or been updated)."""
    try:
        set_on(bool(cfg.get("party_standby")))
    except Exception as e:  # noqa: BLE001 - shown as off; the studio works the same
        log(f"[standby] could not {'add' if cfg.get('party_standby') else 'remove'} the login entry: {type(e).__name__}: {e}")
