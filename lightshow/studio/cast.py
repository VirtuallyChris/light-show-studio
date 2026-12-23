"""Google Cast playback for the studio.

Plays a project's audio on a Cast device or speaker group (the studio serves
the file over HTTP) and reports the speakers' playback position so the light
show can follow what is actually being heard. Cast adds a second or two of
buffering and its own clock, so the position comes from the device's status
messages, extrapolated between them, rather than from the browser.
"""

from __future__ import annotations

import os
import threading
import time

from . import audiotrim

# What may be running on a speaker the studio plays on: nothing, the backdrop, or the Default Media Receiver
# (the studio's own stream plays in it). A speaker playing as part of a group (Everywhere) shows the
# receiver as 705D30C6, the group itself CC1AD845. Anything else (Spotify, YouTube...) is someone else casting.
OURS_OR_IDLE = {None, "", "E8C28D3C", "CC1AD845", "705D30C6"}

# A speaker's word on its position can only come late (Wi-Fi, a busy speaker), never early: up to 3.6 s late, and
# differently each second, on 2026-12-22. So the furthest along of the last few seconds' reports is believed.
REPORTS_S = 8.0          # how long a report counts: a real stall the speaker never mentioned shows after this
MOVED_S = 5.0            # further back than this is not lateness: the speaker was moved (a seek on a phone)
ANSWERS_S = 3.0          # no report for this long (asked every second): the speaker is not answering

CONTENT_TYPES = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".flac": "audio/flac", ".ogg": "audio/ogg",
                 ".m4a": "audio/mp4", ".aiff": "audio/aiff", ".aif": "audio/aiff", ".opus": "audio/ogg"}


_CONNECTING = threading.Lock()


def _wait(c, timeout: float) -> None:
    """Connects to a speaker, or waits for the connection being made. pychromecast starts it without a lock: two callers
    at once (the volumes on the phone remote and a room being muted) ended its thread as it began, and that speaker could not be
    reached again until the studio was restarted."""
    with _CONNECTING:
        sc = getattr(c, "socket_client", None)
        if sc is not None and not sc.is_alive():
            sc.start()
    c.wait(timeout=timeout)


