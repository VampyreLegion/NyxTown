"""NyxTown extended autonomous-village features (modular add-on for gui/app.py).

Implements 11 features using only stdlib + FastAPI/Pydantic (no new pip deps):
  1. Town Treasury & Resource Ledger      (/api/treasury)
  2. Bounty / Work Board                  (/api/bounties)
  3. Relationship & Mood Graph            (/api/relationships)
  4. Town Chronicle & Written-Book export (/api/chronicle)
  5. Named Landmarks & Dynmap markers     (/api/landmarks)
  6. Day/Night Town Rhythm                (/api/schedule)
  7. Breaking Local News (MC log events)  (/api/events)
  8. Shared Skill Library Browser         (/api/skills)
  9. Mayor's Desk (announce/whisper/decree) (/api/mayor/*)
 10. Council Voting & Elections           (/api/council/votes, /election)
 11. Daily Digest & Snapshot Archive      (/api/digests)

All state is stored atomically as JSON/Markdown under gui/town_data/.
Optional Paper RCON (env: MC_RCON_HOST, MC_RCON_PORT, MC_RCON_PASSWORD) enables
live announcements, whispers, Written Book /give, and Dynmap `dmarker` commands.

Rev 18 (2026-12-30, Legion review): quote-safe dmarker labels; asyncio.Lock
serialising town_data read-modify-write cycles; inline claim/ballot UI
controls in static/features.js.
"""
from __future__ import annotations

import asyncio
import functools
import json
import os
import re
import threading
import socket
import struct
import subprocess
import tempfile
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

APP_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("TOWN_DATA_DIR", str(APP_DIR / "town_data"))).resolve()
# Town Saves (rev 22): the world's home and its cold-storage backup dir.
WORLD_DIR = Path(os.getenv("MC_TOWN_WORLD", str(Path.home() / "minecraft-town/server/world"))).resolve()
MC_SERVER_DIR = WORLD_DIR.parent
SAVE_DIR = Path(os.getenv("MC_TOWN_SAVE_DIR", "/media/Nyx_256/backups/nyxtown"))
SAVE_KEEP_DAILY = 14
SAVE_KEEP_WEEKLY = 8
NEWS_HISTORY_DIR = Path(os.getenv("TOWN_HISTORY_DIR", str(APP_DIR / "news" / "history"))).resolve()
MINDCRAFT_DIR = Path(os.getenv("MINDCRAFT_DIR", str(Path.home() / "mindcraft"))).resolve()
BOTS_DIR = MINDCRAFT_DIR / "bots"
MC_LOG = Path(os.getenv("MC_TOWN_LOG", str(Path.home() / "minecraft-town/server/logs/latest.log"))).resolve()
DYNMAP_PORT = int(os.getenv("DYNMAP_PORT", "8123"))

RCON_HOST = os.getenv("MC_RCON_HOST", "127.0.0.1").strip()
RCON_PORT = int(os.getenv("MC_RCON_PORT", "25575"))
RCON_PASSWORD = os.getenv("MC_RCON_PASSWORD", "")
DYNMAP_USE_RCON = os.getenv("DYNMAP_USE_RCON", "0") == "1"

TREASURY_FILE = DATA_DIR / "treasury.json"
BOUNTIES_FILE = DATA_DIR / "bounties.json"
MAIL_FILE = DATA_DIR / "mail.json"
RELATIONSHIPS_FILE = DATA_DIR / "relationships.json"
CHRONICLE_FILE = DATA_DIR / "chronicle.json"
LANDMARKS_FILE = DATA_DIR / "landmarks.json"
SCHEDULE_FILE = DATA_DIR / "schedule.json"
EVENTS_FILE = DATA_DIR / "events.json"
DECREES_FILE = DATA_DIR / "decrees.json"
VOTES_FILE = DATA_DIR / "votes.json"
COUNCIL_NAMES = ["Corvus", "Elena", "Mira", "Rowan", "Julian"]

DEFAULT_TARGETS = {
    "oak_log": 64,
    "cobblestone": 128,
    "coal": 32,
    "iron_ingot": 32,
    "bread": 32,
    "wheat": 48,
}

DEFAULT_SCHEDULE = {
    "enabled": True,
    "phases": [
        {"name": "morning", "hours": [6, 9], "cue": "Corvus reads the Gazette; workers plan today's tasks."},
        {"name": "day", "hours": [9, 17], "cue": "Gather, farm, scout, and build toward active bounties."},
        {"name": "dusk", "hours": [17, 20], "cue": "Return to town square, restock treasury chests, recap progress."},
        {"name": "night", "hours": [20, 6], "cue": "Rest, trade stories, gossip, and vote on tomorrow's project."},
    ],
}

POSITIVE_WORDS = ("thanks", "thank", "great", "good", "nice", "agree", "help", "love", "built", "share", "gift", "welcome", "celebrate", "wedding", "friend", "appreciate")
NEGATIVE_WORDS = ("no ", "stop", "disagree", "waste", "late", "short", "refuse", "annoy", "argue", "wrong", "missing", "hate", "mad")

_gossip_fn: Callable[[int], list[dict[str, str]]] | None = None
_deps: dict[str, Any] = {}  # rev 29: app-owned helpers (profiles_fn, ...)


def configure(gossip_fn: Callable[[int], list[dict[str, str]]] | None = None,
              profiles_fn: Callable[[], list[dict[str, Any]]] | None = None) -> None:
    """Optional hooks from gui/app.py: _gossip() sharing + the active roster
    (rev 29 — the mailbox's recipient list)."""
    global _gossip_fn
    _gossip_fn = gossip_fn
    if profiles_fn is not None:
        _deps["profiles_fn"] = profiles_fn


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean_text(s: str, limit: int = 300) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()[:limit]


def _collapse_ws(s: str) -> str:
    """Collapse runs of whitespace to single spaces + trim (rev 24: shared —
    the gossip parser and the Gazette both use it)."""
    return re.sub(r"\s+", " ", s or "").strip()


def _safe_id(s: str) -> str:
    out = re.sub(r"[^a-zA-Z0-9_-]", "", str(s or "").strip())
    if not out:
        raise HTTPException(status_code=400, detail="Invalid identifier")
    return out


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _read_json(path: Path, default: Any) -> Any:
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return default


