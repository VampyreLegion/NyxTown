"""Nyx Town — Guilds & Blueprints (rev 25, roadmap feature 9).

The town's culture layer:

* **Guild registry** — a guild is a charter + a chair + members. Villagers
  "join" by charter, or by their craft: any newAction work matching the
  guild's domain (parsed from bots.log with the same "<Name> full response
  to system:" attribution the relationship graph uses) counts as
  apprenticeship. Mira chairs the Architect's Guild.
* **Blueprints** — parkershamblin block-diff targets. Mira posts the Town
  Center (from Legion's seed story), polls GET /api/blueprints/active via a
  newAction skill, computes the scanBlocks diff, and places until the build
  converges. Completion rings the town's honours bells.

Dependencies are injected by app.py via init() (town_features.configure
pattern); state lives under DATA_DIR like every other town store. Nothing
here imports app.
"""
from __future__ import annotations

import re
import threading
from datetime import date
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import town_features as tf

router = APIRouter()

# ── injected by app.py at mount time ─────────────────────────────────────────
LOG_PATH: Path | None = None
_honour: Callable[..., Any] | None = None
_chronicle: Callable[..., Any] | None = None
_write_lock = threading.Lock()  # guild/blueprint read-modify-write cycles
_PINS_LOCK = threading.Lock()   # rev 31: pins.json read-modify-write cycles


def init(log_path: Path | None = None,
         honour: Callable[..., Any] | None = None,
         chronicle: Callable[..., Any] | None = None) -> None:
    """Bind app-owned helpers (bots.log path, honours bells, chronicle)."""
    global LOG_PATH, _honour, _chronicle
    LOG_PATH = log_path
    _honour = honour
    _chronicle = chronicle


GUILDS_FILE = tf.DATA_DIR / "guilds.json"
BLUEPRINTS_FILE = tf.DATA_DIR / "blueprints.json"
PINS_FILE = tf.DATA_DIR / "pins.json"

# ── seeds (written on first read, like the constitution) ─────────────────────

def _default_guilds() -> list[dict[str, Any]]:
    return [{
        "id": "architects-guild",
        "name": "The Architect's Guild",
        "charter": ("We draft and raise the town's buildings. A blueprint is law "
                    "within the guild: whoever signs it owes the town its completion."),
        "chair": "Mira",
        "members": ["Mira"],
        # "craft" was in the first cut but matched everyone's tool-making —
        # dropped so the domain signals BUILDING work, not generic crafting.
        "domain": ["build", "construct", "wall", "roof", "floor", "stairs",
                   "planks", "cobblestone", "tower", "bridge"],
        "founded": date.today().isoformat(),
    }]


def _default_blueprints() -> list[dict[str, Any]]:
    return [{
        "id": "town-center",
        "name": "The Town Center",
        "author": "Mira",
        "guild": "architects-guild",
        "seed_story": "we need to build a town center — Legion's seed, 2026-12-30",
        # Anchor near the Grand Viewing Hall; the foreman converges to terrain.
        "target": {"x": 12, "y": 64, "z": -24},
        "size": {"x": 15, "y": 12, "z": 15},
        "blocks": {"oak_planks": 160, "cobblestone": 96, "oak_log": 48,
                   "glass_pane": 32, "stone_brick_stairs": 24},
        "status": "active",
        "assigned": ["Mira", "Rowan"],
        "progress": 0,
        "created": date.today().isoformat(),
        "updated": date.today().isoformat(),
    }]


def load_guilds() -> list[dict[str, Any]]:
    data = tf._read_json(GUILDS_FILE, None)
    if data is None:
        data = _default_guilds()
        tf._write_json(GUILDS_FILE, data)
    return data


def load_blueprints() -> list[dict[str, Any]]:
    data = tf._read_json(BLUEPRINTS_FILE, None)
    if data is None:
        data = _default_blueprints()
        tf._write_json(BLUEPRINTS_FILE, data)
    return data


# ── rev 28: Dynmap pins — active sites on the live map ───────────────────────

def _pin_label(name: str) -> str:
    # rev 18 lesson (landmarks): a literal " would break the dmarker argument.
    return tf._mc_safe_str(name, 48).replace('"', "'")


