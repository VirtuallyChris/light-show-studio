"""Rooms: which lights and speakers stand where, and which rooms the party is in right now.

A room switched off (karaoke in the living room while beer pong goes on in the game room) leaves
the show: its lights fade back over FADE_S seconds to how they were before the show took them, and
its speakers go muted at once. Switched on again, the lights fade back in and the speakers unmute.

The speakers are never faded: a Google speaker chimes at every volume change, so a fade was a run of
beeps. Muting and unmuting is one change each. A speaker's own level is kept as it is: the Party
phone remote's slider still shows, and still sets, the level it plays at once the room is back (a level set
while muted is only kept, as setting a level unmutes a Google speaker). The levels of the speakers a
room muted are kept in config.json (room_muted), so only those are ever unmuted, and a studio that
quits unmutes them on the way out.
"""

from __future__ import annotations

import itertools
import re
import threading
import time
import uuid

FADE_S = 5.0                                        # the lights' fade; speakers mute and unmute at once
from .cast import OURS_OR_IDLE  # noqa: E402 - what may run on a speaker the studio touches (cast.py)


def clean(rooms) -> list[dict]:
    """Rooms as saved: a name, on or off, and their lights (by MAC or device id) and speakers (by
    name). A light or a speaker stands in one room only: the first that claims it keeps it. "map": false
    leaves a room off the house map (a room away from the party, say an office with a test strip)."""
    out, lights_seen, speakers_seen, ids = [], set(), set(), set()
    for r in rooms if isinstance(rooms, list) else []:
        if not isinstance(r, dict):
            continue
        rid = str(r.get("id") or "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", rid) or rid in ids:
            rid = uuid.uuid4().hex[:10]
        ids.add(rid)
        lights = [str(k) for k in r.get("lights") or [] if k and str(k) not in lights_seen]
        speakers = [str(s) for s in r.get("speakers") or [] if s and str(s) not in speakers_seen]
        lights_seen |= set(lights)
        speakers_seen |= set(speakers)
        name = str(r.get("name") or "").strip()[:40] or f"Room {len(out) + 1}"
        out.append({"id": rid, "name": name, "on": bool(r.get("on", True)), "lights": lights, "speakers": speakers,
                    **({} if r.get("map", True) else {"map": False})})
    return out