def _write_json(path: Path, data: Any) -> None:
    _atomic_write(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


# ── Write serialisation (rev 18) ────────────────────────────────────────────
# town_data writes are atomic (no torn JSON), but a read-modify-write cycle can
# still clobber an update when two requests hit the same file concurrently.
# One lightweight asyncio.Lock serialises every mutating endpoint. Non-reentrant:
# endpoints that delegate to another guarded endpoint (start_election →
# create_vote) must NOT also guard, or the lock deadlocks against itself.
_WRITE_LOCK = asyncio.Lock()

# rev 26b: a FILE-level lock for chronicle writes. _WRITE_LOCK only guards the
# async endpoints; town_guilds' sync routes run in the thread pool and called
# _append_chronicle unguarded — two writers on one file, one rare dropped
# entry. This lock works from any thread and never deadlocks against
# _WRITE_LOCK (different lock, and no endpoint holds both while waiting).
_CHRONICLE_LOCK = threading.Lock()
_MAIL_LOCK = threading.Lock()  # rev 29: mail read-modify-write cycles
_TREASURY_LOCK = threading.Lock()  # rev 30: ledger read-modify-write cycles
_REL_LOCK = threading.Lock()   # rev 32: relationships read-modify-write cycles


def _serialised(fn):
    @functools.wraps(fn)
    async def _locked(*a, **kw):
        async with _WRITE_LOCK:
            return await fn(*a, **kw)
    return _locked


def _mc_safe_str(s: str, limit: int = 240, keep_newlines: bool = False) -> str:
    """rev 24b: keep_newlines preserves \\n (Written Book bodies need their
    paragraph breaks — the old flat collapse turned a whole paper into one
    paragraph); every other control char still becomes a space."""
    if keep_newlines:
        s = re.sub(r"[\x00-\x09\x0b-\x1f\x7f]+", " ", str(s or ""))  # \\x0a survives
    else:
        s = re.sub(r"[\x00-\x1f\x7f]+", " ", str(s or ""))
    return s.strip()[:limit]


# ── Optional pure-stdlib Minecraft RCON client ──────────────────────────────
def _rcon_enabled() -> bool:
    return bool(RCON_PASSWORD)


def _rcon_packet(req_id: int, pkt_type: int, body: str) -> bytes:
    payload = body.encode("utf-8") + b"\x00\x00"
    return struct.pack("<iii", len(payload) + 8, req_id, pkt_type) + payload


def _rcon_recv(sock: socket.socket) -> tuple[int, int, str]:
    header = b""
    while len(header) < 4:
        chunk = sock.recv(4 - len(header))
        if not chunk:
            raise ConnectionError("RCON closed")
        header += chunk
    length = struct.unpack("<i", header)[0]
    if length < 10 or length > 1024 * 1024:
        raise ValueError("Invalid RCON frame length")
    data = b""
    while len(data) < length:
        chunk = sock.recv(length - len(data))
        if not chunk:
            raise ConnectionError("RCON truncated")
        data += chunk
    req_id, pkt_type = struct.unpack("<ii", data[:8])
    return req_id, pkt_type, data[8:-2].decode("utf-8", errors="replace")


def rcon_command(cmd: str, timeout: float = 5.0) -> tuple[bool, str]:
    if not _rcon_enabled():
        return False, "RCON not configured (set MC_RCON_PASSWORD in env)"
    # rev 28: the Written Book NBT runs ~1300 chars (the 1000-char body cap
    # plus escaping) — the old 512 cap truncated it mid-string and Paper
    # answered "Unclosed quoted string" while this still reported success
    # (True means "Paper responded", not "Paper parsed it").
    safe_cmd = _mc_safe_str(cmd, limit=2048)
    try:
        with socket.create_connection((RCON_HOST, RCON_PORT), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(_rcon_packet(1, 3, RCON_PASSWORD))
            rid, _, _ = _rcon_recv(sock)
            if rid == -1:
                return False, "RCON authentication failed"
            sock.sendall(_rcon_packet(2, 2, safe_cmd))
            _, _, body = _rcon_recv(sock)
            return True, body.strip()
    except Exception as exc:
        return False, f"RCON error: {type(exc).__name__}"


# ── Models & Helpers ────────────────────────────────────────────────────────
class TreasuryTx(BaseModel):
    item: str
    delta: int = Field(ge=-100000, le=100000)
    actor: str = "Town"
    note: str = ""


class MailCreate(BaseModel):
    """rev 29: a letter into the town's box — player or villager to anyone."""
    sender: str = "VampyreLegion"
    to: str = "Council"          # a villager name, or Council/the town/mayor
    body: str
    kind: str = "note"           # note | petition | question


class MailAnswer(BaseModel):
    """rev 29: a villager's reply to a letter."""
    villager: str = "Corvus"
    reply: str
    whisper: bool = True         # also msg the author in game


class BountyCreate(BaseModel):
    title: str
    reward: str = ""
    posted_by: str = "VampyreLegion"
    suggested_role: str = ""
    # rev 28: optional site coords — a bounty WITH a site gets a Dynmap pin
    x: int | None = None
    y: int | None = None
    z: int | None = None


class BountyClaim(BaseModel):
    villager: str


class ChronicleEntryCreate(BaseModel):
    title: str
    body: str
    category: str = "milestone"
    author: str = "Corvus"
    x: int | None = None
    y: int | None = None
    z: int | None = None


class LandmarkCreate(BaseModel):
    name: str
    world: str = "world"
    x: int
    y: int
    z: int
    icon: str = "house"
    named_by: str = "Corvus"
    note: str = ""


class ScheduleUpdate(BaseModel):
    enabled: bool = True
    phases: list[dict[str, Any]]


class EventCreate(BaseModel):
    kind: str = "news"
    summary: str


class SkillToggle(BaseModel):
    bot: str
    filename: str
    enable: bool


class MayorMessage(BaseModel):
    message: str
    recipient: str = ""
    add_to_chronicle: bool = False


class VoteCreate(BaseModel):
    topic: str
    kind: str = "project"
    options: list[str]


class BallotCast(BaseModel):
    voter: str
    choice: str
    rationale: str = ""


def _load_treasury() -> dict[str, Any]:
    data = _read_json(TREASURY_FILE, {"stock": {}, "targets": dict(DEFAULT_TARGETS), "ledger": []})
    data.setdefault("stock", {})
    data.setdefault("targets", dict(DEFAULT_TARGETS))
    data.setdefault("ledger", [])
    return data


def _shortages(data: dict[str, Any]) -> list[str]:
    out = []
    stock = data.get("stock", {})
    for item, target in data.get("targets", {}).items():
        have = int(stock.get(item, 0))
        if have < int(target):
            out.append(f"{item} low ({have}/{target})")
    return out


# ── rev 29: the mailbox & petition queue ─────────────────────────────────────
def _load_mail() -> list[dict[str, Any]]:
    data = _read_json(MAIL_FILE, [])
    return data if isinstance(data, list) else []


def mail_unread() -> list[dict[str, Any]]:
    """Letters nobody has answered yet — the TOWN BRIEF's PETITIONS line."""
    return [m for m in _load_mail() if not m.get("answered")]


def _villager_names() -> list[str]:
    """rev 29: the active roster — app.py injects profiles_fn (the same
    dependency pattern as town_gazette's gossip_fn)."""
    fn = _deps.get("profiles_fn")
    if not fn:
        return []
    try:
        return [p["name"] for p in fn() if p.get("active")]
    except Exception:
        return []


def _auto_recipient(to: str) -> str:
    """rev 29: empty or a council-ish alias -> Corvus, the council chair.
    Anything else passes through as itself (an unknown name is a name)."""
    if not to or to.lower() in ("council", "the council", "town", "mayor"):
        return "Corvus"
    return to


def post_mail(payload: "MailCreate") -> dict[str, Any]:
    """A letter into the box — from a player (or anyone) to a villager or the
    Council. Unread mail rides into the next TOWN BRIEF as PETITIONS."""
    body = _clean_text(payload.body, 400)
    if not body:
        raise HTTPException(status_code=400, detail="Empty letter")
    frm = _clean_text(payload.sender, 32) or "VampyreLegion"
    to = _auto_recipient(_clean_text(payload.to, 32))
    item = {"id": uuid.uuid4().hex[:8], "from": frm, "to": to,
            "body": body, "kind": _clean_text(payload.kind, 16) or "note",
            "answered": False, "reply": "", "replied_at": "",
            "created_at": _now_iso()}
    with _MAIL_LOCK:
        items = _load_mail()
        # rev 31: a monotonic sequence number breaks the _now_iso() second-
        # resolution tie — letters posted in the same second still trim in
        # insertion order.
        item["_seq"] = max((m.get("_seq", 0) for m in items), default=0) + 1
        items.append(item)
        # rev 31: the cap trims the OLDEST ANSWERED letters first — an
        # unanswered petition is never discarded, however full the box is.
        # (Order matters: newest-first, then answered-first — the same shape
        # the GET route serves, so the box reads newest-letter-on-top.)
        # The sort key carries the insertion index as a tiebreaker: _now_iso()
        # has second resolution, so same-second letters would otherwise sort
        # arbitrarily and the trim could drop the wrong one.
        items.sort(key=lambda m: (m.get("created_at", ""), m.get("_seq", 0)),
                   reverse=True)
        if len(items) > 100:
            answered = [m for m in items if m.get("answered")]
            unanswered = [m for m in items if not m.get("answered")]
            # rev 33: the invariant is UNANSWERED-ALWAYS-KEPT — the box is a
            # to-do list, and a petition nobody has answered must survive any
            # flood. Answered letters fill the remaining room, newest-first
            # (items is newest-first after the sort above), and are trimmed
            # oldest-first when they overflow. When unanswered alone exceeds
            # the box, the OLDEST unanswered go too — but only after every
            # answered letter has been sacrificed.
            room = max(0, 100 - len(unanswered))
            keep = answered[:room] + unanswered[:100 - room]
            items = keep
        # _load_mail sorts newest-first on read, so the persisted file is
        # kept newest-first here too — one order, everywhere.
        _write_json(MAIL_FILE, items)
    return item


def answer_mail(mail_id: str, villager: str, reply: str,
                whisper: bool = True) -> dict[str, Any] | None:
    """rev 29: a villager's reply lands in the box, the chronicle, and (by
    default) an in-game msg to the letter's author — the loop closes."""
    mid = _safe_id(mail_id)
    who = _clean_text(villager, 32) or "Corvus"
    text = _clean_text(reply, 300)
    if not text:
        raise HTTPException(status_code=400, detail="Empty reply")
    with _MAIL_LOCK:
        items = _load_mail()
        item = next((m for m in items if m["id"] == mid), None)
        if item is None:
            return None
        item["answered"] = True
        item["reply"] = text
        item["replied_at"] = _now_iso()
        item["replied_by"] = who  # rev 31: the UI shows WHO answered after a reload
        _write_json(MAIL_FILE, items)
    try:
        _append_chronicle(f"Mail answered: {item['to'][:40]}",
                          f"{who} replied to {item['from']}'s {item['kind']}: {text[:200]}",
                          category="town", author=who)
    except Exception:
        pass
    # rev 31: post_mail() stores `from` with _clean_text(), which allows
    # spaces and @ selectors — validate it as a plain username before it goes
    # into a msg command, and skip the whisper when it is not one.
    sent = False
    target = re.sub(r"[^a-zA-Z0-9_-]", "", str(item.get("from", "")))
    # rev 31: only a PLAIN username (no spaces, no @ selector) is whisperable
    # — "@Maia" and "Maia @home" both sanitise to "Maia", which would msg the
    # wrong entity, so they skip the whisper entirely.
    plain = bool(re.fullmatch(r"[A-Za-z0-9_-]+", str(item.get("from", "")).strip()))
    if whisper and text and plain and target and _rcon_enabled():
        try:
            sent, _ = rcon_command(f"msg {target} {text}")
        except Exception:
            sent = False
    return {**item, "whispered": sent}


def _load_bounties() -> list[dict[str, Any]]:
    data = _read_json(BOUNTIES_FILE, [])
    return data if isinstance(data, list) else []


def _score_message(text: str) -> int:
    low = f" {text.lower()} "
    pos = sum(1 for w in POSITIVE_WORDS if w in low)
    neg = sum(1 for w in NEGATIVE_WORDS if w in low)
    return max(-10, min(10, pos * 2 - neg * 2 + (1 if pos == 0 and neg == 0 else 0)))


def _mood_label(score: int) -> str:
    if score >= 20:
        return "close ally"
    if score >= 8:
        return "friendly"
    if score <= -15:
        return "strained"
    if score <= -5:
        return "friction"
    return "neutral"


AFFINITY_DECAY = 0.10  # rev 32: points of warmth lost per untouched day


def _decay_edges(edges: dict[str, Any]) -> bool:
    """rev 32: affinity EVOLVES — an edge not touched for a full day loses
    AFFINITY_DECAY points per day of silence. rev 33: only POSITIVE warmth
    decays (silence cools a friendship back toward neutral; it never
    deepens a quarrel). rev 34: the review caught two more — (c) the decay
    clock is stamped ONLY when a decay actually ran, so a sub-point gap
    (int(days * 0.10) == 0 for gaps under 10 days) can no longer reset the
    clock before a full point accumulates; daily syncs used to freeze a
    +12 bond at +12 forever. (d) the gap is measured from whichever clock
    is NEWER — decayed_at or updated_at — so a fresh contact (a bump, a
    gossip line) always restarts the clock cleanly, and a decay that
    already consumed the gap is never double-counted. Returns True when
    anything actually moved (so the caller can skip a pointless write)."""
    now = datetime.now(timezone.utc)
    moved = False
    for edge in edges.values():
        # rev 34: parse BOTH clocks and measure from the newer one — a
        # fresh contact beats a stale decay stamp, and vice versa.
        stamps: list[datetime] = []
        for key in ("decayed_at", "updated_at"):
            s = edge.get(key, "")
            if not s:
                continue
            try:
                stamps.append(datetime.strptime(
                    s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc))
            except ValueError:
                continue
        if not stamps:
            continue
        last = max(stamps)
        days = (now - last).total_seconds() / 86400.0
        if days < 1.0:
            continue
        score = int(edge.get("score", 0))
        if score <= 0:
            # rev 33: a neutral or strained bond does not decay on silence —
            # rev 34: and no clock stamp either; decayed_at means "the last
            # time decay actually consumed time", nothing else.
            continue
        lost = min(score, int(days * AFFINITY_DECAY))
        if lost:
            edge["score"] = score - lost
            edge["mood"] = _mood_label(edge["score"])
            # rev 34: INSIDE the branch — the clock only moves when warmth
            # actually cooled, so partial gaps accumulate across syncs.
            edge["decayed_at"] = _now_iso()
            moved = True
    return moved


def bump_affinity(a: str, b: str, delta: int, note: str = "") -> dict[str, Any] | None:
    """rev 32: one manual contact between two villagers — +delta warmth (a
    shared build, a gift, a kindness) with the mood label following. Used by
    the affinity route and by whatever the town's own rituals become."""
    a, b = _clean_text(a, 32), _clean_text(b, 32)
    if not a or not b or a == b:
        return None
    pair = f"{' <-> '.join(sorted([a, b]))}"
    with _REL_LOCK:
        state = _read_json(RELATIONSHIPS_FILE, {"edges": {}, "seen_hashes": []})
        edges = state.setdefault("edges", {})
        edge = edges.setdefault(pair, {"a": pair.split(" <-> ")[0], "b": pair.split(" <-> ")[1],
                                       "score": 0, "count": 0, "last_note": ""})
        edge["score"] = max(-100, min(100, int(edge.get("score", 0)) + delta))
        edge["count"] = int(edge.get("count", 0)) + 1
        edge["mood"] = _mood_label(edge["score"])
        if note:
            edge["last_note"] = _clean_text(note, 120)
        edge["updated_at"] = _now_iso()
        state["updated_at"] = _now_iso()
        _write_json(RELATIONSHIPS_FILE, state)
    return edge


def affinity_for(villager: str) -> dict[str, Any]:
    """rev 32: the warmth one villager carries — the strongest bond, the
    weakest, and the average. The inner life made measurable."""
    state = _read_json(RELATIONSHIPS_FILE, {"edges": {}})
    bonds = []
    for edge in state.get("edges", {}).values():
        if edge.get("a") == villager or edge.get("b") == villager:
            other = edge["b"] if edge.get("a") == villager else edge["a"]
            bonds.append({"with": other, "score": int(edge.get("score", 0)),
                          "mood": edge.get("mood", "neutral")})
    if not bonds:
        return {"villager": villager, "bonds": [], "strongest": None,
                "weakest": None, "average": 0, "mood": "neutral"}
    bonds.sort(key=lambda b: -b["score"])
    avg = sum(b["score"] for b in bonds) / len(bonds)
    return {"villager": villager, "bonds": bonds, "strongest": bonds[0],
            "weakest": bonds[-1], "average": round(avg, 1),
            "mood": _mood_label(round(avg))}


def sync_relationships() -> dict[str, Any]:
    state = _read_json(RELATIONSHIPS_FILE, {"edges": {}, "seen_hashes": []})
    _decay_edges(state.get("edges", {}))  # rev 32: silence cools affinity
    edges: dict[str, dict[str, Any]] = state.get("edges", {})
    seen = set(state.get("seen_hashes", []))
    gossip = _gossip_fn(50) if _gossip_fn else []
    added = 0
    for g in gossip:
        src = _clean_text(g.get("from", ""), 32)
        dst = _clean_text(g.get("to", ""), 32)
        msg = _clean_text(g.get("message", ""), 320)
        if not src or not dst or dst == "*" or src == dst:
            continue
        h = f"{src}|{dst}|{msg[:80]}"
        if h in seen:
            continue
        seen.add(h)
        a, b = sorted([src, dst])
        pair = f"{a} <-> {b}"
        edge = edges.setdefault(pair, {"a": a, "b": b, "score": 0, "count": 0, "last_note": ""})
        edge["score"] = max(-100, min(100, int(edge["score"]) + _score_message(msg)))
        edge["count"] = int(edge["count"]) + 1
        edge["mood"] = _mood_label(edge["score"])
        edge["last_note"] = msg[:120]
        edge["updated_at"] = _now_iso()
        added += 1
    state = {"edges": edges, "seen_hashes": list(seen)[-500:], "updated_at": _now_iso()}
    _write_json(RELATIONSHIPS_FILE, state)
    return {"edges": list(edges.values()), "updated": added}


def relationship_summary_for(villager: str) -> str:
    state = _read_json(RELATIONSHIPS_FILE, {"edges": {}})
    bits = []
    for edge in state.get("edges", {}).values():
        if edge.get("a") == villager:
            bits.append(f"{edge['b']} ({edge.get('mood', 'neutral')})")
        elif edge.get("b") == villager:
            bits.append(f"{edge['a']} ({edge.get('mood', 'neutral')})")
    return ", ".join(bits[:4])


def _written_book_give_cmd(entry: dict[str, Any], target_player: str = "VampyreLegion") -> str:
    player = _safe_id(target_player)
    title = _mc_safe_str(entry.get("title", "Nyx Chronicle"), 32)
    author = _mc_safe_str(entry.get("author", "Corvus"), 32)
    body = _mc_safe_str(entry.get("body", ""), 1000, keep_newlines=True)  # rev 24b
    pages = [body[i:i + 240] for i in range(0, max(1, len(body)), 240)][:10]
    page_json = ",".join(f'{{raw:{json.dumps(json.dumps({"text": pg}))}}}' for pg in pages)
    return (
        f"give {player} minecraft:written_book[minecraft:written_book_content="
        f"{{title:{json.dumps(title)},author:{json.dumps(author)},pages:[{page_json}]}}] 1"
    )


def _load_chronicle() -> list[dict[str, Any]]:
    data = _read_json(CHRONICLE_FILE, [])
    return data if isinstance(data, list) else []


def _append_chronicle(title: str, body: str, category: str = "milestone", author: str = "Corvus",
                      x: int | None = None, y: int | None = None, z: int | None = None) -> dict[str, Any]:
    with _CHRONICLE_LOCK:
        entries = _load_chronicle()
        item = {
            "id": uuid.uuid4().hex[:8],
            "date": date.today().isoformat(),
            "created_at": _now_iso(),
            "title": _clean_text(title, 80),
            "body": _clean_text(body, 1500),
            "category": _clean_text(category, 24),
            "author": _clean_text(author, 32),
            "coords": {"x": x, "y": y, "z": z} if None not in (x, y, z) else None,
        }
        entries.append(item)
        _write_json(CHRONICLE_FILE, entries)
    return item


def _dynmap_url(world: str, x: int, z: int) -> str:
    w = re.sub(r"[^a-zA-Z0-9_-]", "", world or "world") or "world"
    return f"?worldname={w}&mapname=flat&zoom=5&x={int(x)}&z={int(z)}"


def _load_landmarks() -> list[dict[str, Any]]:
    data = _read_json(LANDMARKS_FILE, [])
    return data if isinstance(data, list) else []


def _current_phase(schedule: dict[str, Any], hour: int | None = None) -> dict[str, str]:
    h = datetime.now().hour if hour is None else hour % 24
    for p in schedule.get("phases", []):
        hrs = p.get("hours", [0, 24])
        if len(hrs) != 2:
            continue
        start, end = int(hrs[0]), int(hrs[1])
        in_range = (start <= h < end) if start < end else (h >= start or h < end)
        if in_range:
            return {"name": str(p.get("name", "day")), "cue": str(p.get("cue", "")), "hour": str(h)}
    return {"name": "day", "cue": "", "hour": str(h)}


EVENT_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    ("join", re.compile(r": (\w+) joined the game$"), "{0} arrived in town."),
    ("leave", re.compile(r": (\w+) left the game$"), "{0} departed town."),
    ("advancement", re.compile(r": (\w+) has made the advancement \[([^\]]+)\]"), "{0} achieved [{1}]."),
    ("goal", re.compile(r": (\w+) has reached the goal \[([^\]]+)\]"), "{0} reached goal [{1}]."),
    ("challenge", re.compile(r": (\w+) has completed the challenge \[([^\]]+)\]"), "{0} completed challenge [{1}]."),
    ("death", re.compile(r": (\w+) was slain"), "{0} was slain."),
    ("diamond", re.compile(r": .*?<(\w+)>.*?\bdiamond", re.IGNORECASE), "{0} spotted or mentioned diamonds."),
    ("storm", re.compile(r"Changing to thunder|Set the weather to thunder", re.IGNORECASE), "A thunderstorm rolled over Nyx Town."),
]


def _load_events() -> list[dict[str, Any]]:
    data = _read_json(EVENTS_FILE, [])
    return data if isinstance(data, list) else []


def scan_mc_log_events(limit: int = 300) -> dict[str, Any]:
    events = _load_events()
    seen = {e.get("fingerprint", "") for e in events}
    added = 0
    if MC_LOG.exists():
        lines = MC_LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]
        for line in lines:
            for kind, pat, tmpl in EVENT_PATTERNS:
                m = pat.search(line)
                if not m:
                    continue
                ts_m = re.match(r"^\[(\d+:\d+:\d+)\]", line)
                ts = ts_m.group(1) if ts_m else ""
                summary = tmpl.format(*m.groups()) if m.groups() else tmpl
                fp = f"{date.today().isoformat()}|{ts}|{kind}|{summary}"
                if fp in seen:
                    continue
                seen.add(fp)
                events.append({
                    "id": uuid.uuid4().hex[:8],
                    "date": date.today().isoformat(),
                    "time": ts,
                    "kind": kind,
                    "summary": summary,
                    "fingerprint": fp,
                })
                added += 1
    events = events[-100:]
    _write_json(EVENTS_FILE, events)
    return {"added": added, "events": list(reversed(events[-20:]))}