def _desired_pins() -> list[dict[str, Any]]:
    """Everything that SHOULD be on the map: active blueprints and unfinished
    bounties that carry coordinates."""
    pins: list[dict[str, Any]] = []
    for bp in load_blueprints():
        # rev 31: "building" rides with "active" — the reviewer caught the pin
        # vanishing the moment Start building was clicked, mid-work.
        if bp.get("status") not in ("active", "building"):
            continue
        t = bp.get("target") or {}
        if t.get("x") is None or t.get("z") is None:
            continue
        pins.append({"id": f"bp-{bp['id']}",
                     "label": _pin_label(bp.get("name") or "Blueprint"),
                     "icon": "house", "x": int(t["x"]),
                     "y": int(t["y"]) if t.get("y") is not None else 64,
                     "z": int(t["z"]), "world": "world", "kind": "blueprint"})
    for b in tf._load_bounties():
        if b.get("status") not in ("open", "claimed"):
            continue
        if b.get("x") is None or b.get("z") is None:
            continue
        pins.append({"id": f"bounty-{b['id']}",
                     "label": _pin_label(b.get("title") or "Bounty"),
                     "icon": "sign", "x": int(b["x"]),
                     "y": int(b["y"]) if b.get("y") is not None else 64,
                     "z": int(b["z"]), "world": "world", "kind": "bounty"})
    return pins


def _load_pins() -> list[dict[str, Any]]:
    data = tf._read_json(PINS_FILE, [])
    return data if isinstance(data, list) else []


def sync_pins() -> dict[str, Any]:
    """rev 28: reconcile the Dynmap map with the town's state — temporary
    dmarker pins for active blueprint sites and open bounties, cleared when
    the work finishes. SYNC core (the guild routes are sync/threadpool); the
    async bounty routes wrap it in asyncio.to_thread."""
    desired = {p["id"]: p for p in _desired_pins()}
    rcon_ok = bool(tf.DYNMAP_USE_RCON and tf._rcon_enabled())
    added, removed, failed = [], [], []
    with _PINS_LOCK:  # rev 31: one lock per file — the watcher and a manual
        # /api/pins/sync can no longer interleave read-modify-write cycles.
        current = {p["id"]: p for p in _load_pins()}
        for pid, p in desired.items():
            if pid in current:
                continue
            if rcon_ok:
                cmd = (f'dmarker add id:{pid} "{p["label"]}" icon:{p["icon"]} '
                       f'x:{p["x"]} y:{p["y"]} z:{p["z"]} world:{p["world"]}')
                ok, out = tf.rcon_command(cmd)
                # rev 31: dmarker answers with the marker line on success; an
                # error reply means the pin is NOT on the map, so do not mark
                # it synced (it retries on the next tick).
                if ok and ("added" in out.lower() or "dmarker" in out.lower()
                           or out == ""):
                    added.append(pid)
                else:
                    failed.append(pid)
            else:
                added.append(pid)
        for pid in current:
            if pid in desired:
                continue
            if rcon_ok:
                ok, out = tf.rcon_command(f"dmarker delete id:{pid}")
                if ok and ("deleted" in out.lower() or "dmarker" in out.lower()
                           or out == ""):
                    removed.append(pid)
                else:
                    failed.append(pid)
            else:
                removed.append(pid)
        if added or removed:
            # rev 33: save ONLY the pins whose RCON actually answered — a
            # failed add stays out of pins.json (retried next tick) and a
            # failed delete stays in it (the orphan is not forgotten).
            # The result is current + added - removed: pins that were
            # already synced and simply STAYED must survive (rev 33 review
            # caught the first cut rebuilding `landed` from `desired` alone,
            # which dropped every unchanged pin).
            landed = dict(current)
            for pid in set(added):
                landed[pid] = desired[pid]
            for pid in set(removed):
                landed.pop(pid, None)
            tf._write_json(PINS_FILE, list(landed.values()))
    return {"added": added, "removed": removed, "failed": failed,
            "rcon_synced": rcon_ok, "pins": list(desired.values())}


# ── rev 30: the Material Wanted Board — treasury stock vs the build's needs ──
def _wanted_remaining(bp: dict[str, Any]) -> dict[str, int]:
    """What the site still needs: the foreman's last report when there is one
    (normalised rev 27b — omitted materials count as NOT placed), else the
    full requirement. Deliveries do NOT touch this: the progress bar stays
    the physical truth; delivery is the economy's credit, not a fake bump."""
    required = {str(k): int(v) for k, v in (bp.get("blocks") or {}).items()}
    rep = (bp.get("last_report") or {}).get("remaining") or {}
    if rep:
        return {m: max(0, int(rep.get(m, required[m]))) for m in required}
    return dict(required)