class Rooms:
    def __init__(self, load_config, save_config, cast=None, touch: bool = True):
        self.load_config, self.save_config = load_config, save_config
        self.cast = cast                                 # the CastManager: finds speakers by name
        self.touch = touch                               # False on a test copy: never touches a speaker
        self.lock = threading.Lock()
        self.gen: dict[str, int] = {}                    # speaker -> the change it is on (a newer one ends an older)
        self._numbers = itertools.count(1)               # each change its own number, never used again
        self._out: dict[str, bool] = {}                  # speaker -> what was last asked of it: muted (True) or not
        self.errors: dict[str, str] = {}
        self._off_seen: dict[str, int] = {}              # keep_levels: looks in a row each speaker was off its kept level
        self._set_at: dict[str, float] = {}              # when each was last sent its level again
        self._sent_at: dict[str, float] = {}             # when the studio last set each one
        self.quiet: set[str] = set()                     # muted for the rest of this party (quiet_after_check)
        self.on_change = None                            # rooms switched here: the server brings the lights in line

    # -- the rooms --------------------------------------------------------------------------------
    def list(self) -> list[dict]:
        return clean(self.load_config().get("rooms", []))

    @staticmethod
    def merge(now: list[dict], was: list[dict], new: list[dict]) -> list[dict]:
        """The rooms as a page sent them, but only what it changed (`was`: as it had them): a page left open for hours
        put back every room switched, renamed or added elsewhere since."""
        had, have, out = {r["id"]: r for r in was}, {r["id"]: r for r in now}, []
        moved = {"lights": set(), "speakers": set()}           # what this page put in a room: out of any other
        for r in new:
            if r["id"] not in had:                             # added on the page
                out.append(r)
                for k in moved:
                    moved[k] |= set(r[k])
            elif r["id"] in have:                              # (else deleted elsewhere since: gone)
                before, cur = had[r["id"]], dict(have[r["id"]])
                for k in ("name", "on", "map"):
                    if r.get(k) != before.get(k):
                        cur.pop(k, None)
                        if k in r:
                            cur[k] = r[k]
                for k in moved:
                    put, taken = [x for x in r[k] if x not in before[k]], set(before[k]) - set(r[k])
                    cur[k] = [x for x in cur[k] if x not in taken and x not in put] + put
                    moved[k] |= set(put)
                out.append({**cur, "_put": {k: [x for x in r[k] if x not in before[k]] for k in moved}})
        out += [r for r in now if r["id"] not in had and all(r["id"] != o["id"] for o in out)]     # (added elsewhere)
        for r in out:
            put = r.pop("_put", None) or ({k: r[k] for k in moved} if r["id"] not in have else {k: [] for k in moved})
            for k in moved:
                r[k] = [x for x in r[k] if x not in moved[k] or x in put[k]]
        return out

    def replace(self, rooms, was=None) -> list[dict]:
        with self.lock:
            cfg = self.load_config()
            cfg["rooms"] = clean(rooms if was is None else self.merge(clean(cfg.get("rooms", [])), clean(was), clean(rooms)))
            self.save_config(cfg)
            return cfg["rooms"]

    def set_on(self, rid: str, on: bool) -> list[dict]:
        with self.lock:
            cfg = self.load_config()
            rooms = clean(cfg.get("rooms", []))
            for r in rooms:
                if r["id"] == rid:
                    r["on"] = bool(on)
            cfg["rooms"] = rooms
            self.save_config(cfg)
            return rooms

    def off_light_keys(self) -> set[str]:
        return {k for r in self.list() if not r["on"] for k in r["lights"]}

    # -- the speakers -------------------------------------------------------------------------------
    def muted(self) -> dict[str, float]:
        """The speakers a room has muted, with the level each is set to (and plays at once back)."""
        return dict(self.load_config().get("room_muted", {}))

    def _store(self, name: str, level: float | None) -> None:
        with self.lock:
            cfg = self.load_config()
            m = cfg.setdefault("room_muted", {})
            if level is None:
                m.pop(name, None)
            else:
                m[name] = round(float(level), 3)
            self.save_config(cfg)

    def set_saved_volume(self, name: str, level: float) -> bool:
        """A volume set for a speaker its room has muted: kept for when the room is back. Not sent to the
        speaker now: setting a level unmutes a Google speaker. False if no room has it muted."""
        if name not in self.muted():
            return False
        self._store(name, max(0.0, min(1.0, float(level))))
        return True

    # -- whose speakers they are -----------------------------------------------------------------------
    # The studio only ever changes a speaker's volume or mute while it is casting (to it, or to a group it is
    # in: a whole-house group is all of them), and never one someone else is casting to: someone else in the house
    # was casting to the office speaker, the party played on this PC, and switching the Office on in the phone remote unmuted
    # it under her. When the studio lets go of the speakers, every one it muted plays again (Rooms.unmute_all,
    # from CastManager.disconnect), so none is left muted for whoever casts next.
    def casting(self) -> bool:
        return self.cast is not None and getattr(self.cast, "cast", None) is not None

    @staticmethod
    def foreign(c) -> bool:
        """Is someone else casting to this speaker (another app running on it)?"""
        st = getattr(c, "status", None)
        return st is not None and getattr(st, "app_id", None) not in OURS_OR_IDLE

    def sync_speakers(self, wait: bool = False) -> list[threading.Thread]:
        """Mute the speakers of rooms that are off, and unmute those of rooms that are on again: while the
        studio is casting only (see casting)."""
        if not self.touch or not self.casting():
            return []
        want = {s for r in self.list() if not r["on"] for s in r["speakers"]} | self.quiet
        # (one still on its way to being muted is not kept yet: missed here, its room switched on again was left muted)
        have = set(self.muted()) | {n for n, g in list(self.gen.items()) if g > 0}
        threads = []
        for name in sorted(want | have):
            g = self.gen.get(name, 0)                    # > 0 muting, < 0 unmuting, 0 resting
            if name in want and not (g > 0 or (g == 0 and name in have)):
                threads.append(self._start(name, out=True))
            elif name not in want and name in have and not g < 0:
                threads.append(self._start(name, out=False))
        if wait:
            for t in threads:
                t.join()
        return threads

    def _start(self, name: str, out: bool) -> threading.Thread:
        g = next(self._numbers)
        self.gen[name] = g if out else -g                # the sign says which way it is going
        self._out[name] = out
        t = threading.Thread(target=self._switch, args=(name, out, g), daemon=True)
        t.start()
        return t

    def _current(self, name: str, g: int) -> bool:
        return abs(self.gen.get(name, 0)) == g

    def _switch(self, name: str, out: bool, g: int) -> None:
        try:
            c = self.cast._device(name)
            if c is None:
                raise LookupError("not on the network")
            saved = self.muted().get(name)
            if out and (self.foreign(c) or not self.casting()):
                return                                   # someone else plays there, or the studio stopped casting
            if out:
                live = float(c.status.volume_level) if c.status is not None else None
                level = saved if saved is not None else live
                if level is None:
                    raise ConnectionError("not answering")
                if not self._current(name, g):
                    return                               # (called off while the speaker was being found)
                self._store(name, level)                 # kept first: the phone remote shows it from now on
                if self._current(name, g):
                    c.set_volume_muted(True)             # one change: one chime at most, its level untouched
                if self._out.get(name) is False:         # called off meanwhile, too late to be seen above
                    c.set_volume_muted(False)
                    self._store(name, None)
            else:
                if saved is None:
                    return
                live = float(c.status.volume_level) if c.status is not None else None
                if live is not None and abs(live - saved) < 0.005:
                    c.set_volume_muted(False)            # its level is still the one it plays at
                else:
                    c.set_volume(saved)                  # a level set while muted: setting it unmutes it too
                    time.sleep(0.3)
                    if c.status is not None and c.status.volume_muted:
                        c.set_volume_muted(False)
                self._store(name, None)
            self.errors.pop(name, None)
        except Exception as e:  # noqa: BLE001 - one speaker that does not answer must not stop the rest
            self.errors[name] = f"{type(e).__name__}: {e}"
            if out and self._current(name, g):
                self._store(name, None)                  # not muted after all: tried again next time
        finally:
            if self._current(name, g):
                self.gen[name] = 0

    # -- the levels the party plays at ----------------------------------------------------------------
    # Every level is kept (config.json speaker_levels): set on the phone remote, or changed in person (on the
    # speaker, or in the Google Home app). The person in the room wins: while the party plays, a speaker found
    # at another level, still there at the next look, has that level kept as its own, and one muted by hand
    # stays muted; the studio never turns it back (the user). Only a change the studio itself sent in the
    # last SENT_S seconds that the speaker missed is sent again, once (a Google speaker chimes per change).
    SENT_S = 15.0

    def levels(self) -> dict[str, float]:
        return dict(self.load_config().get("speaker_levels", {}))

    def remember_level(self, name: str, level: float, sent: bool = False) -> None:
        """Keep a speaker's level. sent: the studio is setting the speaker to it now (the phone remote), so for a
        little while a speaker found elsewhere missed it, rather than someone changing it."""
        with self.lock:
            cfg = self.load_config()
            cfg.setdefault("speaker_levels", {})[str(name)] = round(max(0.0, min(1.0, float(level))), 3)
            self.save_config(cfg)
        if sent:
            self._sent_at[str(name)] = self.clock()

    clock = staticmethod(time.monotonic)

    def keep_as_they_are(self, wait_s: float = 1.5, sleep=time.sleep) -> None:
        """A group's volume was moved on purpose (the phone remote's cast volume, the party casting to "Everywhere"):
        each speaker in it moved with it. Once they have settled, the levels they are at are the ones kept (it
        set them all back 5 s later, as if someone had turned them down)."""
        if not self.touch or not self.casting():
            return
        sleep(wait_s)
        off = self._off_seen
        for name in list(self.levels()):
            try:
                c = self.cast._device(name)
                if c is None or c.status is None or getattr(c.cast_info, "cast_type", "") == "group":
                    continue
                self.remember_level(name, float(c.status.volume_level))
                off[name] = 0
            except Exception:  # noqa: BLE001 - a speaker that does not answer keeps its kept level
                continue

    def keep_levels(self, names, clock=None) -> list[str]:
        """Look at each of these speakers once. One found off its kept level twice running: changed in person,
        so its level is kept from now on (muted by hand: left muted); or, just after the studio set it, it missed
        that: sent again, once. Returns what it did. Only while the studio is casting, and never a speaker
        someone else is casting to."""
        if not self.touch or not self.casting():
            return []
        clock = clock or self.clock
        kept, muted, did = self.levels(), self.muted(), []
        off, last, sent = self._off_seen, self._set_at, self._sent_at
        for name in names:
            if name in muted or self.gen.get(name, 0):
                continue                                         # its room is off, or a mute is on its way
            try:
                c = self.cast._device(name)
                if c is None or c.status is None or getattr(c.cast_info, "cast_type", "") == "group" or self.foreign(c):
                    continue
                live = float(c.status.volume_level)               # (muted by hand: left as it is)
            except Exception:  # noqa: BLE001 - a speaker that does not answer is looked at next time
                continue
            if name not in kept:                                 # first seen: its level now is the one kept
                self.remember_level(name, live)
                kept[name] = live
                continue
            moved = abs(live - kept[name]) > 0.02
            off[name] = off.get(name, 0) + 1 if moved else 0
            if off[name] < 2:
                continue                                         # (once could be in passing: a look later)
            if clock() - sent.get(name, -1e9) < self.SENT_S:
                # the studio set it a moment ago and the speaker did not take it: sent again, once
                if clock() - last.get(name, -1e9) < 10.0:
                    continue
                try:
                    c.set_volume(kept[name])
                    did.append(f"{name}: missed {kept[name]:.2f}, sent again")
                    last[name], off[name] = clock(), 0
                    sent.pop(name, None)
                except Exception:  # noqa: BLE001
                    pass
                continue
            self.remember_level(name, live)                      # changed in person: that is its level now
            did.append(f"{name}: {kept[name]:.2f} -> {live:.2f} on the speaker, kept")
            kept[name], off[name] = live, 0
        return did

    def quiet_after_check(self, names, wait: bool = False, still=lambda: True) -> set[str]:
        """Once the microphone has lined the party up (config.json party_quiet_after_sync): a room named there is
        switched off for the rest of the party (its lights leave the show, its speakers mute), a speaker named
        there mutes. They play while the microphone listens, so it hears the music. Returns the names newly quiet;
        all of it comes back when the party ends (party_over) or lets the speakers go (unmute_all).

        `still`: is that party still on? Asked with the lock held, and the switch and the note of it are one save:
        a check cut short by the party ending switched the Office off just after everything had been put
        back, and it stayed off (2026-12-22)."""
        wanted = {str(n).lower() for n in names}
        with self.lock:
            if not still():
                return set()
            cfg = self.load_config()
            rooms = clean(cfg.get("rooms", []))
            switched = [r for r in rooms if r["on"] and r["name"].lower() in wanted]
            if switched:
                for r in switched:
                    r["on"] = False
                off = cfg.get("party_rooms_off") or []
                cfg["rooms"], cfg["party_rooms_off"] = rooms, off + [r["id"] for r in switched if r["id"] not in off]
                self.save_config(cfg)
            new = {str(n) for n in names if str(n).lower() not in {r["name"].lower() for r in rooms}} - self.quiet
            self.quiet |= new
        if new or switched:
            self.sync_speakers(wait=wait)
        if switched and callable(self.on_change):
            self.on_change()
        return new | {r["name"] for r in switched}

    def rooms_back_on(self) -> bool:
        """The rooms quiet_after_check switched off for a party, on again (kept in config.json party_rooms_off, so
        a studio that was closed by force puts them back when it starts). Whether any was."""
        with self.lock:                                  # (one save: nothing can come between the two)
            cfg = self.load_config()
            ids = cfg.pop("party_rooms_off", None) or []
            if not ids:
                return False
            rooms = clean(cfg.get("rooms", []))
            for r in rooms:
                r["on"] = r["on"] or r["id"] in ids
            cfg["rooms"] = rooms
            self.save_config(cfg)
        if callable(self.on_change):
            self.on_change()
        return True

    def party_over(self) -> None:
        """The party ended, or a new one is starting: what went quiet after its microphone check is back."""
        with self.lock:
            had, self.quiet = bool(self.quiet), set()
        if self.rooms_back_on() or had:
            self.sync_speakers()

    def unmute_all(self) -> None:
        """The studio is quitting: every speaker a room muted plays again at its own level, at once."""
        self.quiet = set()                               # (the next party's microphone check hears them again)
        try:
            self.rooms_back_on()                         # rooms switched off after the microphone check
        except Exception:  # noqa: BLE001 - the speakers come back regardless
            pass
        if not self.touch or self.cast is None:
            return
        muted = self.muted()
        for name in sorted(set(muted) | {n for n, g in list(self.gen.items()) if g > 0}):
            g = next(self._numbers)
            self.gen[name], self._out[name] = -g, False   # ends any change still on its way
            try:
                level = muted.get(name)
                c = self.cast._device(name) if level is not None else None
                if c is not None:
                    c.set_volume(level)
                    c.set_volume_muted(False)
                    self._store(name, None)
            except Exception:  # noqa: BLE001
                pass
            finally:                                      # at rest again: left as "on its way", no later party could mute it
                if self._current(name, g):
                    self.gen[name] = 0