# ── Giants Watch (rev 20, feature 3) ────────────────────────────────────────
# The GIANTS are the players. The town should know when you visit — Corvus
# greets you with yesterday's gossip instead of five polite strangers.
WHITELIST_FILE = Path.home() / "minecraft-town" / "server" / "whitelist.json"
FALLBACK_GIANTS = ["VampyreLegion", "Maia", "Lyra"]


def _giants() -> set[str]:
    try:
        data = json.loads(WHITELIST_FILE.read_text(encoding="utf-8"))
        # rev 20b: the whitelist includes the villagers themselves (usercache
        # remembers every joiner) — giants are the humans, minus the bots.
        names = {w.get("name", "") for w in data if w.get("name")} - set(COUNCIL_NAMES)
        if names:
            return names
    except Exception:
        pass
    return set(FALLBACK_GIANTS)


def giants_watch(limit: int = 6) -> list[str]:
    """Recent GIANT doings from the MC log — arrivals, departures, deaths, chat."""
    out: list[str] = []
    if not MC_LOG.exists():
        return out
    giants = _giants()
    for line in MC_LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-400:]:
        item = ""
        m = re.search(r": (\w+) joined the game$", line)
        if m and m.group(1) in giants:
            item = f"{m.group(1)} arrived in town"
        else:
            m = re.search(r": (\w+) left the game$", line)
            if m and m.group(1) in giants:
                item = f"{m.group(1)} left town"
            else:
                m = re.search(r": (\w+) was slain", line)
                if m and m.group(1) in giants:
                    item = f"{m.group(1)} was slain"
                else:
                    m = re.search(r"<(\w+)> (.+)$", line)
                    if m and m.group(1) in giants:
                        txt = m.group(2).strip()
                        if txt and not txt.startswith("/") and not txt.startswith("*"):
                            item = f"{m.group(1)} said: {txt[:80]}"
        if item and (not out or out[-1] != item):
            out.append(item)
    return out[-limit:]