def wanted_board() -> list[dict[str, Any]]:
    """rev 30: the live board — every active/building blueprint's shortfall
    against the treasury shelf. 'covered' = the shelf can supply the lot."""
    stock = tf._load_treasury().get("stock", {})
    out: list[dict[str, Any]] = []
    for bp in load_blueprints():
        if bp.get("status") not in ("active", "building"):
            continue
        remaining = _wanted_remaining(bp)
        rows = []
        for m, n in remaining.items():
            have = int(stock.get(m, 0))
            rows.append({"material": m, "needed": n, "stock": have,
                         "short": max(0, n - have), "covered": n > 0 and have >= n})
        out.append({
            "id": bp["id"], "name": bp.get("name", ""),
            "progress": bp.get("progress", 0),
            "wanted": {m: n for m, n in remaining.items() if n > 0},
            "rows": rows,
            "total_wanted": sum(remaining.values()),
            "supplied": bp.get("supplied", {}),
            "deliveries": (bp.get("deliveries") or [])[-5:],
        })
    return out


class DeliverIn(BaseModel):
    """rev 30: a player delivers materials from the treasury shelf to a
    build — stock moves, credit lands on the blueprint and the ledger."""
    item: str
    qty: int = Field(ge=1, le=100000)
    by: str = "VampyreLegion"


def deliver_material(bid: str, d: DeliverIn) -> dict[str, Any]:
    """Stock out of the treasury, credit onto the blueprint. The shelf must
    actually hold the quantity; the material must be on the build's list."""
    item = re.sub(r"[^a-zA-Z0-9_]", "_", d.item.strip().lower()).strip("_")
    with _write_lock:
        bps = load_blueprints()
        bp = next((x for x in bps if x["id"] == bid), None)
        if bp is None:
            raise HTTPException(404, "no such blueprint")
        if bp.get("status") not in ("active", "building"):
            raise HTTPException(400,
                                f"{bp.get('name', bid)} is {bp.get('status')} — nothing left to supply")
        required = {str(k): int(v) for k, v in (bp.get("blocks") or {}).items()}
        if item not in required:
            raise HTTPException(400, f"{item} is not on the blueprint's list")
        # rev 31: the sufficiency check lives INSIDE _TREASURY_LOCK — two
        # concurrent deliveries can no longer both pass an unlocked read and
        # over-credit the shelf (the clamp used to round the second down).
        data = tf.treasury_tx(item, -d.qty, d.by, f"delivered to {bp.get('name', bid)}",
                              require_sufficient=True)
        supplied = bp.setdefault("supplied", {})
        supplied[item] = int(supplied.get(item, 0)) + d.qty
        deliveries = bp.setdefault("deliveries", [])
        deliveries.append({"at": date.today().isoformat(),
                           "by": tf._clean_text(d.by, 32), "item": item, "qty": d.qty})
        bp["deliveries"] = deliveries[-20:]
        bp["updated"] = date.today().isoformat()
        tf._write_json(BLUEPRINTS_FILE, bps)
    return {"blueprint": bid, "item": item, "qty": d.qty,
            "by": tf._clean_text(d.by, 32), "supplied": supplied,
            "stock_left": int(data["stock"].get(item, 0))}


# ── membership: charter + craft ───────────────────────────────────────────────

_RESP_HDR = re.compile(r"(?m)^(\w+) full response to system:")
_PROMPT_JSON = re.compile(r'"prompt":\s*"((?:[^"\\]|\\.)*)"')
_PROMPT_PY = re.compile(r"prompt:\s*'((?:[^'\\]|\\.)*)'")


def _log_tail(path: Path, chars: int = 400_000) -> str:
    """rev 26b: the last `chars` bytes only — bots.log grows without bound and
    /api/guilds + every Gazette build must stay fast."""
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - chars))
            text = f.read()
        if size > chars:
            # rev 26c: the seek lands mid-line — the first line is a fragment
            # and would break the ^-anchored header regex. Drop it.
            nl = text.find("\n")
            text = text[nl + 1:] if nl >= 0 else ""
        return text
    except OSError:
        return ""


