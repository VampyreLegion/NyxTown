"""Nyx Town — the Saves module (rev 24 split).

Extracted from app.py: world-save restore (throne-guarded, tarfile-audited,
rollback-safe) plus rev 24's Save Preview — what happened on a save's day,
read from the chronicle and the Gazette history, BEFORE the confirm step.
Dependencies are injected by app.py via init(); nothing here imports app.
"""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import tarfile
import time
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Any

from fastapi import APIRouter, HTTPException

import town_features as tf

router = APIRouter()

# ── injected by app.py at mount time ─────────────────────────────────────────
_deps: dict[str, Any] = {}


def init(**deps: Any) -> None:
    """Bind app-owned helpers (throne guard, bot manager, restart path, _sh)."""
    _deps.update(deps)
    globals().update(deps)


def _validate_save_archive(p: Path) -> None:
    """rev 23c: a tarfile audit — the tar CLI's exit code proves none of this.
    No `..` ANYWHERE in a path (world/../../evil passes a parts[0] check),
    EVERY entry inside world/ (a stray ops.json at the root would otherwise
    overwrite server files), and no link/device/FIFO entries."""
    try:  # rev 23d: a corrupt gzip is a 500 like every other audit failure
        with tarfile.open(p, "r:gz") as tar:
            members = tar.getmembers()
    except (tarfile.TarError, EOFError, OSError) as exc:
        raise HTTPException(status_code=500, detail=f"corrupt archive: {exc}")
    if not members:
        raise HTTPException(status_code=500, detail="empty archive")
    for m in members:
        parts = PurePosixPath(m.name).parts
        if ".." in parts or m.name.startswith("/"):
            raise HTTPException(status_code=500, detail=f"unsafe path: {m.name}")
        if not parts or parts[0] != "world":
            raise HTTPException(status_code=500, detail=f"outside world/: {m.name}")
        if not (m.isfile() or m.isdir()):
            raise HTTPException(status_code=500, detail=f"special entry: {m.name}")


def _save_day(fname: str) -> str:
    """world-2026-12-30.tar.gz -> 2026-12-30 (the day the save describes)."""
    m = re.search(r"world-(\d{4}-\d{2}-\d{2})", fname)
    return m.group(1) if m else ""


def _archive_facts(p: Path) -> dict[str, Any]:
    """rev 24: what's INSIDE a save, cheaply — member count + uncompressed size."""
    with tarfile.open(p, "r:gz") as tar:
        members = tar.getmembers()
    files = [m for m in members if m.isfile()]
    return {"entries": len(members), "files": len(files),
            "uncompressed_bytes": sum(m.size for m in files)}


@router.get("/api/saves/{fname}/preview")
async def save_preview(fname: str) -> dict[str, Any]:
    """rev 24: see what happened on a save's day BEFORE rolling back to it —
    archive facts + that day's chronicle entries + the Gazette of the day."""
    p = tf.SAVE_DIR / Path(fname).name
    if not p.name.endswith(".tar.gz") or not p.exists() \
            or not p.resolve().is_relative_to(tf.SAVE_DIR.resolve()):
        raise HTTPException(status_code=404, detail="No such save")
    day = _save_day(p.name)
    chronicle: list[dict[str, Any]] = []
    if day:
        try:
            chronicle = [e for e in tf._load_chronicle()
                         if str(e.get("date", "")).startswith(day)][:12]
        except Exception:
            chronicle = []
    paper_excerpt = ""
    hist = tf.NEWS_HISTORY_DIR / f"{day}.md" if day else None
    if hist and hist.exists():
        try:
            paper_excerpt = " ".join(hist.read_text(encoding="utf-8").split())[:600]
        except Exception:
            paper_excerpt = ""
    st = p.stat()
    try:
        facts = await asyncio.to_thread(_archive_facts, p)
    except Exception:
        facts = {"entries": None, "files": None, "uncompressed_bytes": None}
    return {"file": p.name, "date": day,
            "bytes": st.st_size, "saved_at": st.st_mtime,
            "chronicle": chronicle, "paper_excerpt": paper_excerpt, **facts}


@router.post("/api/saves/{fname}/restore")
async def restore_save(fname: str) -> dict[str, Any]:
    """Roll the world back to a save (rev 22): park the town, stop the server,
    swap the world dir (the previous one survives as world.prev-*), restart both.
    Destructive only to the live world — the tar itself never mutates."""
    p = tf.SAVE_DIR / Path(fname).name
    if (not p.name.endswith(".tar.gz") or not p.exists()
            or not p.resolve().is_relative_to(tf.SAVE_DIR.resolve())):
        raise HTTPException(status_code=404, detail="No such save")
    await _guard_throne()  # rev 23: guard FIRST — a 409 must not park a healthy town
    await bot_manager.stop()

    await asyncio.to_thread(_validate_save_archive, p)  # rev 23: verify before the world is touched
    await asyncio.to_thread(_sh, ["sudo", "systemctl", "stop", "mc-town-server"])
    await asyncio.sleep(3)
    world = tf.WORLD_DIR
    server_dir = tf.MC_SERVER_DIR
    stamp = time.strftime("%Y%m%d-%H%M%S")  # rev 23: to the second — two restores a day never collide
    prev = world.with_name(f"world.prev-{stamp}")

    def _swap() -> None:
        if world.exists():
            world.rename(prev)
        try:  # rev 23b: rc-checked with a 600s budget (the _sh helper gave 90s
            # and swallowed everything); on failure the previous world comes
            # straight back — Paper must never boot without a world.
            r = subprocess.run(["tar", "xzf", str(p), "-C", str(server_dir)],
                               capture_output=True, text=True, timeout=600)
            ok, err = r.returncode == 0, r.stderr[:200]
        except subprocess.TimeoutExpired:  # rev 23c: a timeout IS a failure
            ok, err = False, "tar timed out after 600s"
        if not ok:
            # rev 23c: a PARTIAL world/ blocks the naive rollback — clear it,
            # then bring the previous world straight back.
            if world.exists():
                shutil.rmtree(world, ignore_errors=True)
            if prev.exists():
                prev.rename(world)
            raise HTTPException(status_code=500, detail=f"extract failed: {err}")

    await asyncio.to_thread(_swap)
    await asyncio.to_thread(_sh, ["sudo", "systemctl", "start", "mc-town-server"])
    # rev 23: wait for Paper to answer RCON instead of a blind sleep(25).
    # rev 23b: a boot that never answers is REPORTED, not swallowed.
    server_answered = False
    for _ in range(20):
        ok, _out = await asyncio.to_thread(tf.rcon_command, "list")
        if ok:
            server_answered = True
            break
        await asyncio.sleep(3)
    # rev 23c: previous worlds don't accumulate forever — keep the 7 newest.
    for old in sorted(server_dir.glob("world.prev-*"), reverse=True)[7:]:
        shutil.rmtree(old, ignore_errors=True)
    restart = await restart_bots()
    return {"restored": p.name,
            "previous": prev.name if prev.exists() else None,
            "bots_pid": restart.get("pid"),
            "server_answered_rcon": server_answered}