# ── Honours (rev 20, feature 4) ──────────────────────────────────────────────
def honour(text: str, subtitle: str = "\u2014 recorded by the Nyx Gazette \u2014",
           color: str = "gold", chronicle: bool = True) -> dict[str, Any]:
    """Ring the town's bells over RCON: title card + firework sound for every
    completed deed, and a chronicle entry unless the caller already wrote one."""
    sent = 0
    total = 3 if _rcon_enabled() else 0
    if _rcon_enabled():
        cmds = [
            "title @a title " + json.dumps({"text": _mc_safe_str(text, 48), "color": color}),
            "title @a subtitle " + json.dumps({"text": _mc_safe_str(subtitle, 48), "color": "yellow"}),
            "playsound minecraft:entity.firework_rocket.large_blast master @a ~ ~ ~ 0.8 1.2",
        ]
        for c in cmds:
            ok, _d = rcon_command(c)
            sent += int(ok)
    if chronicle:
        _append_chronicle(f"Honour: {text[:60]}", text, category="honour", author="Corvus")
    return {"sent": total > 0 and sent == total, "sent_count": sent, "commands": total}


# ── Seasons (rev 22, feature 7) ──────────────────────────────────────────────
def season_today() -> str:
    """Rochester seasons — the town shares the sky with its mayor."""
    m, d = date.today().month, date.today().day
    if (m == 12 and d >= 21) or m in (1, 2) or (m == 3 and d <= 20):
        return "winter"
    if m in (3, 4, 5) or (m == 6 and d <= 20):
        return "spring"
    if m in (6, 7, 8) or (m == 9 and d <= 21):
        return "summer"
    return "autumn"


FESTIVALS: list[tuple[str, tuple[int, int], tuple[int, int]]] = [
    ("the Feast of First Snow", (11, 20), (12, 5)),
    ("New Year's Eve", (12, 30), (1, 1)),
    ("the Midsummer Market", (6, 20), (6, 22)),
    ("the Harvest Fair", (9, 21), (9, 24)),
    ("the Spring Equinox", (3, 19), (3, 21)),
]


def festival_today() -> str:
    today = date.today()
    for name, (m1, d1), (m2, d2) in FESTIVALS:
        wraps = m2 < m1  # New Year's spans the year boundary
        a, b = date(today.year, m1, d1), date(today.year, m2, d2)
        if (today >= a or today <= b) if wraps else (a <= today <= b):
            return name
    return ""