def newaction_work(log_path: Path | None = None) -> dict[str, list[str]]:
    """{bot: [newAction prompts]} from bots.log. A bot's block runs from its
    '<Name> full response to system:' header to the next bot's header; both
    prompt renderings (JSON echo and command echo) are harvested."""
    path = Path(log_path or LOG_PATH or "")
    work: dict[str, list[str]] = {}
    if not str(path) or not path.is_file():  # unbound/missing/dir-safe
        return work
    text = _log_tail(path)  # rev 26b: tail, not the whole ever-growing file
    hits = list(_RESP_HDR.finditer(text))
    for i, m in enumerate(hits):
        end = hits[i + 1].start() if i + 1 < len(hits) else len(text)
        block = text[m.end():end]
        name = m.group(1)
        prompts = _PROMPT_JSON.findall(block) + _PROMPT_PY.findall(block)
        if prompts:
            work.setdefault(name, []).extend(prompts)
    return work


def detect_members(guild: dict[str, Any],
                   work: dict[str, list[str]]) -> list[str]:
    """A villager joins by craft: any newAction prompt touching the guild's
    domain counts as apprenticeship work (case-insensitive substring)."""
    domain = [str(d).lower() for d in guild.get("domain", [])]
    if not domain:
        return []
    out: list[str] = []
    for name, prompts in work.items():
        if name in guild.get("members", []):
            continue
        blob = " ".join(prompts).lower()
        # rev 26b: word boundaries — "wall" must not match "swallow"
        if any(re.search(r"\b" + re.escape(d) + r"\b", blob) for d in domain):
            out.append(name)
    return out


def skill_counts() -> dict[str, int]:
    """How many skills each villager holds in bots/<Name>/action-code/."""
    counts: dict[str, int] = {}
    if tf.BOTS_DIR.exists():
        for bot_dir in sorted(tf.BOTS_DIR.iterdir()):
            ac = bot_dir / "action-code"
            if ac.is_dir():
                n = len(list(ac.glob("*.js")))
                if n:
                    counts[bot_dir.name] = n
    return counts


def guilds_payload() -> dict[str, Any]:
    work = newaction_work()
    guilds = []
    for g in load_guilds():
        detected = detect_members(g, work)
        guilds.append({**g,
                       "members_charter": list(g.get("members", [])),
                       "members_detected": detected,
                       "members_all": sorted(set(g.get("members", [])) | set(detected))})
    return {"guilds": guilds, "skill_libraries": skill_counts()}


def guild_summary() -> str:
    """One line for the Corvus agenda / TOWN BRIEF (rev 25)."""
    try:
        p = guilds_payload()
        bps = load_blueprints()
    except Exception:
        return ""
    parts = []
    for g in p["guilds"]:
        n = len(g["members_all"])
        parts.append(f"{g['name']} (chair {g.get('chair', '?')}, "
                     f"{n} member{'s' if n != 1 else ''})")
    active = [b for b in bps if b.get("status") in ("active", "building")]
    if active:
        parts.append("blueprints: " + ", ".join(
            f"{b['name']} ({b.get('status')})" for b in active[:3]))
    if not parts:
        return ""
    return "GUILDS: " + "; ".join(parts) + "."


# ── payloads ──────────────────────────────────────────────────────────────────

class GuildIn(BaseModel):
    name: str
    charter: str = ""
    chair: str = "Corvus"
    domain: list[str] = []


class JoinIn(BaseModel):
    villager: str


class BlueprintIn(BaseModel):
    name: str
    author: str = "Mira"
    guild: str = ""
    target: dict[str, int] = {"x": 0, "y": 64, "z": 0}
    size: dict[str, int] = {"x": 15, "y": 12, "z": 15}
    blocks: dict[str, int] = {}
    assigned: list[str] = []


class StatusIn(BaseModel):
    status: str  # active | building | done | cancelled
    progress: int | None = None
    note: str = ""


# ── guild routes ──────────────────────────────────────────────────────────────

@router.get("/api/guilds")
def get_guilds() -> dict[str, Any]:
    return guilds_payload()


@router.post("/api/guilds")
def found_guild(g: GuildIn) -> dict[str, Any]:
    if not g.name.strip():
        raise HTTPException(400, "a guild needs a name")
    with _write_lock:
        guilds = load_guilds()
        gid = tf._safe_id(g.name)
        if any(x["id"] == gid for x in guilds):
            raise HTTPException(409, f"a guild named '{g.name}' already stands")
        guilds.append({
            "id": gid,
            "name": g.name.strip(),
            "charter": g.charter.strip(),
            "chair": g.chair.strip() or "Corvus",
            "members": [g.chair.strip()] if g.chair.strip() else [],
            "domain": [str(d).strip().lower() for d in g.domain if str(d).strip()],
            "founded": date.today().isoformat(),
        })
        tf._write_json(GUILDS_FILE, guilds)
        if _chronicle:
            try:
                _chronicle(f"the {g.name.strip()} is founded",
                           g.charter.strip() or "—",
                           category="guild", author=g.chair.strip() or "Corvus")
            except Exception:
                pass
    return {"founded": gid, "guilds": len(guilds)}


