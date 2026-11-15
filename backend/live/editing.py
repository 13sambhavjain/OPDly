"""Who is editing which section of a visit, and asking for one (D-0016).

A device claims a section while someone types in it. Other devices show who has
it and leave it read-only. They can ask for it: it passes over when the editor
agrees, or stops typing. A claim nobody renews lapses by itself.

A claim is a courtesy, not a guarantee. Saving never checks it: the version check
and the merge (D-0009) are what protect the record. So this is short-lived state
in Redis, and when Redis is away nothing is locked and the merge does the work.

Times come from this server's clock and are compared here, so one clock decides.
"""

import json
import time
from dataclasses import asdict, dataclass
from typing import Literal

import redis
from django.conf import settings
from django.db import transaction

from . import events

# A claim lapses this long after the last keystroke, when nobody has asked for it.
HOLD_SECONDS = 20
# With someone asking, it passes to them this long after the last keystroke. Longer
# than the web app's gap between renewals, so typing is never taken for stopping.
ASKED_IDLE_SECONDS = 8
# Redis forgets a visit's claims after this. They have all lapsed long before.
KEY_SECONDS = 300

Section = Literal["details", "symptoms", "notes", "medicines", "precautions", "procedures", "tests"]


@dataclass(frozen=True)
class Editor:
    device: str
    user_id: int
    name: str


@dataclass
class Claim:
    section: str
    device: str
    user_id: int
    name: str
    # Seconds until it lapses by itself, if not renewed.
    expires_in: float
    # Who is asking for it, and seconds until it can pass to them.
    asker: Editor | None
    passes_in: float


def _key(visit_id: int) -> str:
    return f"{settings.LIVE_PREFIX}:visit:{visit_id}:editing"


def _held_by(editor: Editor, now: float) -> dict:
    return {**asdict(editor), "typed_at": now, "asked": None}


def _same(held: dict, editor: Editor) -> bool:
    return held["device"] == editor.device and held["user_id"] == editor.user_id


def _load(raw: str | None, now: float) -> dict:
    state = json.loads(raw) if raw else {}
    return {s: held for s, held in state.items() if now - held["typed_at"] < HOLD_SECONDS}


def _who(state: dict) -> dict:
    """What other screens need to hear about when it changes. A renewal isn't in it."""
    return {
        section: (held["device"], held["asked"]["device"] if held["asked"] else None)
        for section, held in state.items()
    }


def _claims(state: dict, now: float) -> list[Claim]:
    claims = []
    for section, held in state.items():
        idle = now - held["typed_at"]
        asked = held["asked"]
        claims.append(
            Claim(
                section=section,
                device=held["device"],
                user_id=held["user_id"],
                name=held["name"],
                expires_in=max(0.0, HOLD_SECONDS - idle),
                asker=Editor(**asked) if asked else None,
                passes_in=max(0.0, ASKED_IDLE_SECONDS - idle),
            )
        )
    return claims


def _change(visit_id: int, change) -> tuple[list[Claim], bool]:
    """Apply a change atomically. Returns the claims, and whether others should hear."""
    key = _key(visit_id)
    now = time.time()
    state: dict = {}
    changed = False

    def run(pipe):
        nonlocal state, changed
        state = _load(pipe.get(key), now)
        before = _who(state)
        change(state, now)
        changed = _who(state) != before
        pipe.multi()
        pipe.set(key, json.dumps(state), ex=KEY_SECONDS)

    # WATCH: if another request changed the key meanwhile, this runs again.
    events.client().transaction(run, key)
    return _claims(state, now), changed


def current(visit_id: int) -> list[Claim]:
    now = time.time()
    return _claims(_load(events.client().get(_key(visit_id)), now), now)


def claim(visit_id: int, section: str, me: Editor) -> tuple[list[Claim], bool]:
    """Someone is typing here. They get it if it is free, if they asked for it and the
    editor has stopped typing, or they renew it if it is theirs. Otherwise nothing
    changes, and the claims returned say who has it."""

    def change(state: dict, now: float) -> None:
        held = state.get(section)
        if held is None:
            state[section] = _held_by(me, now)
        elif _same(held, me):
            held["typed_at"] = now
        elif (
            held["asked"]
            and _same(held["asked"], me)
            and now - held["typed_at"] >= ASKED_IDLE_SECONDS
        ):
            state[section] = _held_by(me, now)

    return _change(visit_id, change)


def ask(visit_id: int, section: str, me: Editor) -> tuple[list[Claim], bool]:
    """Ask for a section someone else has. The first to ask stays first."""

    def change(state: dict, now: float) -> None:
        held = state.get(section)
        if held is None:
            state[section] = _held_by(me, now)
        elif not _same(held, me) and not held["asked"]:
            held["asked"] = asdict(me)

    return _change(visit_id, change)


def answer(visit_id: int, section: str, me: Editor, *, agree: bool) -> tuple[list[Claim], bool]:
    """The editor passes the section over, or keeps it for now."""

    def change(state: dict, now: float) -> None:
        held = state.get(section)
        if held is None or not _same(held, me) or not held["asked"]:
            return
        if agree:
            state[section] = _held_by(Editor(**held["asked"]), now)
        else:
            held["asked"] = None
            held["typed_at"] = now

    return _change(visit_id, change)


def release(visit_id: int, me: Editor) -> tuple[list[Claim], bool]:
    """This device left the visit: what it held goes to whoever asked for it, or is
    free, and what it asked for is forgotten."""

    def change(state: dict, now: float) -> None:
        for section, held in list(state.items()):
            if _same(held, me):
                if held["asked"]:
                    state[section] = _held_by(Editor(**held["asked"]), now)
                else:
                    del state[section]
            elif held["asked"] and _same(held["asked"], me):
                held["asked"] = None

    return _change(visit_id, change)


def _clear(visit_id: int) -> None:
    try:
        events.client().delete(_key(visit_id))
    except redis.RedisError:
        pass  # The key lapses by itself.


def clear_after_commit(visit_id: int) -> None:
    """The visit was finished or discarded: nobody is editing it any more."""
    transaction.on_commit(lambda: _clear(visit_id), robust=True)