# ── The Constitution (rev 22, feature 7) ─────────────────────────────────────
CONSTITUTION_FILE = DATA_DIR / "constitution.json"
DEFAULT_CONSTITUTION: dict[str, Any] = {
    "title": "The Constitution of Nyx Town",
    "articles": [
        "Every headline may seed a project. The council assigns it; the town builds it.",
        "Mira builds, Rowan hauls, Elena feeds, Julian scouts and tells. Corvus presides.",
        "A project is done when its builder declares it and the alderman records it in the chronicle.",
        "Disagreements are settled by council vote. The majority carries the mandate.",
        "The giants' gifts are sacred. A chest opened by a giant is shared by the town.",
        "The alderman may amend this paper by council. Every amendment is read aloud in the Gazette.",
        "Every villager keeps one goal alive. A stalled loop is a question, not a failure.",
    ],
    "amendments": [],
}


def _load_constitution() -> dict[str, Any]:
    data = _read_json(CONSTITUTION_FILE, DEFAULT_CONSTITUTION)
    if not data.get("articles"):
        data = dict(DEFAULT_CONSTITUTION)
    return data


def constitution_summary() -> str:
    """rev 23: one line of town law — rides the Corvus agenda and the GUI."""
    data = _load_constitution()
    arts = data.get("articles") or []
    if not arts:
        return ""
    line = f"{len(arts)} articles in force"
    amds = data.get("amendments") or []
    if amds:
        last = amds[-1]
        line += f"; latest amendment ({last.get('date', '?')}): {str(last.get('text', ''))[:120]}"
    return line


class ConstitutionAmend(BaseModel):
    article: int = -1  # 0-based to replace an article; -1 appends a new one
    text: str
    by: str = "Corvus"


# ── Town Saves (rev 22, feature 10) ──────────────────────────────────────────
def _prune_saves() -> list[str]:
    """Keep SAVE_KEEP_DAILY dailies plus the oldest save of each of the last
    SAVE_KEEP_WEEKLY weeks; delete everything else."""
    files = sorted(SAVE_DIR.glob("world-*.tar.gz"))
    dated: list[tuple[date, Path]] = []
    for f in files:
        m = re.match(r"world-(\d{4}-\d{2}-\d{2})\.tar\.gz$", f.name)
        if m:
            try:
                dated.append((date.fromisoformat(m.group(1)), f))
            except ValueError:
                pass
    keep: set[Path] = set()
    cutoff = date.today() - timedelta(days=SAVE_KEEP_DAILY)
    for fd, f in dated:
        if fd >= cutoff:
            keep.add(f)
    week_first: dict[tuple[int, int], Path] = {}
    for fd, f in dated:  # dated is oldest-first
        week_first.setdefault(fd.isocalendar()[:2], f)
    for f in list(week_first.values())[-SAVE_KEEP_WEEKLY:]:
        keep.add(f)
    pruned = []
    for f in files:
        if f not in keep:
            try:
                f.unlink()
                pruned.append(f.name)
            except Exception:
                pass
    return sorted(pruned)