class CastManager:
    def __init__(self, interface_ip: str | None):
        self.interface_ip = interface_ip
        self.lock = threading.Lock()
        self.zc = None
        self.browser = None
        self.casts: list = []
        self.cast = None
        self.name = ""
        self.last_time = 0.0       # position reported by the device
        self.last_at = 0.0         # monotonic time of that report
        self.state = "IDLE"
        self.duration = 0.0
        self.media_url = ""
        self._poller = None
        self._stop_poll = threading.Event()
        self.base = 0.0            # where in the song the current stream begins
        self.media_path = ""       # local file behind the stream, for reloading at a new point
        self.media_root = ""       # stream URL without its start parameter
        self.title = ""
        self.reported = 0.0        # the speaker's last word on its position, as it said it (journal.py)
        self._reports: list = []   # (when it came, its position minus that) of the last REPORTS_S, while playing
        self._playing_since = None # when the first of an unbroken run of them came
        self.on_release = None     # called when the studio lets go of the speakers (Rooms.unmute_all)
        self.on_connect = None     # called when it takes them (Rooms.sync_speakers: rooms already off go quiet)

    # -- discovery -----------------------------------------------------------------
    def discover(self, timeout: float = 5.0) -> list[dict]:
        """Every speaker and group on the network. One discovery runs for the studio's whole life and keeps
        listening; a look after the first only reads what it has heard, and a speaker already known keeps its
        connection. (Looking again used to stop the last discovery, and pychromecast's stop_discovery() closes
        the Zeroconf that every speaker found by it reconnects through: with the Party screen asking every
        20 s, the speaker playing the party lost its connection and could not get it back, and a new
        connection to every speaker was opened at each look.)"""
        import pychromecast
        import zeroconf
        from pychromecast.discovery import CastBrowser, SimpleCastListener

        with self.lock:
            if self.zc is None:
                self.zc = zeroconf.Zeroconf(interfaces=[self.interface_ip]) if self.interface_ip else zeroconf.Zeroconf()
            if self.browser is None:
                self.browser = CastBrowser(SimpleCastListener(), self.zc)
                self.browser.start_discovery()
                time.sleep(timeout)                      # the first look: whatever answers in this time
            self.casts = self._reconcile(self.browser.devices, pychromecast.get_chromecast_from_cast_info)
        out = []
        for c in self.casts:
            i = c.cast_info
            out.append({"name": i.friendly_name, "model": i.model_name, "type": i.cast_type, "host": i.host})
        out.sort(key=lambda d: (d["type"] != "group", d["name"].lower()))
        return out

    def _reconcile(self, devices: dict, make) -> list:
        """The speakers discovery knows now (devices: uuid -> CastInfo), each the object already made for it while
        its connection lives, a new one if new or let go (disconnect()). One that left the network is let go,
        unless it is the speaker being cast to."""
        known = {str(c.uuid): c for c in self.casts}
        out = []
        for uuid, info in list(devices.items()):
            c = known.pop(str(uuid), None)
            if c is None or c.socket_client.stop.is_set():
                c = make(info, self.zc)
            out.append(c)
        for c in known.values():
            if c is not self.cast:
                try:
                    c.disconnect(timeout=0)
                except Exception:  # noqa: BLE001 - it is gone anyway
                    pass
        return out

    # -- connection ------------------------------------------------------------------
    @staticmethod
    def _answered(c) -> bool:
        sc = getattr(c, "socket_client", None)
        return c.status is not None and bool(getattr(sc, "is_connected", True))

    def _live(self, c):
        """This speaker, or its new object when the studio let this one go: a connection that ended cannot be started
        again (connecting twice in a row to the same speaker failed until the next look at the network)."""
        sc = getattr(c, "socket_client", None)
        stop = getattr(sc, "stop", None)
        if stop is None or not stop.is_set():
            return c
        self.discover()
        name = c.cast_info.friendly_name
        return next((x for x in self.casts if x.cast_info.friendly_name == name), c)

    def connect(self, name: str) -> dict:
        if not self.casts:
            self.discover()
        target = next((c for c in self.casts if c.cast_info.friendly_name.lower() == name.lower()), None)
        if target is None:
            raise LookupError(f"no Cast device named {name!r}")
        self.disconnect()
        target = self._live(target)
        _wait(target, 10)
        if not self._answered(target):
            # A group lives on whichever of its speakers leads it, and that can change (a speaker
            # rejoining Wi-Fi); the address found earlier may be stale. Look again, once.
            try:
                target.disconnect(timeout=2)
            except Exception:  # noqa: BLE001
                pass
            self.discover()
            target = next((c for c in self.casts if c.cast_info.friendly_name.lower() == name.lower()), None)
            if target is None:
                raise LookupError(f"{name} is not on the network right now (a speaker in it may be off or rejoining Wi-Fi)")
            _wait(target, 10)
            if not self._answered(target):
                try:
                    target.disconnect(timeout=2)
                except Exception:  # noqa: BLE001
                    pass
                raise ConnectionError(f"{name} is not answering (a speaker in it may be off or on weak Wi-Fi)")
        self.cast = target
        self.name = target.cast_info.friendly_name
        mc = target.media_controller
        mc.register_status_listener(self)
        self._stop_poll.clear()
        self._poller = threading.Thread(target=self._poll, daemon=True)
        self._poller.start()
        if callable(self.on_connect):
            threading.Thread(target=self.on_connect, daemon=True).start()
        return self.status()

    def taken(self) -> bool:
        """Another app has the speaker now: Spotify (or YouTube...) was cast to it from a phone. The studio's
        stream is gone, and the speaker is theirs: never paused, stopped or played over (it re-cast over Spotify
        the moment the user picked the speakers in Spotify, 2026-12-13)."""
        st = getattr(self.cast, "status", None) if self.cast is not None else None
        return st is not None and getattr(st, "app_id", None) not in OURS_OR_IDLE

    def disconnect(self) -> None:
        self._stop_poll.set()
        taken = self.taken()
        cast, self.cast = self.cast, None     # detach first so status() and the poller see it gone
        if cast is not None and not taken:    # (someone else's music there plays on)
            try:
                cast.media_controller.stop()
                time.sleep(0.3)                # let the stop reach the speaker before dropping the socket
            except Exception:  # noqa: BLE001
                pass
        if cast is not None:
            try:
                cast.disconnect(timeout=3)
            except Exception:  # noqa: BLE001
                pass
        self.name = ""
        self.state = "IDLE"
        self.media_url = self.media_path = self.media_root = ""
        self.base = 0.0
        if cast is not None and callable(self.on_release):      # the speakers are no longer the studio's
            threading.Thread(target=self.on_release, daemon=True).start()

    # -- pychromecast status listener --------------------------------------------------
    def new_media_status(self, status) -> None:
        # Times reported by the device count from the start of the stream it was
        # given, which begins at self.base seconds into the song.
        # A late word about the stream before this one (each party stream has its own address): its position, minutes in,
        # put back over the new one's 0 made a doorbell look long over at once, and its lights were skipped (the user)
        cid = getattr(status, "content_id", None)
        if cid and self.media_url and cid != self.media_url:
            since = self.__dict__.setdefault("_other_since", time.monotonic())
            if time.monotonic() - since < 5.0:          # (5 s of nothing else: the speaker's own way of writing ours)
                return
        self.__dict__.pop("_other_since", None)
        state = status.player_state or "IDLE"
        when = float(status.current_time or 0.0)
        if state in ("IDLE", "UNKNOWN") and when <= 0.01:
            # The session ended; it did not rewind. Keep the position so playback
            # can be picked up where it stopped.
            self.state = state
            return
        now, self.reported = time.monotonic(), when
        if state == "PLAYING":
            when = self._furthest(when, now)
        else:
            self._forget_reports()
        self.last_time = when
        self.last_at = now
        self.state = state
        if not self.duration and status.duration:
            self.duration = float(status.duration) + self.base

    def _furthest(self, when: float, now: float) -> float:
        """Where the speaker is now, from this report and those just before it (REPORTS_S)."""
        ahead = when - now
        if self._reports and max(a for _, a in self._reports) - ahead > MOVED_S:
            self._forget_reports()
        self._reports = [(t, a) for t, a in self._reports if now - t <= REPORTS_S] + [(now, ahead)]
        if self._playing_since is None:
            self._playing_since = now
        best = max(a for _, a in self._reports)
        return when if best <= ahead else best + now

    def _forget_reports(self) -> None:
        self._reports, self._playing_since = [], None

    def answering(self) -> bool:
        """Has the speaker said where it is lately? If not, its position is only a guess that it plays on."""
        return time.monotonic() - self.last_at <= ANSWERS_S

    def load_media_failed(self, item, error_code) -> None:
        self.state = f"ERROR {error_code}"

    def _poll(self) -> None:
        """Ask the device for a status message every second so drift stays small."""
        while not self._stop_poll.wait(1.0):
            cast = self.cast
            if cast is None:
                break
            try:
                cast.media_controller.update_status()
            except Exception:  # noqa: BLE001
                pass

    # -- transport ---------------------------------------------------------------------
    def play(self, url: str, path: str, title: str, start: float = 0.0) -> dict:
        if self.cast is None:
            raise RuntimeError("not connected to a Cast device")
        self.media_root, self.media_path, self.title = url, path, title
        self.duration = audiotrim.total_duration(path)
        return self._load(start)

    def _load(self, start: float) -> dict:
        """Hand the speaker a stream that already begins where we want it.

        The speaker is never asked to seek: it plays what it is given from the
        top. That makes its delay a fixed property of the speaker rather than
        something that changes with every start position.
        """
        if self.cast is None:
            raise RuntimeError("not connected to a Cast device")
        exact = audiotrim.exact_start(self.media_path, max(0.0, start))
        sep = "&" if "?" in self.media_root else "?"
        url = self.media_root if exact <= 0 else f"{self.media_root}{sep}start={exact:.4f}"
        ctype = CONTENT_TYPES.get(os.path.splitext(self.media_path)[1].lower(), "audio/mpeg")
        self.media_url, self.base = url, exact
        self._forget_reports()
        mc = self.cast.media_controller
        mc.play_media(url, ctype, title=self.title, autoplay=True)
        mc.block_until_active(timeout=15)
        self.last_time, self.last_at, self.state = 0.0, time.monotonic(), "BUFFERING"
        return self.status()

    def play_stream(self, url: str, content_type: str, title: str) -> dict:
        """Play an endless live stream (the party's relay) rather than a file.

        There is nothing to seek in and no length; the position the speaker
        reports is simply how much of the stream it has played.
        """
        if self.cast is None:
            raise RuntimeError("not connected to a Cast device")
        self.media_root = self.media_path = ""
        self.media_url, self.title, self.base, self.duration = url, title, 0.0, 0.0
        # (from here on: with the last stream's position still up, a speaker asking twice for this one looked like one
        # that had lost it)
        self._forget_reports()
        self.last_time, self.last_at, self.state = 0.0, time.monotonic(), "BUFFERING"
        mc = self.cast.media_controller
        mc.play_media(url, content_type, title=title, stream_type="LIVE", autoplay=True)
        mc.block_until_active(timeout=15)
        self.last_time, self.last_at, self.state = 0.0, time.monotonic(), "BUFFERING"
        return self.status()

    def pause(self) -> dict:
        if self.cast is not None and not self.taken():
            self.cast.media_controller.pause()
        return self.status()

    def resume(self) -> dict:
        if self.cast is None or self.taken():
            return self.status()
        # A session the speaker dropped while paused cannot be resumed, only reloaded.
        if self.state not in ("PLAYING", "PAUSED", "BUFFERING") and self.media_path:
            return self._load(self.base + self.last_time)
        self.cast.media_controller.play()
        return self.status()

    def seek(self, t: float) -> dict:
        """Start a new stream at t rather than asking the speaker to find it."""
        t = max(0.0, t)
        if self.cast is None or not self.media_path:
            self._forget_reports()
            self.last_time, self.last_at, self.base = 0.0, time.monotonic(), t
            return self.status()
        return self._load(t)

    def stop(self) -> dict:
        if self.cast is not None and not self.taken():
            try:
                self.cast.media_controller.stop()
            except Exception:  # noqa: BLE001
                pass
        self.state = "IDLE"
        self._forget_reports()
        self.base, self.last_time, self.last_at = 0.0, 0.0, time.monotonic()
        return self.status()

    def set_volume(self, level: float) -> dict:
        if self.cast is not None:
            self.cast.set_volume(max(0.0, min(1.0, level)))
        return self.status()

    # -- every speaker's own volume (the phone remote's settings) ----------------------------------
    def _device(self, name: str):
        if not self.casts:
            self.discover()
        c = next((c for c in self.casts if c.cast_info.friendly_name == name), None)
        if c is not None and not self._answered(c):
            c = self._live(c)
            _wait(c, 3)                            # a socket of its own; reading a volume plays nothing
        return c

    def device_volumes(self) -> list[dict]:
        """Every speaker and group on the network with its volume (0..1), groups first."""
        if not self.casts:
            self.discover()
        out = []
        for c in list(self.casts):
            i = c.cast_info
            vol = None
            try:
                if not self._answered(c):
                    _wait(c, 3)
                if c.status is not None:
                    vol = round(float(c.status.volume_level), 2)
            except Exception:  # noqa: BLE001 - a speaker that does not answer just shows no level
                pass
            out.append({"name": i.friendly_name, "type": i.cast_type, "model": i.model_name, "volume": vol})
        out.sort(key=lambda d: (d["type"] != "group", d["name"].lower()))
        return out

    def is_group(self, name: str | None) -> bool:
        """Is this a speaker group (by name; None: the one being cast to)?"""
        try:
            c = self._device(name) if name else self.cast
            return c is not None and getattr(c.cast_info, "cast_type", "") == "group"
        except Exception:  # noqa: BLE001
            return False

    def muted_speakers(self) -> set[str]:
        """The speakers (not groups) muted right now, of those that answer."""
        out = set()
        for c in list(self.casts):
            try:
                if getattr(c.cast_info, "cast_type", "") != "group" and self._answered(c) and c.status.volume_muted:
                    out.add(c.cast_info.friendly_name)
            except Exception:  # noqa: BLE001
                pass
        return out

    def is_muted(self, name: str) -> bool:
        try:
            c = self._device(name)
            return bool(c is not None and c.status is not None and c.status.volume_muted)
        except Exception:  # noqa: BLE001
            return False

    def mute_again(self, names, wait_s: float = 1.5, sleep=time.sleep) -> list[str]:
        """After a group's volume moved: the speakers that were muted before it and are not now, muted again
        (a speaker muted, by hand or by its room, stays muted when its group's volume changes: the user)."""
        sleep(wait_s)
        did = []
        for name in names:
            try:
                c = self._device(name)
                if c is not None and c.status is not None and not c.status.volume_muted:
                    c.set_volume_muted(True)
                    did.append(name)
            except Exception:  # noqa: BLE001
                pass
        return did

    def set_device_volume(self, name: str, level: float) -> dict:
        c = self._device(name)
        if c is None:
            raise ValueError(f"no speaker called {name!r}")
        c.set_volume(max(0.0, min(1.0, float(level))))
        return {"name": name, "volume": round(max(0.0, min(1.0, float(level))), 2)}

    def status(self) -> dict:
        playing = self.state == "PLAYING"
        pos = self.base + self.last_time + (time.monotonic() - self.last_at if playing else 0.0)
        vol = None
        if self.cast is not None and self.cast.status is not None:
            vol = round(float(self.cast.status.volume_level), 2)
        return {"connected": self.cast is not None, "device": self.name, "state": self.state, "position": round(pos, 3),
                "duration": self.duration, "volume": vol, "media_url": self.media_url,
                "playing_for": round(time.monotonic() - self._playing_since, 1) if playing and self._playing_since is not None else 0.0}