@router.post("/api/guilds/{gid}/join")
def join_guild(gid: str, j: JoinIn) -> dict[str, Any]:
    with _write_lock:
        guilds = load_guilds()
        g = next((x for x in guilds if x["id"] == gid), None)
        if g is None:
            raise HTTPException(404, "no such guild")
        v = j.villager.strip()
        if not v:
            raise HTTPException(400, "who joins?")
        if v not in g.setdefault("members", []):
            g["members"].append(v)
            tf._write_json(GUILDS_FILE, guilds)
        return {"guild": gid, "members": g["members"]}


# ── blueprint routes ──────────────────────────────────────────────────────────

@router.get("/api/blueprints")
def list_blueprints() -> dict[str, Any]:
    bps = load_blueprints()
    return {"blueprints": bps,
            "active_count": sum(1 for b in bps
                                if b.get("status") in ("active", "building"))}


@router.get("/api/blueprints/active")
def active_blueprints() -> dict[str, Any]:
    """Mira's polling endpoint (roadmap feature 9): what needs building now."""
    bps = [b for b in load_blueprints()
           if b.get("status") in ("active", "building")]
    return {"blueprints": bps}


@router.post("/api/blueprints")
def post_blueprint(bp: BlueprintIn) -> dict[str, Any]:
    if not bp.name.strip():
        raise HTTPException(400, "a blueprint needs a name")
    for axis in ("x", "y", "z"):
        if axis not in bp.target:
            raise HTTPException(400, f"target needs an {axis} coordinate")
    bad = [k for k, v in bp.blocks.items() if not str(v).isdigit() or int(v) <= 0]
    if bad:
        raise HTTPException(400, f"block counts must be positive numbers: {bad}")
    with _write_lock:
        bps = load_blueprints()
        bid = tf._safe_id(bp.name)
        if any(x["id"] == bid for x in bps):
            raise HTTPException(409, f"a blueprint named '{bp.name}' is already on file")
        bps.append({
            "id": bid,
            "name": bp.name.strip(),
            "author": bp.author.strip() or "Mira",
            "guild": bp.guild.strip(),
            "seed_story": "",
            "target": {k: int(v) for k, v in bp.target.items()},
            "size": {k: int(v) for k, v in bp.size.items()},
            "blocks": {str(k): int(v) for k, v in bp.blocks.items()},
            "status": "active",
            "assigned": [a.strip() for a in bp.assigned if a.strip()],
            "progress": 0,
            "created": date.today().isoformat(),
            "updated": date.today().isoformat(),
        })
        tf._write_json(BLUEPRINTS_FILE, bps)
        if _chronicle:
            try:
                _chronicle(f"blueprint posted: {bp.name.strip()}",
                           f"{len(bp.blocks)} block kinds drafted by {bp.author.strip() or 'Mira'}",
                           category="build", author=bp.author.strip() or "Mira")
            except Exception:
                pass
    sync_pins()  # rev 28: the new site gets a Dynmap pin
    return {"posted": bid, "blueprints": len(bps)}


def _complete_blueprint(bp: dict[str, Any], note: str = "") -> None:
    """rev 27: the completion honours — ONE entry (chronicle=False on the
    honour, matching close_vote). Shared by set_blueprint_status and the
    foreman's report endpoint so the loop rings the bells itself."""
    crew = ", ".join(bp.get("assigned") or []) or bp.get("author", "?")
    if _honour:
        try:
            _honour(f"Blueprint complete: {bp['name']}",
                    f"\u2014 raised by {crew} \u2014", chronicle=False)
        except Exception:
            pass
    if _chronicle:
        try:
            _chronicle(f"the {bp['name']} is complete",
                       note.strip() or "the blueprint converged; the town has its building.",
                       category="build", author=bp.get("author", "Mira"))
        except Exception:
            pass


