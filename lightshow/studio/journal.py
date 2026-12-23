"""What is kept to find out afterwards why something went wrong, however the studio ended.

studio.log          everything the studio says, each line with its date and time, on disk as it is said
logs/party-*.csv    each party second by second: where Spotify, the room and the speakers were
logs/running-<port> there while a studio runs: still there at the next start, the last one never closed properly

Every line is written out at once, so a studio that is killed, crashes or loses its power loses a second at most.
"""

from __future__ import annotations

import csv
import faulthandler
import io
import os
import sys
import threading
import time

from ..appdirs import data_dir

KEEP_PARTIES = 30


def log_dir() -> str:
    d = os.path.join(data_dir(), "logs")
    os.makedirs(d, exist_ok=True)
    return d


# ------------------------------------------------------------------ studio.log
class Stamped(io.TextIOBase):
    """A log file whose every line begins with when it was written."""

    def __init__(self, fh):
        self.fh, self.fresh, self.lock = fh, True, threading.Lock()

    def write(self, text: str) -> int:
        with self.lock:
            stamp, out = time.strftime("%Y-%m-%d %H:%M:%S "), []
            for part in text.splitlines(keepends=True):
                out.append(stamp + part if self.fresh and part.strip() else part)
                self.fresh = part.endswith("\n")
            self.fh.write("".join(out))
        return len(text)

    def flush(self) -> None:
        self.fh.flush()

    def fileno(self) -> int:
        return self.fh.fileno()

    def writable(self) -> bool:
        return True

    @property
    def encoding(self) -> str:
        return self.fh.encoding


def open_log(path: str) -> Stamped:
    """studio.log, for a studio with no console: what it prints, and where it was if Python itself crashes."""
    fh = open(path, "a", encoding="utf-8", buffering=1)
    try:
        faulthandler.enable(file=fh)
    except Exception:  # noqa: BLE001 - a log without crash traces is still a log
        pass
    return Stamped(fh)


# ------------------------------------------------------------- how the last one ended
def _marker(port: int) -> str:
    return os.path.join(log_dir(), f"running-{port}")


def started(port: int) -> None:
    """This studio runs from here on. Says so if the last one on this port never closed."""
    try:
        path = _marker(port)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                since = fh.read().strip()
            print(f"The last studio (started {since}) never closed properly: it was ended by force, it crashed, or the computer went off.")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S"))
    except OSError:
        pass


def closed(port: int) -> None:
    print("studio closed")
    try:
        os.remove(_marker(port))
    except OSError:
        pass
    try:
        sys.stdout.flush()
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------- a party's record
COLUMNS = ("time", "spotify_song", "spotify_at", "paused", "room_song", "room_at", "behind", "speaker", "stream", "speaker_at",
           "reported_at", "report_age", "in_hand", "cut_out", "volume")


def party_row(engine, capture=None) -> dict:
    """Where everything is now. Nothing here waits for the party's lock: a party stuck on a speaker that does not
    answer is when this is wanted most."""
    out, np_ = engine.output, engine.now
    row = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "paused": int(bool(engine.gate.paused)), "behind": round(engine.delay(), 2)}
    if np_ is not None and np_.track is not None:
        row["spotify_song"] = np_.track.label
        row["spotify_at"] = round(np_.progress + (engine.clock() - np_.fetched_at if np_.playing else 0.0), 1)
    rc = engine.room_capture_time()
    rt = engine.track_at(rc) if rc is not None else None
    if rt is not None:
        row["room_song"], row["room_at"] = rt.track.label, round(rc - rt.start, 1)
    stream = out.stream
    row["stream"], row["speaker_at"] = getattr(out, "sid", ""), round(out.position(), 2)
    if stream is not None:
        row["in_hand"] = round(stream.sent / stream.relay.sr - out.position(), 1)
    cast = getattr(out, "cast", None)
    if cast is not None:
        row["speaker"] = getattr(cast, "state", "")
        row["reported_at"] = round(getattr(cast, "reported", 0.0), 2)
        row["report_age"] = round(time.monotonic() - getattr(cast, "last_at", 0.0), 1)
        row["volume"] = cast.status().get("volume")
    if capture is not None:
        row["cut_out"] = round(getattr(capture, "filled", 0.0), 2)
    return row


def record_party(engine, running, capture=None, every: float = 1.0, folder: str | None = None) -> str | None:
    """Keep the party's record, a row a second, until running() says it is over. Returns the file's path."""
    folder = folder or log_dir()
    path = os.path.join(folder, time.strftime("party-%Y%m%d-%H%M%S.csv"))
    try:
        for old in sorted(f for f in os.listdir(folder) if f.startswith("party-") and f.endswith(".csv"))[:-(KEEP_PARTIES - 1)]:
            os.remove(os.path.join(folder, old))
        with open(path, "w", encoding="utf-8", newline="", buffering=1) as fh:
            w = csv.DictWriter(fh, COLUMNS, restval="")
            w.writeheader()
            while running():
                try:
                    w.writerow(party_row(engine, capture))
                except OSError:
                    raise
                except Exception:  # noqa: BLE001 - between two songs, two streams: the next second is kept
                    pass
                time.sleep(every)
    except OSError as e:                                       # a full disk: the party plays on
        print(f"[party] its record could not be kept ({e})")
        return None
    return path
