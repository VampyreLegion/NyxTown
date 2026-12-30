"""Nyx Town — the Idle Watchdog module (rev 24 split).

Extracted from app.py: the 60s loop that nudges stalled villager self-prompt
loops, auto-reseats a fully-silent town, keeps the world-health pill fed
(players/TPS via RCON), and — rev 24 — celebrates festival nights and nudges
lantern-lighting at dusk. Dependencies are injected by app.py via init()
(same pattern as town_features.configure); nothing here imports app.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter

import town_features as tf

router = APIRouter()

# ── injected by app.py at mount time ─────────────────────────────────────────
_deps: dict[str, Any] = {}


def init(**deps: Any) -> None:
    """Bind app-owned helpers (bot_manager, throne guard, profile IO, ...)."""
    _deps.update(deps)
    globals().update(deps)


# ── state (rev 23: a timeline, not just a verdict) ───────────────────────────
WATCHDOG_STATE: dict[str, Any] = {"ticks": 0, "nudges": {}, "auto_wakes": 0,
                                  "last_report": "starting",
                                  "events": [], "health": {}}

WD_TICK_SECS = 60
WD_NUDGE_AFTER = 600
WD_NUDGE_COOLDOWN = 900
WD_WAKE_AFTER = 1200
WD_WAKE_COOLDOWN = 3600


def _wd_event(kind: str, detail: str) -> None:
    """rev 23: keep the last 20 watchdog moments — a timeline, not just a verdict."""
    ev = WATCHDOG_STATE.setdefault("events", [])
    ev.append({"ts": time.strftime("%H:%M:%S"), "kind": kind, "detail": detail})
    del ev[:-20]


def _active_bot_names() -> list[str]:
    return [p["name"] for p in load_all_profiles() if p.get("active")]


def _stopped_loops(names: list[str]) -> list[str]:
    """Bots whose self-prompt loop is stopped AND idle past WD_NUDGE_AFTER."""
    out = []
    now = time.time()
    for name in names:
        mem = BOTS_DIR / name / "memory.json"
        try:
            data = json.loads(mem.read_text(encoding="utf-8"))
            if data.get("self_prompting_state", 1) == 0 and now - mem.stat().st_mtime > WD_NUDGE_AFTER:
                out.append(name)
        except Exception:
            continue
    return out


def _town_last_activity() -> float:
    t = 0.0
    candidates = [LOG_PATH, *BOTS_DIR.glob("*/memory.json")]
    for p in candidates:
        try:
            t = max(t, p.stat().st_mtime)
        except Exception:
            pass
    return t


# ── rev 24: festival nights + dusk lanterns ──────────────────────────────────
def _festival_marker(today: str) -> Path:
    return tf.APP_DIR / "news" / f".festival-{today}.done"


def _dusk_marker(today: str) -> Path:
    return tf.APP_DIR / "news" / f".dusk-{today}.done"


async def _festival_watch() -> None:
    """rev 24: on a festival day, ring the town's bells in-game (once) — title
    banners, firework sound, a chronicle entry. festival_today() is already
    live in the TOWN BRIEF; this is the celebration half."""
    from datetime import date
    today = date.today().isoformat()
    marker = _festival_marker(today)
    fest = tf.festival_today()
    if not fest or marker.exists():
        return
    # rev 24b: json.dumps the components — an interpolated festival name with a
    # quote (New Year's!) would break the hand-built JSON.
    title = json.dumps({"text": f"{fest}!", "color": "gold"})
    sub = json.dumps({"text": "The town celebrates — Corvus has the noticeboard", "color": "yellow"})
    ok, _ = await asyncio.to_thread(tf.rcon_command, f"title @a title {title}")
    if ok:
        await asyncio.to_thread(tf.rcon_command, f"title @a subtitle {sub}")
        await asyncio.to_thread(tf.rcon_command, "playsound entity.firework_rocket.blast master @a ~ ~ ~ 1 1")
        try:
            tf._append_chronicle(fest, "the town celebrated in-game", category="festival")
        except Exception:
            pass
        _wd_event("festival", f"ringing the bells: {fest}")
        # rev 24b: mark celebrated ONLY once the bells actually rang — a single
        # transient RCON error must not cancel the festival for the whole day —
        # and mkdir first: a fresh install has no news/.
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()


async def _dusk_watch() -> None:
    """rev 24: at dusk (daytime 12000–13400), one gentle whisper to light the
    lanterns — once per day, only while the town is actually running."""
    from datetime import date
    today = date.today().isoformat()
    marker = _dusk_marker(today)
    if marker.exists():
        return
    ok, out = await asyncio.to_thread(tf.rcon_command, "time query daytime")
    if not ok or not out:
        return
    m = re.search(r"(\d+)", out)
    if not m or not (12000 <= int(m.group(1)) <= 13400):
        return
    names = _active_bot_names()
    if not names:  # rev 24b: nobody to nudge — keep the marker for a later tick
        return
    ok2, _ = await asyncio.to_thread(tf.rcon_command,
                                     f"msg {names[0]} dusk is falling — light the town lanterns, would you?")
    if not ok2:  # rev 24b: a failed whisper is not a sent nudge
        return
    _wd_event("dusk", "lantern-lighting nudge sent")
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()


# ── rev 28: Gazette-on-join — the paper reaches the Decks in-game ───────────
def _gazette_join_registry(today: str) -> Path:
    return tf.APP_DIR / "news" / f".gazette-join-{today}.json"


async def _gazette_join_watch() -> None:
    """rev 28: when a giant joins, hand them today's Gazette as a Written Book
    — once per player per day (a per-day registry file). Runs BEFORE the
    bot-running gate: players get the paper even while the town is parked.
    Mark-on-success (rev 24b): a failed RCON send retries on a later tick."""
    from datetime import date
    today = date.today().isoformat()
    reg = _gazette_join_registry(today)
    if not tf._rcon_enabled() or not tf.MC_LOG.exists():
        return
    try:
        delivered = set(json.loads(reg.read_text(encoding="utf-8")).get("delivered", []))
    except Exception:
        delivered = set()
    import town_gazette as tgz
    entry = tgz.gazette_book_entry()
    if entry is None:
        return  # nothing published yet — retry when there is something to bind
    try:
        tail = tf.MC_LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-400:]
    except Exception:
        return
    # rev 31: rev 26 added Nyx to the whitelist, so _giants() now includes
    # her — but the Surveyor is a bot, not a giant with hands. Exclude the
    # whole council, not just COUNCIL_NAMES.
    giants = tf._giants() - set(tf.COUNCIL_NAMES) - {"Nyx"}
    for line in tail:
        m = re.search(r": (\w+) joined the game$", line)
        if not m or m.group(1) not in giants:
            continue
        name = m.group(1)
        if name in delivered:
            continue
        ok, out = await asyncio.to_thread(tf.rcon_command, tf._written_book_give_cmd(entry, name))
        # rev 31: rcon_command() returns True whenever Paper ANSWERS — even
        # "No player was found" for a logged-off giant. Only a "Gave " reply
        # means the book actually landed (mark-on-success, rev 24b extended).
        if not ok or "Gave " not in (out or ""):
            continue
        delivered.add(name)
        _wd_event("gazette-join", f"{name} received today's Gazette")
        reg.parent.mkdir(parents=True, exist_ok=True)
        reg.write_text(json.dumps({"delivered": sorted(delivered)}), encoding="utf-8")


async def idle_watchdog() -> None:
    last_nudge: dict[str, float] = {}
    last_wake = 0.0
    while True:
        try:
            await asyncio.sleep(WD_TICK_SECS)
            WATCHDOG_STATE["ticks"] += 1
            await _gazette_join_watch()  # rev 28 — before the bot gate: the paper reaches players even when the town is parked
            if not await asyncio.to_thread(_town_bot_pids):
                WATCHDOG_STATE["last_report"] = "bots not running"
                continue
            if await _throne_check() in THRONEBLOCK:
                WATCHDOG_STATE["last_report"] = "throne pack blocks the town"
                continue
            # rev 23: world health via RCON — players online + TPS, for the pill.
            ok_h, out_h = await asyncio.to_thread(tf.rcon_command, "list")
            if ok_h:
                m_h = re.search(r"There are (\d+) of a max (?:of )?(\d+) players", out_h or "")  # Paper says "max of 20"
                health: dict[str, Any] = {"players": int(m_h.group(1)) if m_h else None,
                                          "max": int(m_h.group(2)) if m_h else None}
                ok_t, out_t = await asyncio.to_thread(tf.rcon_command, "tps")
                if ok_t and out_t:
                    m_t = re.search(r"(\d+\.\d+)", out_t)
                    if m_t:
                        health["tps"] = float(m_t.group(1))
                WATCHDOG_STATE["health"] = health
            now = time.time()
            names = _active_bot_names()
            stopped = _stopped_loops(names) if names else []
            for name in stopped:
                if now - last_nudge.get(name, 0) < WD_NUDGE_COOLDOWN:
                    continue
                ok, _ = await asyncio.to_thread(
                    tf.rcon_command,
                    f"msg {name} your goal is stalling — resume it now, ending this turn with a command block",
                )
                if ok:
                    last_nudge[name] = now
                    WATCHDOG_STATE["nudges"][name] = now
                    _wd_event("nudge", f"{name} whispered to resume")
            WATCHDOG_STATE["last_report"] = ("stopped loops: " + ", ".join(stopped)) if stopped else "all loops active"
            if names and stopped and len(stopped) == len(names):
                last_act = await asyncio.to_thread(_town_last_activity)
                if now - last_act > WD_WAKE_AFTER and now - last_wake > WD_WAKE_COOLDOWN:
                    last_wake = now
                    WATCHDOG_STATE["auto_wakes"] += 1
                    paths = [profile_path_for(safe_slug(n)) for n in names]
                    await bot_manager.restart(paths)
                    _wd_event("wake", "auto-reseated the whole town")
            await _festival_watch()  # rev 24
            await _dusk_watch()  # rev 24
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # the watchdog must never die on its own
            WATCHDOG_STATE["last_report"] = f"error: {exc}"


@router.get("/api/watchdog")
async def watchdog_state() -> dict[str, Any]:
    return WATCHDOG_STATE