@router.post("/api/blueprints/{bid}/status")
def set_blueprint_status(bid: str, s: StatusIn) -> dict[str, Any]:
    if s.status not in ("active", "building", "done", "cancelled"):
        raise HTTPException(400, "status must be active/building/done/cancelled")
    with _write_lock:
        bps = load_blueprints()
        bp = next((x for x in bps if x["id"] == bid), None)
        if bp is None:
            raise HTTPException(404, "no such blueprint")
        old = bp.get("status")
        bp["status"] = s.status
        bp["updated"] = date.today().isoformat()
        if s.progress is not None:
            bp["progress"] = max(0, min(100, s.progress))
        if s.note.strip():
            bp["note"] = s.note.strip()
        tf._write_json(BLUEPRINTS_FILE, bps)
        if s.status == "done" and old != "done":
            _complete_blueprint(bp, s.note)
    sync_pins()  # rev 28: done/cancelled clears the pin; reactivated sites get one
    return {"blueprint": bid, "status": s.status,
            "progress": bp.get("progress", 0)}


class ReportIn(BaseModel):
    """rev 27: the foreman's closed loop — blocks she still sees on site."""
    reporter: str = "foreman"
    remaining: dict[str, int]
    note: str = ""


@router.post("/api/blueprints/{bid}/report")
def report_blueprint(bid: str, r: ReportIn) -> dict[str, Any]:
    """rev 27: Mira posts the remaining block counts; the progress bar moves
    with the site and the honours ring themselves when the diff hits zero.
    Progress is MONOTONIC — a scan with unloaded chunks never regresses it.
    An empty remaining means the site is clear."""
    with _write_lock:
        bps = load_blueprints()
        bp = next((x for x in bps if x["id"] == bid), None)
        if bp is None:
            raise HTTPException(404, "no such blueprint")
        if bp.get("status") in ("done", "cancelled"):
            # rev 27b: a cancelled blueprint is history — a late report must
            # not overwrite its records or ring honours for it.
            return {"blueprint": bid, "progress": bp.get("progress", 0),
                    "status": bp.get("status"), "left": 0,
                    "note": f"already {bp.get('status')}"}
        required = {str(k): int(v) for k, v in (bp.get("blocks") or {}).items()}
        total_req = sum(required.values())
        # rev 27b: a NON-EMPTY report that omits a material counts it as NOT
        # placed (remaining = required) — only the {} shorthand means "all
        # clear". Normalised to the required keys, so last_report is complete.
        if r.remaining:
            remaining = {m: max(0, int(r.remaining.get(m, required[m])))
                         for m in required}
        else:
            remaining = {m: 0 for m in required}
        placed_total = sum(max(0, required.get(m, 0) - remaining.get(m, 0))
                           for m in required)
        progress = round(100 * placed_total / total_req) if total_req else 0
        bp["progress"] = max(int(bp.get("progress", 0)), progress)
        bp["last_report"] = {"at": date.today().isoformat(),
                             "reporter": (r.reporter or "foreman").strip()[:32],
                             "remaining": remaining,
                             "note": r.note.strip()[:300]}
        bp["updated"] = date.today().isoformat()
        left = sum(remaining.get(m, 0) for m in required)
        # rev 27 review: the done status must be set BEFORE the write (the
        # first cut wrote "active", so the next report re-completed and the
        # honours rang twice) — and fired only on the transition.
        newly_done = (left <= 0 and total_req > 0 and bp.get("status") != "done")
        if newly_done:
            bp["status"] = "done"
        tf._write_json(BLUEPRINTS_FILE, bps)
        if newly_done:
            _complete_blueprint(bp, r.note)
            sync_pins()  # rev 28: the finished site comes off the map
        return {"blueprint": bid, "progress": bp.get("progress", 0),
                "status": bp.get("status"), "left": left}


@router.get("/api/pins")
def get_pins() -> dict[str, Any]:
    """rev 28: the live Dynmap pins — active blueprint sites + open bounties."""
    return {"pins": _load_pins(), "dynmap_port": tf.DYNMAP_PORT,
            "rcon_markers": bool(tf.DYNMAP_USE_RCON and tf._rcon_enabled())}


@router.post("/api/pins/sync")
def pins_sync() -> dict[str, Any]:
    """rev 28: reconcile pins now — state changes already sync, this is the
    manual lever after a Dynmap restart or a dmarker purge."""
    return sync_pins()


@router.get("/api/wanted")
def get_wanted() -> dict[str, Any]:
    """rev 30: the Material Wanted Board — treasury stock vs the active
    builds' needs. 'The Town Center still needs 120 oak planks.'"""
    return {"board": wanted_board()}


@router.post("/api/wanted/{bid}/deliver")
def deliver_route(bid: str, d: DeliverIn) -> dict[str, Any]:
    """rev 30: deliver materials from the shelf to a build — stock moves,
    the ledger and the blueprint's credit take the delivery."""
    return deliver_material(bid, d)