def take_snapshot() -> dict[str, Any]:
    """Flush the world through RCON, tar it to cold storage, prune the old ones."""
    SAVE_DIR.mkdir(parents=True, exist_ok=True)
    if not WORLD_DIR.exists():
        raise HTTPException(status_code=500, detail=f"world dir missing: {WORLD_DIR}")
    flushed = False
    if _rcon_enabled():
        ok_off, _ = rcon_command("save-off")
        if ok_off:  # rev 23b: don't claim a flush that never started
            rcon_command("save-all flush")
            flushed = True
    out = SAVE_DIR / f"world-{date.today().isoformat()}.tar.gz"
    tmp = out.with_name(out.name + ".part")
    try:  # rev 23: save-on resumes only AFTER the tar is closed — Paper writing
        # region files mid-archive would tear the snapshot.
        r = subprocess.run(["tar", "czf", str(tmp), "-C", str(MC_SERVER_DIR), "world"],
                           capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            raise HTTPException(status_code=500, detail=f"tar failed: {r.stderr[:200]}")
        os.replace(tmp, out)  # rev 23b: an earlier same-day snapshot survives a failed tar
    finally:
        if flushed:
            rcon_command("save-on")
        tmp.unlink(missing_ok=True)  # rev 23c: a failed tar leaves no .part behind
    return {"saved": out.name, "bytes": out.stat().st_size,
            "flushed": flushed, "pruned": _prune_saves()}


def _skill_roots() -> list[tuple[str, Path]]:
    roots: list[tuple[str, Path]] = []
    if BOTS_DIR.exists():
        for bot_dir in sorted(BOTS_DIR.iterdir()):
            action_dir = bot_dir / "action-code"
            if bot_dir.is_dir() and action_dir.is_dir():
                roots.append((bot_dir.name, action_dir.resolve()))
    shared_dir = MINDCRAFT_DIR / "skills"
    if shared_dir.is_dir():
        roots.append(("shared", shared_dir.resolve()))
    return roots


def _resolve_skill_path(bot: str, filename: str) -> Path:
    root = dict(_skill_roots()).get(bot)
    if root is None:
        raise HTTPException(status_code=404, detail="Unknown skill owner")
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename")
    target = (root / filename).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise HTTPException(status_code=404, detail="Skill file not found")
    return target


def list_skills() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for owner, root in _skill_roots():
        for fp in sorted(root.iterdir()):
            if not fp.is_file() or not (fp.name.endswith(".js") or fp.name.endswith(".js.disabled")):
                continue
            try:
                stat = fp.stat()
                head = fp.read_text(encoding="utf-8", errors="replace").splitlines()[:4]
            except OSError:
                continue
            out.append({
                "bot": owner,
                "filename": fp.name,
                "name": fp.name.removesuffix(".disabled").removesuffix(".js"),
                "enabled": fp.name.endswith(".js"),
                "size": stat.st_size,
                "updated_at": datetime.fromtimestamp(stat.st_mtime, timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                "preview": "\n".join(head)[:280],
            })
    return out


def _load_decrees() -> list[dict[str, Any]]:
    data = _read_json(DECREES_FILE, [])
    return data if isinstance(data, list) else []


def _load_votes() -> dict[str, Any]:
    data = _read_json(VOTES_FILE, {"alderman": "Corvus", "polls": []})
    data.setdefault("alderman", "Corvus")
    data.setdefault("polls", [])
    return data


def _tally_poll(poll: dict[str, Any]) -> dict[str, int]:
    counts = {opt: 0 for opt in poll.get("options", [])}
    for ballot in poll.get("ballots", {}).values():
        ch = ballot.get("choice", "")
        if ch in counts:
            counts[ch] += 1
    return counts


def build_digest_markdown() -> str:
    treasury = _load_treasury()
    bounties = [b for b in _load_bounties() if b.get("status") != "done"]
    rels = _read_json(RELATIONSHIPS_FILE, {"edges": {}}).get("edges", {})
    events = _load_events()[-8:]
    decrees = _load_decrees()[-5:]
    votes = _load_votes()
    latest_poll = votes["polls"][-1] if votes["polls"] else None
    lines = [
        f"# Nyx Town Daily Digest — {date.today().isoformat()}",
        "",
        f"**Current Alderman:** {votes.get('alderman', 'Corvus')}",
        "",
        "## Treasury shortages",
    ]
    lines += [f"- {s}" for s in _shortages(treasury)] or ["- All tracked reserves are at or above target."]
    lines += ["", "## Open bounties"]
    lines += [f"- [{b['status']}] {b['title']} (reward: {b.get('reward') or 'honor'})" for b in bounties[:8]] or ["- None open."]
    lines += ["", "## Active decrees"]
    lines += [f"- {d['text']} ({d['date']})" for d in reversed(decrees)] or ["- None."]
    lines += ["", "## Breaking local news"]
    lines += [f"- [{e.get('time', '')}] {e['summary']}" for e in reversed(events)] or ["- Quiet day."]
    lines += ["", "## Notable relationships"]
    top_rels = sorted(rels.values(), key=lambda x: abs(int(x.get("score", 0))), reverse=True)[:6]
    lines += [f"- {r['a']} <-> {r['b']}: {r.get('mood', 'neutral')} ({r.get('score', 0)})" for r in top_rels] or ["- Still forming."]
    if latest_poll:
        lines += ["", f"## Latest council poll: {latest_poll['topic']} ({latest_poll['status']})"]
        for opt, cnt in _tally_poll(latest_poll).items():
            lines.append(f"- {opt}: {cnt} vote(s)")
    lines += ["", f"_Snapshot taken {_now_iso()}_", ""]
    return "\n".join(lines)


def build_prompt_addendum() -> str:
    """Compact town-state snippet for Corvus's spawn / Gazette agenda."""
    parts: list[str] = []
    shorts = _shortages(_load_treasury())
    if shorts:
        parts.append("SHORTAGES: " + ", ".join(shorts[:4]))
    open_b = [b["title"] for b in _load_bounties() if b.get("status") == "open"][:3]
    if open_b:
        parts.append("OPEN BOUNTIES: " + "; ".join(open_b))
    try:  # rev 32: the town's dreams — multi-voice, read aloud in the brief
        import town_gazette as _tgz
        _voices = _tgz._dream_voices()
        if _voices:
            parts.append("LAST NIGHT'S DREAMS: " + _voices)
    except Exception:
        pass
    try:  # rev 32: affinity — who is close to whom, and how
        _aff = []
        _seen_pairs: set[frozenset[str]] = set()
        for _n in COUNCIL_NAMES:
            _a = affinity_for(_n)
            if _a["strongest"] and _a["strongest"]["score"] >= 8:
                _pair = frozenset([_n, _a["strongest"]["with"]])
                if _pair in _seen_pairs:
                    continue  # the same bond, seen from the other side
                _seen_pairs.add(_pair)
                _aff.append(f"{_n}~{_a['strongest']['with']} ({_a['strongest']['mood']})")
        if _aff:
            parts.append("BONDS: " + "; ".join(_aff[:4]))
    except Exception:
        pass
    try:  # rev 30: the Wanted Board — what the active builds still need
        import town_guilds as _tgl  # lazy: town_guilds imports tf at module level
        _wb = _tgl.wanted_board()
        if _wb:
            _lines = []
            for _b in _wb[:2]:
                _tops = sorted(_b["wanted"].items(), key=lambda kv: -kv[1])[:2]
                if _tops:
                    _lines.append(f"{_b['name']}: "
                                  + ", ".join(f"{m} x{n}" for m, n in _tops))
            if _lines:
                parts.append("WANTED (deliver from the treasury): " + " | ".join(_lines))
    except Exception:
        pass
    decrees = [d["text"] for d in _load_decrees()[-2:]]
    if decrees:
        parts.append("MAYOR DECREES: " + "; ".join(decrees))
    events = [e["summary"] for e in _load_events()[-3:]]
    if events:
        parts.append("LOCAL NEWS: " + "; ".join(events))
    open_polls = [p["topic"] for p in _load_votes()["polls"] if p.get("status") == "open"][:2]
    if open_polls:
        parts.append("OPEN VOTES: " + "; ".join(open_polls))
    sched = _read_json(SCHEDULE_FILE, DEFAULT_SCHEDULE)
    if sched.get("enabled"):
        phase = _current_phase(sched)
        parts.append(f"TIME PHASE ({phase['name']}): {phase['cue']}")
    giants = giants_watch()  # rev 20 feature 3
    if giants:
        parts.append("GIANTS WATCH: " + "; ".join(giants))
    unread = mail_unread()  # rev 29: the players' letters reach the town
    if unread:
        lines = [f"{m['kind']} from {m['from']} to {m['to']}: {m['body'][:120]}"
                 for m in unread[-3:]]
        parts.append("PETITIONS (answer in the mailbox): " + " | ".join(lines))
    season = season_today()  # rev 22 feature 7
    fest = festival_today()
    parts.append(f"SEASON: {season}" + (f" — today is {fest}" if fest else ""))
    return " | ".join(parts)


# ── FastAPI Router ──────────────────────────────────────────────────────────
router = APIRouter()


@router.get("/api/saves")
async def get_saves() -> dict[str, Any]:
    files = sorted(SAVE_DIR.glob("world-*.tar.gz"), reverse=True) if SAVE_DIR.exists() else []
    saves = []
    for f in files[:40]:
        m = re.match(r"world-(\d{4}-\d{2}-\d{2})\.tar\.gz$", f.name)
        saves.append({"name": f.name, "bytes": f.stat().st_size,
                      "date": m.group(1) if m else ""})
    return {"save_dir": str(SAVE_DIR), "count": len(saves), "saves": saves}


@router.post("/api/saves/snapshot")
@_serialised
async def post_snapshot() -> dict[str, Any]:
    return await asyncio.to_thread(take_snapshot)


@router.get("/api/constitution")
async def get_constitution() -> dict[str, Any]:
    return _load_constitution()


@router.post("/api/constitution/amend")
@_serialised
async def amend_constitution(payload: ConstitutionAmend) -> dict[str, Any]:
    text = _clean_text(payload.text, 300)
    if not text:
        raise HTTPException(status_code=400, detail="Empty article text")
    data = _load_constitution()
    arts = data.setdefault("articles", list(DEFAULT_CONSTITUTION["articles"]))
    if 0 <= payload.article < len(arts):
        arts[payload.article] = text
        action = f"amended article {payload.article + 1}"
    elif payload.article == -1:
        arts.append(text)
        action = f"added article {len(arts)}"
    else:
        raise HTTPException(status_code=400, detail="article out of range (-1 appends)")
    data.setdefault("amendments", []).append({
        "date": date.today().isoformat(),
        "by": _clean_text(payload.by, 32) or "Corvus",
        "action": action,
        "text": text,
    })
    _write_json(CONSTITUTION_FILE, data)
    _append_chronicle("Constitution Amended",
                      f"{_clean_text(payload.by, 32) or 'Corvus'} {action}: {text}",
                      category="law", author="Council")
    return {"action": action, "constitution": data}




@router.get("/api/treasury")
async def get_treasury() -> dict[str, Any]:
    data = _load_treasury()
    return {**data, "shortages": _shortages(data), "ledger": list(reversed(data["ledger"][-30:]))}


def treasury_tx(item: str, delta: int, actor: str = "Town", note: str = "",
                require_sufficient: bool = False) -> dict[str, Any]:
    """rev 30: ONE locked read-modify-write of the ledger — shared by
    POST /api/treasury and the Wanted Board's deliveries (the rev 26
    cross-lock lesson: one lock per file, whoever writes).
    rev 31: require_sufficient=True moves the sufficiency check INSIDE the
    lock and raises instead of clamping — a delivery that cannot be fully
    paid off the shelf is refused, never silently rounded down."""
    item = re.sub(r"[^a-zA-Z0-9_]", "_", item.strip().lower()).strip("_")
    if not item:
        raise HTTPException(status_code=400, detail="Invalid item name")
    with _TREASURY_LOCK:
        data = _load_treasury()
        have = int(data["stock"].get(item, 0))
        if require_sufficient and have + delta < 0:
            raise HTTPException(status_code=400,
                                detail=f"the treasury shelf holds {have} {item}, not {-delta}")
        new_qty = max(0, have + delta)
        data["stock"][item] = new_qty
        data["ledger"].append({
            "at": _now_iso(), "actor": _clean_text(actor, 32), "item": item,
            "delta": delta, "total": new_qty, "note": _clean_text(note, 120),
        })
        data["ledger"] = data["ledger"][-200:]
        _write_json(TREASURY_FILE, data)
        return data


@router.post("/api/treasury")
@_serialised
async def post_treasury_tx(tx: TreasuryTx) -> dict[str, Any]:
    data = await asyncio.to_thread(treasury_tx, tx.item, tx.delta, tx.actor, tx.note)
    return {**data, "shortages": _shortages(data), "ledger": list(reversed(data["ledger"][-30:]))}


@router.get("/api/bounties")
async def get_bounties() -> dict[str, Any]:
    items = _load_bounties()
    board: dict[str, int] = {}
    for b in items:
        if b.get("status") == "done" and b.get("claimed_by"):
            board[b["claimed_by"]] = board.get(b["claimed_by"], 0) + 1
    return {"bounties": list(reversed(items)), "scoreboard": board}


@router.post("/api/bounties")
@_serialised
async def create_bounty(payload: BountyCreate) -> dict[str, Any]:
    title = _clean_text(payload.title, 140)
    if not title:
        raise HTTPException(status_code=400, detail="Title required")
    items = _load_bounties()
    bounty = {
        "id": uuid.uuid4().hex[:8], "title": title, "reward": _clean_text(payload.reward, 64),
        "posted_by": _clean_text(payload.posted_by, 32), "suggested_role": _clean_text(payload.suggested_role, 32),
        "status": "open", "claimed_by": "", "created_at": _now_iso(),
        "x": payload.x, "y": payload.y, "z": payload.z,  # rev 28: site coords (may be None)
    }
    items.append(bounty)
    _write_json(BOUNTIES_FILE, items)
    if bounty["x"] is not None and bounty["z"] is not None:
        import town_guilds as tgl  # rev 28: lazy — town_guilds imports tf at module level
        await asyncio.to_thread(tgl.sync_pins)
    return bounty


@router.post("/api/bounties/{bounty_id}/claim")
@_serialised
async def claim_bounty(bounty_id: str, payload: BountyClaim) -> dict[str, Any]:
    bid = _safe_id(bounty_id)
    items = _load_bounties()
    for b in items:
        if b["id"] == bid:
            b["status"] = "claimed"
            b["claimed_by"] = _clean_text(payload.villager, 32)
            _write_json(BOUNTIES_FILE, items)
            return b
    raise HTTPException(status_code=404, detail="Bounty not found")


@router.post("/api/bounties/{bounty_id}/complete")
@_serialised
async def complete_bounty(bounty_id: str) -> dict[str, Any]:
    bid = _safe_id(bounty_id)
    items = _load_bounties()
    for b in items:
        if b["id"] == bid:
            b["status"] = "done"
            b["completed_at"] = _now_iso()
            _write_json(BOUNTIES_FILE, items)
            who = b.get("claimed_by") or "the town"
            _append_chronicle(
                f"Bounty Complete: {b['title'][:40]}",
                f"{who} completed bounty '{b['title']}' (reward: {b.get('reward') or 'honor'}).",
                category="project", author=who,
            )
            honoured = (
                await asyncio.to_thread(
                    honour, f"{who} completed '{b['title'][:40]}'",
                    subtitle="a bounty of the town is met", chronicle=False,
                )
                if _rcon_enabled() else {"sent": False}
            )
            import town_guilds as tgl  # rev 28: the finished bounty comes off the map
            await asyncio.to_thread(tgl.sync_pins)
            return {**b, "honoured": bool(honoured.get("sent"))}
    raise HTTPException(status_code=404, detail="Bounty not found")


@router.delete("/api/bounties/{bounty_id}")
@_serialised
async def delete_bounty(bounty_id: str) -> dict[str, Any]:
    bid = _safe_id(bounty_id)
    items = _load_bounties()
    kept = [b for b in items if b["id"] != bid]
    if len(kept) == len(items):
        raise HTTPException(status_code=404, detail="Bounty not found")
    _write_json(BOUNTIES_FILE, kept)
    import town_guilds as tgl  # rev 28
    await asyncio.to_thread(tgl.sync_pins)
    return {"deleted": True, "id": bid}


@router.get("/api/relationships")
async def get_relationships() -> dict[str, Any]:
    state = _read_json(RELATIONSHIPS_FILE, {"edges": {}})
    return {"edges": list(state.get("edges", {}).values()),
            "summaries": {n: relationship_summary_for(n) for n in COUNCIL_NAMES},
            "affinity": {n: affinity_for(n) for n in COUNCIL_NAMES}}  # rev 32


@router.post("/api/relationships/sync")
@_serialised
async def post_relationships_sync() -> dict[str, Any]:
    return await asyncio.to_thread(sync_relationships)


class AffinityCreate(BaseModel):
    """rev 32: one manual contact — a shared build, a gift, a kindness."""
    a: str
    b: str
    delta: int = Field(ge=-20, le=20)
    note: str = ""


@router.get("/api/affinity/{villager}")
async def get_affinity(villager: str) -> dict[str, Any]:
    """rev 32: the warmth one villager carries — strongest bond, weakest,
    average. The inner life made measurable."""
    name = _safe_id(villager)
    aff = await asyncio.to_thread(affinity_for, name)
    if not aff["bonds"]:
        raise HTTPException(status_code=404, detail=f"no bonds recorded for {name}")
    return aff


@router.post("/api/affinity")
@_serialised
async def post_affinity(payload: AffinityCreate) -> dict[str, Any]:
    edge = await asyncio.to_thread(bump_affinity, payload.a, payload.b,
                                   payload.delta, payload.note)
    if edge is None:
        raise HTTPException(status_code=400, detail="Two different villagers, please")
    return edge


@router.get("/api/chronicle")
async def get_chronicle() -> dict[str, Any]:
    return {"entries": list(reversed(_load_chronicle()))}


@router.post("/api/chronicle")
@_serialised
async def post_chronicle(payload: ChronicleEntryCreate) -> dict[str, Any]:
    if not payload.title.strip() or not payload.body.strip():
        raise HTTPException(status_code=400, detail="Title and body required")
    return _append_chronicle(payload.title, payload.body, payload.category, payload.author, payload.x, payload.y, payload.z)


@router.post("/api/chronicle/{entry_id}/book")
async def export_chronicle_book(entry_id: str, player: str = "VampyreLegion") -> dict[str, Any]:
    eid = _safe_id(entry_id)
    entry = next((e for e in _load_chronicle() if e["id"] == eid), None)
    if not entry:
        raise HTTPException(status_code=404, detail="Entry not found")
    cmd = _written_book_give_cmd(entry, player)
    sent, detail = await asyncio.to_thread(rcon_command, cmd) if _rcon_enabled() else (False, "RCON disabled")
    return {"command": cmd, "sent": sent, "detail": detail}


@router.get("/api/landmarks")
async def get_landmarks() -> dict[str, Any]:
    return {"landmarks": _load_landmarks(), "dynmap_port": DYNMAP_PORT, "rcon_markers": DYNMAP_USE_RCON and _rcon_enabled()}


@router.post("/api/landmarks")
@_serialised
async def create_landmark(payload: LandmarkCreate) -> dict[str, Any]:
    name = _clean_text(payload.name, 64)
    if not name:
        raise HTTPException(status_code=400, detail="Landmark name required")
    marker_id = re.sub(r"[^a-zA-Z0-9_-]", "_", name.lower()).strip("_") or uuid.uuid4().hex[:8]
    world = re.sub(r"[^a-zA-Z0-9_-]", "", payload.world or "world") or "world"
    icon = re.sub(r"[^a-zA-Z0-9_-]", "", payload.icon or "house") or "house"
    lm = {
        "id": marker_id, "name": name, "world": world, "x": payload.x, "y": payload.y, "z": payload.z,
        "icon": icon, "named_by": _clean_text(payload.named_by, 32), "note": _clean_text(payload.note, 200),
        "dynmap_query": _dynmap_url(world, payload.x, payload.z), "created_at": _now_iso(),
    }
    items = [i for i in _load_landmarks() if i["id"] != marker_id]
    items.append(lm)
    _write_json(LANDMARKS_FILE, items)
    label = _mc_safe_str(name, 48).replace('"', "'")  # rev 18: a literal " would break the quoted dmarker argument
    marker_cmd = f'dmarker add id:{marker_id} "{label}" icon:{icon} x:{payload.x} y:{payload.y} z:{payload.z} world:{world}'
    sent, detail = (await asyncio.to_thread(rcon_command, marker_cmd)) if (DYNMAP_USE_RCON and _rcon_enabled()) else (False, "Saved locally (set DYNMAP_USE_RCON=1 + MC_RCON_PASSWORD to sync live)")
    lm.update({"rcon_synced": sent, "rcon_detail": detail, "marker_command": marker_cmd})
    return lm


@router.delete("/api/landmarks/{landmark_id}")
@_serialised
async def delete_landmark(landmark_id: str) -> dict[str, Any]:
    lid = _safe_id(landmark_id)
    items = _load_landmarks()
    kept = [i for i in items if i["id"] != lid]
    if len(kept) == len(items):
        raise HTTPException(status_code=404, detail="Landmark not found")
    _write_json(LANDMARKS_FILE, kept)
    if DYNMAP_USE_RCON and _rcon_enabled():
        await asyncio.to_thread(rcon_command, f"dmarker delete id:{lid}")
    return {"deleted": True, "id": lid}


@router.get("/api/schedule")
async def get_schedule() -> dict[str, Any]:
    sched = _read_json(SCHEDULE_FILE, DEFAULT_SCHEDULE)
    return {**sched, "current_phase": _current_phase(sched)}


@router.put("/api/schedule")
async def put_schedule(payload: ScheduleUpdate) -> dict[str, Any]:
    data = {"enabled": payload.enabled, "phases": payload.phases}
    _write_json(SCHEDULE_FILE, data)
    return {**data, "current_phase": _current_phase(data)}


@router.get("/api/events")
async def get_events() -> dict[str, Any]:
    return {"events": list(reversed(_load_events()[-30:]))}


@router.post("/api/events")
@_serialised
async def post_event(payload: EventCreate) -> dict[str, Any]:
    summary = _clean_text(payload.summary, 200)
    if not summary:
        raise HTTPException(status_code=400, detail="Event summary required")
    events = _load_events()
    ev = {"id": uuid.uuid4().hex[:8], "date": date.today().isoformat(), "time": datetime.now().strftime("%H:%M:%S"),
          "kind": _clean_text(payload.kind, 24), "summary": summary, "fingerprint": uuid.uuid4().hex}
    events.append(ev)
    _write_json(EVENTS_FILE, events[-100:])
    return ev


@router.post("/api/events/scan-log")
@_serialised
async def post_scan_events() -> dict[str, Any]:
    return await asyncio.to_thread(scan_mc_log_events)


@router.get("/api/skills")
async def get_skills() -> dict[str, Any]:
    return {"skills": await asyncio.to_thread(list_skills)}


@router.post("/api/skills/toggle")
@_serialised
async def post_skill_toggle(payload: SkillToggle) -> dict[str, Any]:
    target = _resolve_skill_path(payload.bot, payload.filename)
    if payload.enable and target.name.endswith(".js.disabled"):
        dest = target.with_name(target.name.removesuffix(".disabled"))
        target.rename(dest)
        return {"toggled": True, "filename": dest.name, "enabled": True}
    if not payload.enable and target.name.endswith(".js"):
        dest = target.with_name(target.name + ".disabled")
        target.rename(dest)
        return {"toggled": True, "filename": dest.name, "enabled": False}
    return {"toggled": False, "filename": target.name, "enabled": target.name.endswith(".js")}


class HonourCreate(BaseModel):
    text: str
    subtitle: str = "\u2014 recorded by the Nyx Gazette \u2014"


@router.post("/api/honours")
@_serialised
async def post_honour(payload: HonourCreate) -> dict[str, Any]:
    """Any deed deserves a bell (rev 20): title card + sound + chronicle."""
    msg = _mc_safe_str(payload.text, 48)
    if not msg:
        raise HTTPException(status_code=400, detail="Empty honour")
    return await asyncio.to_thread(honour, msg, _mc_safe_str(payload.subtitle, 48))


@router.post("/api/mayor/announce")
@_serialised
async def mayor_announce(payload: MayorMessage) -> dict[str, Any]:
    msg = _mc_safe_str(payload.message, 240)
    if not msg:
        raise HTTPException(status_code=400, detail="Empty announcement")
    cmd = "tellraw @a " + json.dumps({"text": f"[Mayor] {msg}", "color": "gold"})
    sent, detail = await asyncio.to_thread(rcon_command, cmd)
    if payload.add_to_chronicle:
        _append_chronicle("Mayor's Announcement", msg, category="decree", author="VampyreLegion")
    return {"sent": sent, "detail": detail, "command": cmd}


@router.post("/api/mayor/whisper")
async def mayor_whisper(payload: MayorMessage) -> dict[str, Any]:
    who = _safe_id(payload.recipient)
    msg = _mc_safe_str(payload.message, 240)
    if not msg:
        raise HTTPException(status_code=400, detail="Empty message")
    cmd = f"msg {who} {msg}"
    sent, detail = await asyncio.to_thread(rcon_command, cmd)
    return {"sent": sent, "detail": detail, "recipient": who, "command": cmd}


@router.get("/api/mail")
async def get_mail() -> dict[str, Any]:
    """rev 29: the mailbox — letters and petitions, newest first.
    rev 33: items is newest-first on disk (post_mail persists it sorted), so
    the route slices the HEAD and serves it as-is — the old
    `reversed(items[-50:])` took the 50 OLDEST and flipped them, showing the
    stalest letters first."""
    items = _load_mail()
    return {"mail": items[:50], "unread": len(mail_unread()),
            "villagers": _villager_names()}


@router.post("/api/mail")
@_serialised
async def post_mail_route(payload: MailCreate) -> dict[str, Any]:
    return await asyncio.to_thread(post_mail, payload)


@router.post("/api/mail/{mail_id}/answer")
@_serialised
async def answer_mail_route(mail_id: str, payload: MailAnswer) -> dict[str, Any]:
    res = await asyncio.to_thread(answer_mail, mail_id, payload.villager,
                                  payload.reply, payload.whisper)
    if res is None:
        raise HTTPException(status_code=404, detail="No such letter")
    return res


@router.post("/api/mayor/decree")
@_serialised
async def mayor_decree(payload: MayorMessage) -> dict[str, Any]:
    text = _clean_text(payload.message, 240)
    if not text:
        raise HTTPException(status_code=400, detail="Empty decree")
    decrees = _load_decrees()
    entry = {"id": uuid.uuid4().hex[:8], "date": date.today().isoformat(), "text": text, "by": "VampyreLegion"}
    decrees.append(entry)
    _write_json(DECREES_FILE, decrees[-50:])
    if payload.add_to_chronicle:
        _append_chronicle("Town Decree", text, category="decree", author="VampyreLegion")
    return {"saved": True, "decree": entry, "note": "Publish the Gazette to deliver to Corvus's agenda."}


@router.get("/api/council/votes")
async def get_votes() -> dict[str, Any]:
    data = _load_votes()
    return {"alderman": data["alderman"], "polls": [{**p, "tally": _tally_poll(p)} for p in reversed(data["polls"])]}


@router.post("/api/council/votes")
@_serialised
async def create_vote(payload: VoteCreate) -> dict[str, Any]:
    topic = _clean_text(payload.topic, 140)
    options = [_clean_text(o, 64) for o in payload.options if _clean_text(o, 64)]
    if not topic or len(options) < 2:
        raise HTTPException(status_code=400, detail="Need a topic and at least 2 options")
    data = _load_votes()
    poll = {
        "id": uuid.uuid4().hex[:8], "topic": topic,
        "kind": "election" if payload.kind == "election" else "project",
        "options": options, "ballots": {}, "status": "open", "winner": "", "created_at": _now_iso(),
    }
    data["polls"].append(poll)
    _write_json(VOTES_FILE, data)
    return {**poll, "tally": _tally_poll(poll)}


@router.post("/api/council/votes/{poll_id}/ballot")
@_serialised
async def cast_ballot(poll_id: str, payload: BallotCast) -> dict[str, Any]:
    pid = _safe_id(poll_id)
    data = _load_votes()
    for p in data["polls"]:
        if p["id"] == pid:
            if p["status"] != "open":
                raise HTTPException(status_code=400, detail="Poll is closed")
            if payload.choice not in p["options"]:
                raise HTTPException(status_code=400, detail="Invalid choice")
            p["ballots"][_clean_text(payload.voter, 32)] = {
                "choice": payload.choice, "rationale": _clean_text(payload.rationale, 180), "at": _now_iso(),
            }
            _write_json(VOTES_FILE, data)
            return {**p, "tally": _tally_poll(p)}
    raise HTTPException(status_code=404, detail="Poll not found")


@router.post("/api/council/votes/{poll_id}/close")
@_serialised
async def close_vote(poll_id: str) -> dict[str, Any]:
    pid = _safe_id(poll_id)
    data = _load_votes()
    for p in data["polls"]:
        if p["id"] == pid:
            tally = _tally_poll(p)
            winner = max(tally.items(), key=lambda kv: kv[1])[0] if tally else ""
            p["status"] = "closed"
            p["winner"] = winner
            if p["kind"] == "election" and winner:
                data["alderman"] = winner
            _write_json(VOTES_FILE, data)
            _append_chronicle(
                f"Council {'Election' if p['kind'] == 'election' else 'Vote'}: {winner}",
                f"'{p['topic']}' resolved with winner '{winner}' ({tally}).",
                category="election" if p["kind"] == "election" else "project", author="Council",
            )
            if winner and _rcon_enabled():
                await asyncio.to_thread(
                    honour, f"{winner} carries the town's mandate",
                    subtitle=f"'{p['topic'][:40]}' resolved", color="aqua", chronicle=False,
                )
            return {**p, "tally": tally}
    raise HTTPException(status_code=404, detail="Poll not found")


@router.post("/api/council/election")
async def start_election() -> dict[str, Any]:
    return await create_vote(VoteCreate(topic="Alderman Election", kind="election", options=list(COUNCIL_NAMES)))


@router.get("/api/digests")
async def get_digests() -> dict[str, Any]:
    NEWS_HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    return {"digests": sorted((p.name for p in NEWS_HISTORY_DIR.glob("*-digest.md") if p.is_file()), reverse=True)[:30]}


@router.post("/api/digests/snapshot")
@_serialised
async def snapshot_digest() -> dict[str, Any]:
    NEWS_HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    md = build_digest_markdown()
    out = NEWS_HISTORY_DIR / f"{date.today().isoformat()}-digest.md"
    _atomic_write(out, md)
    return {"saved": True, "file": out.name, "markdown": md}
