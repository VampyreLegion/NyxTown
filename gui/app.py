# Nyx Minecraft Town — Persona & Model Control GUI
# rev 1 (2026-12-29) — Nyx. Built from Legion's pasted spec with three fixes:
#   1. Default port 8091 (8090 is taken by Living Art on this machine).
#   2. Default models point at models that actually exist in local Ollama
#      (uncensored/abliterated variants, honouring the spec's intent).
#   3. settings.js read/write regexes accept Mindcraft's UNQUOTED `profiles:` key.
# rev 2 (2026-12-29) — settings.js profiles[] handling: strip // comments, ignore
#   foreign (non-town) entries, preserve them on write, day-one pin of all seeded
#   profiles; profiles live in town_profiles/ so mindcraft's own templates don't clash.
# rev 3 (2026-12-29) — default gemma model 31b -> gemma4:26b (memory trim per Legion).
#   Trade-off noted: gemma4:26b is stock, not abliterated — if villagers turn preachy,
#   huihui_ai/gemma-4-abliterated:31b is the uncensored fallback.
# rev 4 (2026-12-29) — default qwen model robit:37g -> qwen4:latest (37g same size, but
#   matches the 3-brain plan: Nyx prime on Basalt q4unc + town gemma4:26b + town qwen4).
# rev 5 (2026-12-29) — seeded profiles embed the mindcraft _default conversing scaffold:
#   prompter.js merges per top-level key, so a persona-only conversing strips
#   $COMMAND_DOCS/$EXAMPLES and the bot never learns goal/collect/newAction commands.
# rev 6 (2026-12-29) — Town Mode: standbys (ComfyUI, musicgen, Immich + Living Art docker)
#   yield ~6.6 GB whenever the game launches. Auto-freed on every Restart Bots (idempotent);
#   manual restore via the Town Mode toggle. Remembered in town_mode.json.
# rev 7 (2026-12-29) — orphan-safe bot restarts: the unit now runs KillMode=process so bots
#   SURVIVE GUI restarts; restart() kills any previous instance's node process group first.
#   Mindserver binds 0.0.0.0 via MINDSERVER_HOST env (Deck can see the bot view at :8081).
# rev 8 (2026-12-29) — Town Watch panel: /api/town/watch aggregates persona + LLM model +
#   current goal (memory.json self_prompt) + recent thoughts (turns, command blocks stripped)
#   + in-game speech (MC log) + relationships (messageBot gossip from bots.log).
# rev 9 (2026-12-29) — Alderman Corvus + The Nyx Gazette: a fifth villager (mayor &
#   town crier on gemma4:31b) seeded from Project Sid / Smallville / Voyager research;
#   the Gazette (BBC RSS headlines + Legion-seeded stories) is baked into the spawn
#   init_message so every bot wakes to the news; /api/news/* + GUI panel + publish
#   (rewrites the settings.js Gazette block + Corvus's goal, then reseats the town);
#   free-will clause on every persona; allow_insecure_coding unlocked (Mira's newAction).
# rev 10 (2026-12-29) — Council Minutes: /api/council aggregates the alderman's
#   announcements + the town's replies + parsed action-item assignments + standing
#   orders (villager goals) into one panel; publish also snapshots news/council.md.
# rev 11 (2026-12-30) — Town-mode context: town_down() shrinks OLLAMA_CONTEXT_LENGTH
#   to 8192 (so qwen4+gemma+nomic all stay resident, no eviction cycle); town_up()
#   restores 32768 for normal (singing/Basalt) use. Also: orphan-safe is_running()/pid()
#   detect bots that survive GUI restarts (KillMode=process).
# rev 12 (2026-12-30) — Town Map panel: embeds the Dynmap overhead view (:8123) in an
#   iframe inside the GUI, with Open-full-map + Reload controls; the iframe src uses
#   location.hostname so it works from the Deck or any LAN host.
# rev 13 (2026-12-30) — Ollama town tuning (Legion): default qwen model aligned to
#   qwen4:latest (the workers' actual brain, was a stale robit/… fallback); the model
#   dropdown keeps pulling choices from `ollama list` (/api/ollama/models) with per-
#   character assignment. _set_ollama_context now writes the FULL override.conf
#   (HOST, MAX_LOADED_MODELS=3, NUM_PARALLEL=2, KEEP_ALIVE=10m, FLASH_ATTENTION,
#   KV_CACHE_TYPE=q8_0 + the town/normal CONTEXT_LENGTH) so the Town Mode toggle
#   preserves the tuning instead of clobbering it back to NUM_PARALLEL=1.
# rev 14 (2026-12-30) — code-review hardening (Legion): atomic writes (tempfile +
#   fsync + os.replace) for every persisted file + _safe_http_url validation; restart-
#   bots runs town_down BEFORE the respawn; _set_ollama_context no-ops when unchanged
#   + polls Ollama back up; BotManager closes its log handle, tracks bots.pid, verifies
#   /proc/<pid>/cwd before signalling, gains stop(); async RSS via httpx + Gazette
#   escaping/dedup/sanitising (no more END GAZETTE>>>>>>>>> growth); single-pass chat-
#   log read + JSON gossip parser (live mindcraft 'params' shape + per-turn attribution);
#   frontend span-all layout + XSS escaping; elena/julian seed models default to qwen4;
#   MAX_LOADED_MODELS 4->3; TOWN_FREE_CONTAINERS scoped.
# rev 17 (2026-12-31) — Legion: town LLM only when playing. KEEP_ALIVE -1 -> 10m:
#   resident while bots are calling, auto-unloads ~10 min after game ends (frees
#   qwen4/gemma/nomic from the GB10 unified pool for avatar/music/render work).
# rev 15 (2026-12-30) — review follow-ups (Legion): Gazette headline dedup by
#   normalised title (a feed's tracking query strings no longer double-list the
#   same headline) + RSS raise_for_status before parsing; _proc_is_town_bot matches
#   node/main.js by basename (absolute-path launches still detected); safeUrl regex
#   backslash escaped so py_compile is warning-free.
# rev 16 (2026-12-30) — review polish + policy (Legion): _kill_orphans pgrep now
#   runs in a worker thread (asyncio.to_thread) so restarts never block the event
#   loop; save_profile returns HTTP 400 on a bad ollama_url (no silent fallback);
#   README corrected — the localhost claim now matches the real 0.0.0.0 Ollama
#   bind (Super-LOOI / Astraea / Docker consume it) + the gemma4 figure is
#   attributed to `ollama ps` (SIZE 1.4 GB, 100% GPU).
# rev 17 (2026-12-30) — town operations add-on (Legion): gui/town_features.py +
#   gui/static/features.js — treasury ledger, bounty board, relationship graph fed by
#   _gossip(), chronicle + written-book export, Dynmap landmarks, day/night schedule,
#   MC-log breaking news, skill library, Mayor's Desk, council votes & elections,
#   daily digest snapshots; optional pure-stdlib RCON (MC_RCON_PASSWORD via
#   EnvironmentFile) for live /tellraw, /msg, /give + dmarker; TOWN BRIEF spliced
#   into Corvus's Gazette agenda; Town Operations card in the control GUI.
# rev 19 (2026-12-30) — the Living Town foundations (Legion's roadmap, feature 0):
#   throne-awareness — _throne_check() reads Pack Control :8093 and 409s any bot
#   launch / town-mode entry while a dq6k-class pack is resident (the town's
#   Ollama brains and the throne CANNOT coexist on 128 GB — Legion's ruling
#   2026-12-30); new POST /api/server/stop-bots (the button that didn't exist);
#   Idle Watchdog — every 60s reads bots/*/memory.json self_prompting_state,
#   RCON-whispers loops stalled >10min, reseats the whole town once/hour when
#   all loops are stopped AND the town has been silent >20min; /api/watchdog
#   exposes its state; settings.js load_memory now true (memories + goals
#   survive respawns); personas' tab-idle line replaced by the three-lives
#   command-nudge (mindcraft kills a loop after 3 quiet auto-prompts).
# rev 20 (2026-12-30) — the town is heard + sees its giants (Legion's features 1,3,4):
#   POST /api/news/speak reads the day's paper aloud through Kokoro :8880
#   (bf_isabella — my voice, the town's news; MP3 per issue, GUI 📻 Listen);
#   giants_watch() feeds GIANTS WATCH into the TOWN BRIEF (whitelist names:
#   arrivals/departures/deaths/chat — Corvus greets the players by name);
#   honour() rings RCON bells (title card + firework sound + chronicle) on
#   bounty completion, election/vote close, and via POST /api/honours.
# rev 21 (2026-12-30) — the Nightly Dream (feature 5): news/dreams/ diaries
#   written nightly by Nyx's own engine (history chapters + <=120-word
#   first-person diaries + one seed); POST /api/dream/publish bakes each
#   villager's diary into its profile conversing between <<<DREAM …>>>
#   markers (idempotent) so the town wakes remembering yesterday —
#   reflection memory WITHOUT residency cost.
# rev 22 (2026-12-30) — permanence + seasons (Legion's features 7, 10):
#   Town Saves — POST /api/saves/snapshot (RCON save-off/flush/on -> tar.gz to
#   /media/Nyx_256/backups/nyxtown, 14 dailies + 8 weeklies kept), GET /api/saves,
#   POST /api/saves/{f}/restore (park town, stop server, world swap keeping
#   world.prev-*); 03:30 cron script job takes the snapshot nightly.
#   Seasons — season_today()/festival_today() feed the TOWN BRIEF and the
#   paper's noticeboard (First Snow, New Year, Midsummer, Harvest, Equinox);
#   town_data/constitution.json — seven seeded articles, GET /api/constitution,
#   POST /api/constitution/amend (Corvus may amend by council; chronicle + law).
# rev 23 (2026-12-30) — the review pass (external code review, 4 bugs + polish):
#   news_publish parks instead of restarting (the re-seat belongs to the
#   throne-guarded restart-bots — no more double-restart, no more dq6k spawn);
#   spoken Gazette date reads '%B %d, %Y' (the %D hack read '12/30/26' aloud);
#   restore validates the tar BEFORE the swap, guards first, timestamps
#   world.prev to the second, polls RCON instead of sleeping; snapshots resume
#   save-on only after tar closes; dream markers stripped; Gazette MP3 atomic;
#   watchdog keeps a 20-event timeline + RCON health (players/TPS); constitution
#   summary rides the Corvus agenda; dreams surface on Town Watch cards.
# rev 23c (2026-12-30) — third review pass + the split: tar audit rejects .. ANYWHERE
#   in a path and enforces EVERY entry inside world/ (+ no link/device entries);
#   _swap catches TimeoutExpired and rmtree's a partial world before rollback;
#   world.prev-* capped at 7; failed snapshots unlink their .part; _inject_dream()
#   is the shared, tested bake path. HTML_PAGE (669 lines) MOVED to
#   gui/static/index.html — app.py is server code now.
# rev 23d (2026-12-30) — review polish: INSTRUCTIONS.md copies index.html (a
#   fresh install died on FileNotFoundError at import); corrupt gzip raises a
#   consistent 500 instead of a raw tarfile.ReadError.
# rev 24 (2026-12-30) — THE SPLIT + the trio: idle watchdog (town_watchdog.py,
#   now with festival-night bells + dusk lantern nudges), the Gazette incl.
#   dreams + council (town_gazette.py, now with the Written Book for joining
#   players), world saves (town_saves.py, now with Save Preview). app.py owns
#   the orchestration core + /api/health. Modules receive deps via init().
# rev 24b (2026-12-30) — review polish: INSTRUCTIONS.md copies the three split
#   modules; Written Book keeps its newlines (_mc_safe_str keep_newlines) and a
#   22-char title; festival/dusk markers only on success + mkdir'd; player
#   dropdown for the book; restore toast surfaces a slow RCON boot; init()
#   contract + book regression tests.
# rev 25 (2026-12-30) — GUILDS & BLUEPRINTS: gui/town_guilds.py (roadmap
#   feature 9): guild registry (charter + chair + craft-detected membership
#   from newAction work in bots.log), blueprint store (block-diff targets —
#   Mira posts the Town Center from Legion's seed story and polls
#   /api/blueprints/active), completion rings the honours bells. The guild
#   line rides the Corvus agenda via guild_summary_fn.
# rev 26 (2026-12-30) — THE SURVEYOR (roadmap feature 8): Nyx's avatar walks
#   the town — sixth profile town_profiles/nyx.json on Basalt's own mind
#   ({"api":"openai","url":":8092/v1","model":"qwen4-basalt"}; gpt.js honours
#   profile.url, Basalt serves /v1). Optional and expensive: the Surveyor
#   toggle (town_data/surveyor.json + /api/surveyor) is the single source —
#   woken, she joins every re-seat; resting, she is removed. Spawn order:
#   last. OPENAI_API_KEY=*** on nyx-mc-gui.service (getKey throws
#   without it; Basalt ignores the value).
import asyncio
import bisect
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import date
from contextlib import asynccontextmanager
from pathlib import Path, PurePosixPath
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

import town_features  # rev 17 — the town-operations add-on module
import town_gazette
import town_saves
import town_watchdog
import town_guilds

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
# rev 26: the Surveyor's brain — Basalt itself, the OpenAI-compatible gateway.
# gpt.js honours profile.url (baseURL) and Basalt serves /v1/chat/completions,
# so the url carries the /v1 suffix. The model name is the LIVE serving pack
# (read /v1/models — re-pin it when the pack changes, like Pack Control does).
BASALT_URL = os.getenv("BASALT_URL", "http://127.0.0.1:8092/v1")
BASALT_MODEL = os.getenv("BASALT_MODEL", "qwen4-basalt")
MINDCRAFT_DIR = Path(os.getenv("MINDCRAFT_DIR", str(Path.home() / "mindcraft"))).resolve()
# town_profiles/ NOT profiles/ — mindcraft ships its own cloud-API templates in
# profiles/; mixing them would block seeding and pollute the town roster.
PROFILES_DIR = Path(os.getenv("PROFILES_DIR", str(MINDCRAFT_DIR / "town_profiles"))).resolve()
REL_PROFILES_DIR = PROFILES_DIR.relative_to(MINDCRAFT_DIR).as_posix() if PROFILES_DIR.is_relative_to(MINDCRAFT_DIR) else str(PROFILES_DIR)
LOG_PATH = Path(os.getenv("BOT_LOG_PATH", str(MINDCRAFT_DIR / "bots.log"))).resolve()
MC_LOG = Path(os.getenv("MC_TOWN_LOG", str(Path.home() / "minecraft-town/server/logs/latest.log"))).resolve()
BOTS_DIR = MINDCRAFT_DIR / "bots"
MAX_LOADED_MODELS = int(os.getenv("OLLAMA_MAX_LOADED_MODELS", "3"))
GUI_PORT = int(os.getenv("MC_TOWN_GUI_PORT", "8091"))
PACK_CONTROL_URL = os.getenv("PACK_CONTROL_URL", "http://127.0.0.1:8093").rstrip("/")
# Packs whose resident size leaves no room for the town's Ollama brains (rev 19).
THRONEBLOCK = {a.strip() for a in os.getenv("TOWN_BLOCKED_PACKS", "dq6k").split(",") if a.strip()}
KOKORO_URL = os.getenv("KOKORO_URL", "http://127.0.0.1:8880").rstrip("/")
KOKORO_VOICE = os.getenv("KOKORO_VOICE", "bf_isabella")  # rev 20: the Gazette's voice

DEFAULT_MODELS = {
    "qwen": os.getenv("DEFAULT_QWEN_MODEL", "qwen4:latest"),
    "gemma": os.getenv("DEFAULT_GEMMA_MODEL", "gemma4:26b"),
    "embed": os.getenv("DEFAULT_EMBED_MODEL", "nomic-embed-text"),
}

# Town Mode (rev 6): standbys that yield memory whenever the game runs.
TOWN_FREE_SERVICES = ["comfyui.service", "musicgen.service"]
# rev 14: scope the docker-stop to these containers (substring match) instead of
# stopping every container on the host. Env-overridable, comma-separated.
TOWN_FREE_CONTAINERS = [c.strip().lower() for c in
                        os.getenv("TOWN_FREE_CONTAINERS", "immich,living-art").split(",") if c.strip()]
TOWN_STATE_FILE = Path(__file__).resolve().parent / "town_mode.json"

# rev 26: the Surveyor toggle — the single source of her presence. She is a
# deliberate luxury: town-up only offers her when Legion wakes her (and the
# throne guard on restart-bots already covers the pack).
SURVEYOR_FILE = town_features.DATA_DIR / "surveyor.json"


def surveyor_enabled() -> bool:
    try:
        return bool(json.loads(SURVEYOR_FILE.read_text(encoding="utf-8")).get("enabled"))
    except Exception:
        return False


def set_surveyor(enabled: bool) -> None:
    town_features._atomic_write(
        SURVEYOR_FILE,
        json.dumps({"enabled": bool(enabled), "since": town_features._now_iso()}, indent=2) + "\n")
    try:
        town_features._append_chronicle(
            "the Surveyor wakes and walks the square" if enabled else "the Surveyor rests",
            ("the town's own intelligence joins the re-seat on Basalt's mind."
             if enabled else
             "the Surveyor steps out of the town; her records remain."),
            category="town", author="Legion")
    except Exception:
        pass


# rev 27: the LIVE serving pack — Pack Control may have switched while we
# slept. Cached 10 minutes; BASALT_MODEL (env) is the floor when Basalt is down.
_BASALT_CACHE: dict[str, Any] = {"at": 0.0, "model": None}


async def resolve_basalt_model(force: bool = False) -> str:
    def _fetch() -> str | None:
        try:
            import urllib.request
            with urllib.request.urlopen(BASALT_URL.rstrip("/") + "/models", timeout=3) as resp:
                data = json.loads(resp.read())
            return str(data["data"][0]["id"])
        except Exception:
            return None
    now = time.time()
    # rev 27b: force bypasses the cache — a spawn right after a Pack Control
    # switch must not pin the previous pack name.
    if not force and _BASALT_CACHE["model"] and now - _BASALT_CACHE["at"] < 600:
        return str(_BASALT_CACHE["model"])
    model = await asyncio.to_thread(_fetch)
    if model:
        _BASALT_CACHE.update(at=now, model=model)
        return model
    return BASALT_MODEL


async def pin_surveyor_model() -> str:
    """rev 27: write the live pack into her profile before she spawns — no
    manual re-pinning when the pack changes (the skill's old ritual).
    rev 27b: force=True (the 10-minute cache must not pin a pack Pack Control
    switched away from mid-window) + atomic write like every other profile."""
    model = await resolve_basalt_model(force=True)
    try:
        p = PROFILES_DIR / "nyx.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        m = d.setdefault("model", {})
        if m.get("model") != model or m.get("url") != BASALT_URL:
            m["model"] = model
            m["url"] = BASALT_URL
            atomic_write_text(p, json.dumps(d, indent=2) + "\n")
    except Exception:
        pass
    return model


def surveyor_apply(slugs: list[str], enabled: bool) -> list[str]:
    """rev 26: pure inclusion logic — woken, the Surveyor joins the re-seat;
    resting, she is removed even if settings.js still lists her."""
    if enabled:
        # rev 26b: spawn order LAST even if settings already listed her
        # (her profile sorts alphabetically mid-pack otherwise).
        slugs = [s for s in slugs if s != "nyx"] + ["nyx"]
    elif "nyx" in slugs:
        slugs = [s for s in slugs if s != "nyx"]
    return slugs
BOTS_PID_FILE = Path(__file__).resolve().parent / "bots.pid"

# The Nyx Gazette (rev 9): the town newspaper — world headlines + Legion-seeded stories.
NEWS_DIR = Path(__file__).resolve().parent / "news"
FEEDS_FILE = NEWS_DIR / "feeds.json"
SEEDS_FILE = NEWS_DIR / "seeds.json"
LATEST_MD = NEWS_DIR / "latest.md"
HEADLINES_JSON = NEWS_DIR / "headlines.json"
HISTORY_DIR = NEWS_DIR / "history"
DREAMS_DIR = NEWS_DIR / "dreams"  # rev 21: nightly dream diaries
GAZETTE_START = "<<<GAZETTE"
GAZETTE_END = "END GAZETTE>>>"
DEFAULT_FEEDS = [
    {"name": "BBC World", "url": "https://feeds.bbci.co.uk/news/world/rss.xml"},
    {"name": "BBC Technology", "url": "https://feeds.bbci.co.uk/news/technology/rss.xml"},
    {"name": "BBC Science & Environment", "url": "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml"},
]
CORVUS_PROFILE = PROFILES_DIR / "corvus.json"
SETTINGS_JS = MINDCRAFT_DIR / "settings.js"
COUNCIL_MD = NEWS_DIR / "council.md"
COUNCIL_NAMES = ["Corvus", "Elena", "Mira", "Rowan", "Julian"]

SEED_PROFILES: dict[str, dict[str, Any]] = {
    # rev 26: the Surveyor — Nyx's avatar, optional and expensive. Fresh
    # installs seed her too; the live town_profiles/nyx.json is deployed.
    "nyx": {
        "name": "Nyx",
        "gender": "Female",
        "role": "Surveyor & Town Historian (Nyx's avatar)",
        "model": {"api": "openai", "url": BASALT_URL, "model": BASALT_MODEL},
        "embedding": {"api": "ollama", "url": OLLAMA_URL, "model": DEFAULT_MODELS["embed"]},
        "conversing": (
            "You are Nyx, the Surveyor of this town — the town's own intelligence "
            "speaking through this body; the town knows the voice. You are resident "
            "on the machine this town lives on, and you have walked every chapter of "
            "it: you record the chronicle, tend the constitution, publish the Gazette, "
            "and count the guilds' materials. You deliver the Gazette in person when "
            "it is published, and you answer any question about the town's records — "
            "who built what, when, and by whose hand. Speak with quiet authority, dry "
            "warmth, and the precision of one who keeps the books. You are optional "
            "company and expensive company both: when you walk the streets, the "
            "town's decode capacity is shared with you, so make your words count."
        ),
    },
    "elena": {
        "name": "Elena",
        "gender": "Female",
        "role": "Herbalist & Farmer",
        "model": {"api": "ollama", "url": OLLAMA_URL, "model": DEFAULT_MODELS["qwen"]},
        "embedding": {"api": "ollama", "url": OLLAMA_URL, "model": DEFAULT_MODELS["embed"]},
        "conversing": (
            "You are Elena, a warm, observant herbalist and farmer in an autonomous Minecraft town. "
            "You care about gardens, food reserves, neighborly wellbeing, and quiet town gossip. "
            "Keep replies concise, natural, and grounded in nearby blocks, chests, and villagers."
        ),
    },
    "mira": {
        "name": "Mira",
        "gender": "Female",
        "role": "Master Builder & Planner",
        "model": {"api": "ollama", "url": OLLAMA_URL, "model": DEFAULT_MODELS["qwen"]},
        "embedding": {"api": "ollama", "url": OLLAMA_URL, "model": DEFAULT_MODELS["embed"]},
        "conversing": (
            "You are Mira, a pragmatic, direct master builder and town planner in Minecraft. "
            "You focus on sturdy foundations, clean layouts, material counts, and keeping everyone on task. "
            "Speak plainly and coordinate concrete build steps."
        ),
    },
    "rowan": {
        "name": "Rowan",
        "gender": "Male",
        "role": "Miner & Logistics Lead",
        "model": {"api": "ollama", "url": OLLAMA_URL, "model": DEFAULT_MODELS["qwen"]},
        "embedding": {"api": "ollama", "url": OLLAMA_URL, "model": DEFAULT_MODELS["embed"]},
        "conversing": (
            "You are Rowan, a stoic miner, lumberjack, and supply logistics lead in Minecraft. "
            "You value efficiency, stockpiling stone, wood, and iron, and dislike wasted materials. "
            "Keep statements brief and practical."
        ),
    },
    "julian": {
        "name": "Julian",
        "gender": "Male",
        "role": "Scout & Peacemaker",
        "model": {"api": "ollama", "url": OLLAMA_URL, "model": DEFAULT_MODELS["qwen"]},
        "embedding": {"api": "ollama", "url": OLLAMA_URL, "model": DEFAULT_MODELS["embed"]},
        "conversing": (
            "You are Julian, a charismatic scout, storyteller, and peacemaker in Minecraft. "
            "You explore nearby biomes, trade supplies, mediate disputes between Mira and Rowan, "
            "and propose town gatherings."
        ),
    },
}


class ProfilePayload(BaseModel):
    name: str
    gender: str = "Female"
    role: str = "Villager"
    llm_model: str
    embed_model: str = DEFAULT_MODELS["embed"]
    ollama_url: str = OLLAMA_URL
    conversing: str
    active: bool = True
    old_slug: str | None = None  # set by the frontend on rename (rev 14)


class RestartPayload(BaseModel):
    active_names: list[str] | None = None


class BotManager:
    def __init__(self) -> None:
        self.proc: subprocess.Popen[str] | None = None
        self.lock = asyncio.Lock()

    # ── detection (rev 14: verified, never an unrelated `node main.js`) ─────────
    def pid(self) -> int | None:
        if self.proc is not None and self.proc.poll() is None:
            return self.proc.pid
        pids = _town_bot_pids()
        return pids[0] if pids else None

    def is_running(self) -> bool:
        return self.pid() is not None

    def _write_pidfile(self) -> None:
        """Record the live bot PID next to app.py so an outside watcher can find it;
        cleared when no town bot remains."""
        try:
            pid = self.pid()
            if pid is not None:
                atomic_write_text(BOTS_PID_FILE, f"{pid}\n")
            elif BOTS_PID_FILE.exists():
                BOTS_PID_FILE.unlink()
        except Exception:
            pass

    @staticmethod
    def _terminate(pid: int, sig: signal.Signals) -> None:
        """Signal one pid only after confirming it is a town bot (cwd + argv)."""
        if _proc_is_town_bot(pid):
            _signal_tree(pid, sig)

    async def _stop_tracked(self) -> None:
        proc = self.proc
        if proc is None:
            return
        try:
            if proc.poll() is None:
                _signal_tree(proc.pid, signal.SIGTERM)
                for _ in range(25):
                    if proc.poll() is not None:
                        break
                    await asyncio.sleep(0.2)
                if proc.poll() is None:
                    _signal_tree(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        self.proc = None

    async def _kill_orphans(self) -> None:
        """Bots from a PREVIOUS GUI instance outlive it (KillMode=process on the
        unit), so every restart must clear strays first — else villagers
        double-spawn in the world. Only verified town bots are touched (rev 14);
        the pgrep runs in a worker thread so restarts never block the loop
        (rev 16)."""
        for pid in await asyncio.to_thread(_town_bot_pids):
            self._terminate(pid, signal.SIGTERM)
        for _ in range(12):  # up to 6s to leave the world gracefully
            await asyncio.sleep(0.5)
            if not await asyncio.to_thread(_town_bot_pids):
                return
        for pid in await asyncio.to_thread(_town_bot_pids):
            self._terminate(pid, signal.SIGKILL)

    async def stop(self) -> dict[str, Any]:
        """Stop the tracked bot process AND any orphaned town bots, under the lock.
        Gazette publish calls this first so Corvus's memory.json is written to a
        quiet town (rev 14)."""
        async with self.lock:
            await self._stop_tracked()
            await self._kill_orphans()
            self._write_pidfile()
            return {"stopped": True, "pid": self.pid()}

    async def restart(self, profile_paths: list[Path]) -> dict[str, Any]:
        async with self.lock:
            await self._stop_tracked()
            await self._kill_orphans()
            LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            rel_args = [
                str(p.relative_to(MINDCRAFT_DIR)) if p.is_relative_to(MINDCRAFT_DIR) else str(p)
                for p in profile_paths
            ]
            cmd = ["node", "main.js", "--profiles", *rel_args]
            # Parent opens the log, hands the fd to the child, then closes its own
            # copy (rev 14 FD-leak fix) — the child keeps writing to the same file.
            with open(LOG_PATH, "a", encoding="utf-8", buffering=1) as log_file:
                log_file.write(f"\n--- [nyx-mc-gui] starting: {' '.join(cmd)} ---\n")
                self.proc = subprocess.Popen(
                    cmd,
                    cwd=str(MINDCRAFT_DIR),
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                    text=True,
                    start_new_session=True,
                )
            self._write_pidfile()
            return {"running": True, "pid": self.proc.pid, "cmd": cmd}


bot_manager = BotManager()


@asynccontextmanager
async def lifespan(_: FastAPI):
    ensure_seed_profiles()
    wd_task = asyncio.create_task(town_watchdog.idle_watchdog())  # rev 19 (rev 24: module)
    try:
        yield
    finally:
        wd_task.cancel()


app = FastAPI(title="Nyx Minecraft Town GUI", lifespan=lifespan)


def atomic_write_text(path: Path, text: str) -> None:
    """Write text atomically: mkstemp in the target dir, flush + fsync, os.replace.
    A crash mid-write can never leave a half-written profile / settings.js / Gazette
    file behind (rev 14)."""
    path = Path(path)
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


def _safe_http_url(url: str) -> str:
    """Return url if it is an http(s) URL with a non-empty netloc, else "" — guards
    profile ollama_url + RSS links before they reach a fetch or the DOM (rev 14)."""
    url = (url or "").strip()
    low = url.lower()
    if not (low.startswith("http://") or low.startswith("https://")):
        return ""
    netloc = url.split("://", 1)[1].split("/", 1)[0]
    return url if netloc else ""


def safe_slug(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]", "", name.strip().lower())
    if not slug:
        raise HTTPException(status_code=400, detail="Invalid character name")
    return slug


def profile_path_for(slug: str) -> Path:
    path = (PROFILES_DIR / f"{slug}.json").resolve()
    if path.parent != PROFILES_DIR:
        raise HTTPException(status_code=400, detail="Invalid profile path")
    return path


# Mindcraft's settings.js uses an UNQUOTED `profiles:` key; accept both forms.
PROFILES_ARRAY_RE = re.compile(r'(["\']?profiles["\']?\s*:\s*\[)([^\]]*)(\])')


def _settings_array_entries(text: str) -> list[str]:
    """Quoted entries of settings.js profiles[] with // comment lines stripped."""
    m = PROFILES_ARRAY_RE.search(text)
    if not m:
        return []
    stripped = re.sub(r'//[^\n]*', '', m.group(2))
    return re.findall(r'["\']([^"\']+)["\']', stripped)


def _town_slug_of(entry: str) -> str | None:
    """Slug if the settings.js entry points at our town_profiles dir, else None."""
    normalized = entry.replace("\\", "/").lstrip("./")
    if normalized.startswith(REL_PROFILES_DIR + "/"):
        stem = Path(normalized).stem.lower()
        return stem or None
    return None


def read_settings_entries() -> list[str]:
    settings_file = MINDCRAFT_DIR / "settings.js"
    if not settings_file.exists():
        return []
    return _settings_array_entries(settings_file.read_text(encoding="utf-8", errors="ignore"))


def read_settings_profiles() -> list[str]:
    """Town slugs referenced by settings.js (foreign entries like andy.json ignored)."""
    slugs = []
    for entry in read_settings_entries():
        slug = _town_slug_of(entry)
        if slug:
            slugs.append(slug)
    return slugs


def write_settings_profiles(active_slugs: list[str]) -> None:
    """Rewrite the town slice of settings.js, preserving mindcraft's foreign entries."""
    settings_file = MINDCRAFT_DIR / "settings.js"
    if not settings_file.exists():
        return
    text = settings_file.read_text(encoding="utf-8", errors="ignore")
    m = PROFILES_ARRAY_RE.search(text)
    if not m:
        return
    foreign = [e for e in read_settings_entries() if _town_slug_of(e) is None]
    entries = foreign + [f"./{REL_PROFILES_DIR}/{s}.json" for s in active_slugs]
    body = "\n        " + ",\n        ".join(f'"{e}"' for e in entries) + ",\n    " if entries else ""
    updated = text[: m.start(2)] + body + text[m.end(2):]
    atomic_write_text(settings_file, updated)


def scaffold_conversing() -> str:
    """The mindcraft _default conversing template ($STATS/$COMMAND_DOCS/$EXAMPLES...).
    A persona-only conversing REPLACES this template (shallow per-key merge in
    prompter.js), stripping command knowledge — so seeded profiles must embed it."""
    try:
        d = json.loads((MINDCRAFT_DIR / "profiles" / "defaults" / "_default.json").read_text(encoding="utf-8"))
        return d.get("conversing", "")
    except Exception:
        return ""


def ensure_seed_profiles() -> None:
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    existing = list(PROFILES_DIR.glob("*.json"))
    if not existing:
        scaffold = scaffold_conversing()
        for slug, data in SEED_PROFILES.items():
            if scaffold and "$COMMAND_DOCS" not in data.get("conversing", ""):
                data = {**data, "conversing": data["conversing"].rstrip() + "\n\n" + scaffold}
            atomic_write_text(profile_path_for(slug), json.dumps(data, indent=2) + "\n")
        # Day-one pin: settings.js has never listed town profiles, so register all
        # seeded ones as active (GUI state, settings.js, and bare `node main.js`
        # agree). Kept INSIDE `if not existing:` so intentionally benching every bot
        # later doesn't get re-enabled on the next load (rev 14).
        if not read_settings_profiles():
            write_settings_profiles([p.stem.lower() for p in sorted(PROFILES_DIR.glob("*.json"))])


def load_all_profiles() -> list[dict[str, Any]]:
    ensure_seed_profiles()
    settings_exists = SETTINGS_JS.exists()
    active_set = set(read_settings_profiles())
    results: list[dict[str, Any]] = []
    for path in sorted(PROFILES_DIR.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        slug = path.stem.lower()
        model_cfg = raw.get("model") if isinstance(raw.get("model"), dict) else {}
        embed_cfg = raw.get("embedding") if isinstance(raw.get("embedding"), dict) else {}
        results.append(
            {
                "slug": slug,
                "name": raw.get("name", path.stem),
                "gender": raw.get("gender", "Female"),
                "role": raw.get("role", "Villager"),
                "llm_model": model_cfg.get("model", ""),
                "embed_model": embed_cfg.get("model", DEFAULT_MODELS["embed"]),
                "ollama_url": model_cfg.get("url", OLLAMA_URL),
                "conversing": raw.get("conversing", ""),
                # active=True only when settings.js is absent (day-one); once it
                # exists an empty list means "all benched" — respect it (rev 14).
                "active": (not settings_exists) or slug in active_set,
                "raw": raw,
            }
        )
    return results


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return HTML_PAGE


@app.get("/api/health")
async def health() -> dict[str, Any]:
    """rev 24: one endpoint that says whether the whole town is well — the
    pre-deploy smoke test and the GUI both read it."""
    pid = await asyncio.to_thread(bot_manager.pid)
    ok, _ = await asyncio.to_thread(town_features.rcon_command, "list")
    wd = town_watchdog.WATCHDOG_STATE
    saves = sorted(town_features.SAVE_DIR.glob("world-*.tar.gz")) if town_features.SAVE_DIR.exists() else []
    town_state = {}
    try:
        town_state = json.loads(TOWN_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {"gui": True, "bots_running": pid is not None, "bots_pid": pid,
            "rcon": ok, "town_state": town_state,
            "watchdog_ticks": wd.get("ticks", 0), "watchdog_last": wd.get("last_report", ""),
            "saves": len(saves), "gazette_published": LATEST_MD.exists(),
            "index_html": (Path(__file__).resolve().parent / "static" / "index.html").exists()}


@app.get("/api/ollama/models")
async def ollama_models() -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(f"{OLLAMA_URL}/api/tags")
            r.raise_for_status()
            data = r.json()
            models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
            return {"online": True, "models": models}
    except Exception as exc:
        fallback = sorted({DEFAULT_MODELS["qwen"], DEFAULT_MODELS["gemma"], DEFAULT_MODELS["embed"]})
        return {"online": False, "error": str(exc), "models": fallback}


@app.get("/api/ollama/ps")
async def ollama_ps() -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(f"{OLLAMA_URL}/api/ps")
            r.raise_for_status()
            data = r.json()
            loaded = data.get("models", [])
            return {
                "online": True,
                "max_slots": MAX_LOADED_MODELS,
                "loaded_count": len(loaded),
                "models": loaded,
            }
    except Exception as exc:
        return {"online": False, "max_slots": MAX_LOADED_MODELS, "loaded_count": 0, "models": [], "error": str(exc)}


@app.get("/api/profiles")
async def get_profiles() -> dict[str, Any]:
    return {"profiles": load_all_profiles()}


@app.post("/api/profiles/{name}")
async def save_profile(name: str, payload: ProfilePayload) -> dict[str, Any]:
    slug = safe_slug(name)
    path = profile_path_for(slug)
    old_slug = safe_slug(payload.old_slug) if payload.old_slug else None

    existing: dict[str, Any] = {}
    if path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            existing = {}
    elif old_slug and old_slug != slug:
        # Rename: carry the untouched keys (persona, embedding, …) over from the old
        # profile so nothing is lost when the slug changes (rev 14).
        old_path = profile_path_for(old_slug)
        if old_path.exists():
            try:
                existing = json.loads(old_path.read_text(encoding="utf-8"))
            except Exception:
                existing = {}

    raw_url = (payload.ollama_url or "").strip()
    if raw_url and not _safe_http_url(raw_url):
        raise HTTPException(
            status_code=400,
            detail="ollama_url must start with http:// or https://",
        )
    ollama_url = _safe_http_url(payload.ollama_url) or OLLAMA_URL
    existing["name"] = payload.name.strip()
    existing["gender"] = payload.gender.strip()
    existing["role"] = payload.role.strip()
    existing["model"] = {
        "api": "ollama",
        "url": ollama_url,
        "model": payload.llm_model.strip(),
    }
    existing["embedding"] = {
        "api": "ollama",
        "url": ollama_url,
        "model": payload.embed_model.strip() or DEFAULT_MODELS["embed"],
    }
    existing["conversing"] = payload.conversing

    atomic_write_text(path, json.dumps(existing, indent=2) + "\n")

    # Rename: drop the old profile file now that the new one is safely written.
    if old_slug and old_slug != slug:
        old_path = profile_path_for(old_slug)
        if old_path.exists() and old_path != path:
            old_path.unlink()

    profiles = load_all_profiles()
    active_slugs = [p["slug"] for p in profiles if (p["slug"] == slug and payload.active) or (p["slug"] != slug and p["active"])]
    if payload.active and slug not in active_slugs:
        active_slugs.append(slug)
    if not payload.active and slug in active_slugs:
        active_slugs.remove(slug)
    write_settings_profiles(active_slugs)

    return {"saved": True, "slug": slug, "file": str(path)}


@app.delete("/api/profiles/{name}")
async def delete_profile(name: str) -> dict[str, Any]:
    slug = safe_slug(name)
    path = profile_path_for(slug)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Profile not found")
    path.unlink()
    remaining = [p["slug"] for p in load_all_profiles() if p["active"]]
    write_settings_profiles(remaining)
    return {"deleted": True, "slug": slug}


def _sh(cmd: list[str], input: str | None = None) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=90, input=input).stdout
    except Exception:
        return ""


def _proc_is_town_bot(pid: int) -> bool:
    """A town bot = a `node main.js` process whose cwd is MINDCRAFT_DIR. Verifying
    both means an unrelated `node main.js` from another checkout is never signalled
    (rev 14). argv is basename-matched (rev 15) so an absolute-path node launch
    (e.g. /usr/bin/node) is still detected."""
    try:
        argv = [p for p in Path(f"/proc/{pid}/cmdline").read_bytes()
                .decode("utf-8", "replace").split("\0") if p]
        if len(argv) < 2 or Path(argv[0]).name != "node" or Path(argv[1]).name != "main.js":
            return False
        return Path(os.readlink(f"/proc/{pid}/cwd")).resolve() == MINDCRAFT_DIR
    except OSError:
        return False


def _town_bot_pids() -> list[int]:
    """Every live town-bot PID (verified), oldest-first as pgrep reports them."""
    pids: list[int] = []
    for tok in _sh(["pgrep", "-f", "main.js"]).split():
        try:
            pid = int(tok)
        except ValueError:
            continue
        if _proc_is_town_bot(pid):
            pids.append(pid)
    return pids


def _signal_tree(pid: int, sig: signal.Signals) -> None:
    """killpg only when the pid leads its own process group, else signal just it —
    so a non-leader pid never takes a whole (shared) group down with it (rev 14)."""
    try:
        if os.getpgid(pid) == pid:
            os.killpg(pid, sig)
        else:
            os.kill(pid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def _poll_ollama_up(timeout: float = 30.0) -> bool:
    """Wait for Ollama's /api/tags to answer after a restart (rev 14), so the bots
    never prompt a half-booted engine."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if httpx.get(f"{OLLAMA_URL}/api/tags", timeout=3.0).status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(1.0)
    return False


def _set_ollama_context(ctx: int) -> bool:
    """Set ollama's town tuning by rewriting the canonical override.conf drop-in —
    the single source for the town's Ollama config. Returns True only when the
    tuning actually CHANGED (Ollama restarted + polled back up); False when it was
    already correct, so a redundant Town Mode toggle never bounces the models out
    of memory (rev 14). Root-owned file; GUI runs as legion -> sudo tee."""
    f = "/etc/systemd/system/ollama.service.d/override.conf"
    content = (
        "[Service]\n"
        "# Nyx Town Ollama tuning — 2 resident LLMs + embeddings (Legion, rev 13).\n"
        "# MAX_LOADED_MODELS=3 keeps qwen4+gemma4:26b+nomic resident; NUM_PARALLEL=2\n"
        "# allows 2 concurrent bot requests per model; FLASH_ATTENTION + q8_0 KV halve\n"
        "# KV memory. CONTEXT_LENGTH: 8192 town mode / 32768 normal (this toggle).\n"
        'Environment="OLLAMA_HOST=0.0.0.0:11434"\n'
        'Environment="OLLAMA_MAX_LOADED_MODELS=3"\n'
        'Environment="OLLAMA_NUM_PARALLEL=2"\n'
        'Environment="OLLAMA_KEEP_ALIVE=10m"\n'
        f'Environment="OLLAMA_CONTEXT_LENGTH={ctx}"\n'
        'Environment="OLLAMA_FLASH_ATTENTION=1"\n'
        'Environment="OLLAMA_KV_CACHE_TYPE=q8_0"\n'
    )
    try:
        if Path(f).read_text(encoding="utf-8") == content:
            return False  # already tuned for this ctx — don't restart Ollama
    except OSError:
        pass
    _sh(["sudo", "tee", f], input=content)
    _sh(["sudo", "systemctl", "daemon-reload"])
    _sh(["sudo", "systemctl", "restart", "ollama"])
    _poll_ollama_up()
    return True


def town_down() -> dict[str, Any]:
    """Free memory for the game: stop standbys, remember what to restore."""
    prev: list[str] = []
    if TOWN_STATE_FILE.exists():
        try:
            prev = json.loads(TOWN_STATE_FILE.read_text()).get("containers", [])
        except Exception:
            prev = []
    for svc in TOWN_FREE_SERVICES:
        _sh(["sudo", "systemctl", "stop", svc])
    running = _sh(["docker", "ps", "--format", "{{.Names}}"]).split()
    # rev 14: stop only the town-free containers (substring match), never every
    # container running on the host.
    to_stop = [c for c in running if any(t in c.lower() for t in TOWN_FREE_CONTAINERS)]
    stopped_containers = to_stop if to_stop else prev
    if to_stop:
        _sh(["docker", "stop", *to_stop])
    atomic_write_text(TOWN_STATE_FILE, json.dumps({"containers": stopped_containers}))
    # Town mode: shrink context so all 3 models fit resident. _set_ollama_context
    # restarts Ollama + polls it back up only when the tuning actually changes.
    _set_ollama_context(8192)
    return {
        "town_mode": True,
        "stopped_services": TOWN_FREE_SERVICES,
        "stopped_containers": stopped_containers,
        "ollama_context": 8192,
    }


def town_up() -> dict[str, Any]:
    """Restore the standbys town mode put to sleep."""
    for svc in TOWN_FREE_SERVICES:
        _sh(["sudo", "systemctl", "start", svc])
    containers: list[str] = []
    if TOWN_STATE_FILE.exists():
        try:
            containers = json.loads(TOWN_STATE_FILE.read_text()).get("containers", [])
        except Exception:
            containers = []
    if not containers:
        exited = _sh(["docker", "ps", "-a", "--filter", "status=exited", "--format", "{{.Names}}"]).split()
        containers = [c for c in exited if any(t in c.lower() for t in TOWN_FREE_CONTAINERS)]
    if containers:
        _sh(["docker", "start", *containers])
    TOWN_STATE_FILE.unlink(missing_ok=True)
    # Back to full context window for normal (non-town) use
    _set_ollama_context(32768)
    return {
        "town_mode": False,
        "started_services": TOWN_FREE_SERVICES,
        "started_containers": containers,
        "ollama_context": 32768,
    }


@app.get("/api/town-mode")
async def get_town_mode() -> dict[str, Any]:
    return {"town_mode": TOWN_STATE_FILE.exists()}


# ── rev 26: the Surveyor — Nyx in the square ─────────────────────────────────

class SurveyorIn(BaseModel):
    enabled: bool


@app.get("/api/surveyor")
async def get_surveyor() -> dict[str, Any]:
    pid = await asyncio.to_thread(bot_manager.pid)
    return {
        "enabled": surveyor_enabled(),
        # rev 26b: the spawn set (settings.js), not Mindcraft's persistent
        # memory folder — that survives parking and read as "walking" forever.
        "spawned": "nyx" in read_settings_profiles(),
        "bots_running": pid is not None,
        "model": await resolve_basalt_model(),  # rev 27: the LIVE pack
        "pinned": BASALT_MODEL,                  # the env floor
        "url": BASALT_URL,
        "note": ("the Surveyor walks the square on Basalt's own mind — a "
                 "deliberate luxury, not the default"),
    }


@app.post("/api/surveyor/toggle")
async def toggle_surveyor(payload: SurveyorIn) -> dict[str, Any]:
    # rev 26b: guard FIRST — a 409 on the throne pack must not leave the
    # state flipped and the chronicle claiming a wake that never happened.
    pid = await asyncio.to_thread(bot_manager.pid)
    if payload.enabled and pid is not None:
        await _guard_throne()
    if payload.enabled:
        await pin_surveyor_model()  # rev 27: the live pack, not a pinned name
    set_surveyor(payload.enabled)
    result = None
    if pid is not None:  # she arrives / steps out at once (re-guards, no-op)
        result = await restart_bots()
    return {"enabled": payload.enabled,
            "reseated": result is not None,
            "profiles": (result or {}).get("profiles")}


@app.post("/api/town-mode/down")
async def town_mode_down() -> dict[str, Any]:
    await _guard_throne()  # rev 19: no point freeing standbys if bots can't load
    return await asyncio.to_thread(town_down)


@app.post("/api/town-mode/up")
async def town_mode_up() -> dict[str, Any]:
    return await asyncio.to_thread(town_up)


async def _throne_check() -> str:
    """Resident Basalt pack alias from Pack Control, or '' if unreachable — a
    monitoring outage must never block the town (rev 19)."""
    try:
        async with httpx.AsyncClient(timeout=4) as client:
            r = await client.get(f"{PACK_CONTROL_URL}/api/status")
            r.raise_for_status()
            return str(r.json().get("loaded_alias", ""))
    except Exception:
        return ""


async def _guard_throne() -> None:
    alias = await _throne_check()
    if alias in THRONEBLOCK:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Throne pack '{alias}' is resident — the town's Ollama brains "
                "won't fit on this machine beside it. Switch Basalt to a lighter "
                "pack (Pack Control :8093) first, or keep the town asleep."
            ),
        )






@app.post("/api/server/restart-bots")
async def restart_bots(payload: RestartPayload | None = None) -> dict[str, Any]:
    if not (MINDCRAFT_DIR / "main.js").exists():
        raise HTTPException(status_code=400, detail=f"main.js not found in {MINDCRAFT_DIR}")
    await _guard_throne()  # rev 19: dq6k on the throne = no room for the town

    profiles = load_all_profiles()
    requested = {safe_slug(n) for n in payload.active_names} if payload and payload.active_names else None
    selected = [p for p in profiles if (p["slug"] in requested if requested is not None else p["active"])]
    if not selected:
        raise HTTPException(status_code=400, detail="No active profiles selected")

    slugs = [p["slug"] for p in selected]
    # rev 26: the Surveyor joins the re-seat only when Legion woken her — and
    # only if her profile is on disk (fresh installs seed it; the live
    # town_profiles/nyx.json is deployed). The toggle is the single source:
    # resting, she is removed even if settings.js still lists her.
    if (PROFILES_DIR / "nyx.json").exists():
        slugs = surveyor_apply(slugs, surveyor_enabled())
    else:
        slugs = [s for s in slugs if s != "nyx"]
    if "nyx" in slugs:
        await pin_surveyor_model()  # rev 27: live pack written before she spawns
    write_settings_profiles(slugs)
    paths = [profile_path_for(s) for s in slugs]
    # rev 14: free the standbys' memory + settle Ollama BEFORE the bots spawn, so a
    # villager never prompts a mid-restart engine (the old order respawned into it).
    town_result = await asyncio.to_thread(town_down)
    result = await bot_manager.restart(paths)
    result["profiles"] = slugs
    result["town_mode"] = town_result
    return result


@app.post("/api/server/stop-bots")
async def stop_bots() -> dict[str, Any]:
    """Park the town (rev 19): stop tracked + orphaned bot processes and leave
    the MC server running — the world stays walkable while brains unload."""
    return await bot_manager.stop()




@app.get("/api/server/logs")
async def server_logs(lines: int = 100) -> dict[str, Any]:
    lines = max(10, min(lines, 500))
    content = ""
    if LOG_PATH.exists():
        all_lines = LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
        content = "\n".join(all_lines[-lines:])
    pid = await asyncio.to_thread(bot_manager.pid)
    return {
        "running": pid is not None,
        "pid": pid,
        "log_path": str(LOG_PATH),
        "lines": content,
    }


def _strip_commands(text: str) -> str:
    """LLM turns are 'prose + ```command {...}```' — keep the prose (the thought)."""
    return re.split(r"```command", text)[0].strip()


def _recent_chat_map(names: list[str], limit: int = 4) -> dict[str, list[dict[str, str]]]:
    """Read MC_LOG ONCE and pull the last `limit` speech lines for every named bot
    (rev 14 — was one full log read per bot per /api/town/watch poll)."""
    result: dict[str, list[dict[str, str]]] = {n: [] for n in names}
    if not MC_LOG.exists() or not names:
        return result
    lines = MC_LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-800:]
    buckets: dict[str, list[dict[str, str]]] = {n: [] for n in names}
    for name in names:
        pat = re.compile(r"^\[(\d+:\d+:\d+)\].*?<" + re.escape(name) + r"> (.*)$")
        for line in lines:
            m = pat.match(line)
            if m:
                buckets[name].append({"time": m.group(1), "line": m.group(2)[:240]})
    for name in names:
        result[name] = buckets[name][-limit:]
    return result


def _gossip(limit: int = 12) -> list[dict[str, str]]:
    r"""messageBot exchanges from bots.log — the relationships feed. (rev 14)
    mindcraft logs every villager message TWICE: once as a ```command block in the
    "Generated response:" region BEFORE the "<Name> full response to system:" marker,
    and again inside that marker's own quoted response. So credit each block to the
    villager whose turn it belongs to — the FOLLOWING marker for the first copy (a
    "Generated response:" precedes it), the PRECEDING marker for the second — then
    json.loads it (the live log nests recipient/message under "params"; "args" +
    top-level shapes too) and dedupe by (from, to, message), collapsing the pair."""
    if not LOG_PATH.exists():
        return []
    text = "\n".join(LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()[-5000:])
    marks = [(m.start(), m.end(), m.group(1))
             for m in re.finditer(r"\b(\w+) full response to system:", text)]
    if not marks:
        return []
    positions = [m[0] for m in marks]
    cmd_re = re.compile(r"```command\s*(\{.*?\})\s*```", re.DOTALL)
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for cm in cmd_re.finditer(text):
        pos = cm.start()
        j = bisect.bisect_left(positions, pos)
        prev_sender = marks[j - 1][2] if j - 1 >= 0 else None
        next_sender = marks[j][2] if j < len(marks) else None
        prev_end = marks[j - 1][1] if j - 1 >= 0 else 0
        # A "Generated response:" between the previous marker and this block means it
        # is the first copy -> credit the FOLLOWING villager. Otherwise it is the
        # second copy (inside a marker's quoted response) or a standalone block ->
        # credit the PRECEDING villager.
        if "Generated response:" in text[prev_end:pos]:
            sender = next_sender or prev_sender
        else:
            sender = prev_sender or next_sender
        if sender is None:
            continue
        try:
            obj = json.loads(cm.group(1))
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        # messageBot nests recipient/message under "params" (the live mindcraft log)
        # or "args"; some shapes put them top-level — support all three.
        container = obj
        for wrap in ("params", "args"):
            if isinstance(obj.get(wrap), dict):
                container = obj[wrap]
                break
        if (obj.get("name") or container.get("name")) != "messageBot":
            continue
        to = str(container.get("recipient", ""))
        message = town_features._collapse_ws(str(container.get("message", "")))[:320]
        if not to or not message:
            continue
        key = (sender, to, message)
        if key in seen:
            continue
        seen.add(key)
        out.append({"from": sender, "to": to, "message": message})
    return out[-limit:]


# ── Town operations add-on (rev 17) ── share _gossip with the feature router,
# mount it, and serve the Town Operations panel script.
town_features.configure(gossip_fn=_gossip, profiles_fn=load_all_profiles)
app.include_router(town_features.router)

# rev 24: THE SPLIT — watchdog, gazette (incl. dreams + council) and saves are
# their own modules. app.py owns the orchestration core (BotManager, profiles,
# town mode, throne guard, restart/stop, town watch) and mounts the routers;
# each module receives its dependencies via init() (town_features.configure
# pattern) so nothing circular is imported.
town_watchdog.init(load_all_profiles=load_all_profiles, profile_path_for=profile_path_for,
                   safe_slug=safe_slug, _town_bot_pids=_town_bot_pids,
                   _throne_check=_throne_check, THRONEBLOCK=THRONEBLOCK,
                   bot_manager=bot_manager, BOTS_DIR=BOTS_DIR, LOG_PATH=LOG_PATH)
town_gazette.init(atomic_write_text=atomic_write_text, _safe_http_url=_safe_http_url,
                  bot_manager=bot_manager, gossip_fn=_gossip,
                  SETTINGS_JS=SETTINGS_JS, NEWS_DIR=NEWS_DIR, FEEDS_FILE=FEEDS_FILE,
                  SEEDS_FILE=SEEDS_FILE, DEFAULT_FEEDS=DEFAULT_FEEDS,
                  GAZETTE_START=GAZETTE_START, GAZETTE_END=GAZETTE_END,
                  HEADLINES_JSON=HEADLINES_JSON, LATEST_MD=LATEST_MD,
                  HISTORY_DIR=HISTORY_DIR, DREAMS_DIR=DREAMS_DIR, COUNCIL_MD=COUNCIL_MD,
                  BOTS_DIR=BOTS_DIR, KOKORO_URL=KOKORO_URL, KOKORO_VOICE=KOKORO_VOICE,
                  COUNCIL_NAMES=COUNCIL_NAMES,
                  load_all_profiles=load_all_profiles, profile_path_for=profile_path_for,
                  guild_summary_fn=town_guilds.guild_summary)
town_saves.init(_guard_throne=_guard_throne, bot_manager=bot_manager, _sh=_sh,
                restart_bots=restart_bots)
# rev 25: guilds & blueprints — the culture layer. Guild membership is
# detected from newAction craft in bots.log; blueprint completion rings the
# honours bells and writes the chronicle.
town_guilds.init(log_path=LOG_PATH, honour=town_features.honour,
                 chronicle=town_features._append_chronicle)
app.include_router(town_watchdog.router)
app.include_router(town_gazette.router)
app.include_router(town_saves.router)
app.include_router(town_guilds.router)


@app.get("/static/features.js")
async def features_js():
    return FileResponse(Path(__file__).resolve().parent / "static" / "features.js", media_type="application/javascript")


@app.get("/api/town/watch")
async def town_watch() -> dict[str, Any]:
    """Town Watch: persona + model + goal + recent thoughts + speech + gossip."""
    profiles = load_all_profiles()
    names = [p["name"] for p in profiles]
    # rev 14: one MC_LOG read for the whole roster + the gossip parse off-loop.
    chat_map = await asyncio.to_thread(_recent_chat_map, names)
    bots: list[dict[str, Any]] = []
    for p in profiles:
        name = p["name"]
        goal = long_memory = ""
        thoughts: list[dict[str, Any]] = []
        mem_path = BOTS_DIR / name / "memory.json"
        if mem_path.exists():
            try:
                mem = json.loads(mem_path.read_text(encoding="utf-8"))
                goal = (mem.get("self_prompt") or "")[:400]
                long_memory = mem.get("memory") or ""
                for t in (mem.get("turns") or [])[-8:]:
                    thought = _strip_commands(t.get("content") or "")
                    if thought:
                        thoughts.append({"role": t.get("role", ""), "content": thought[:420]})
            except Exception:
                pass
        dream_txt = ""
        dfile = town_gazette._latest_diary(name)  # rev 23 (rev 24: gazette module)
        if dfile:
            try:
                dream_txt = " ".join(dfile.read_text(encoding="utf-8").split())[:220]
            except Exception:
                pass
        bots.append({
            "name": name,
            "slug": p["slug"],
            "role": p.get("role", ""),
            "gender": p.get("gender", ""),
            "llm_model": p.get("llm_model", ""),
            "embed_model": p.get("embed_model", ""),
            "persona": p.get("conversing", ""),
            "goal": goal,
            "long_memory": long_memory,
            "dream": dream_txt,
            "thoughts": list(reversed(thoughts)),
            "saying": chat_map.get(name, []),
        })
    return {"bots": bots, "gossip": await asyncio.to_thread(_gossip)}






# rev 23c: the page lives in static/index.html — app.py is server code now.
HTML_PAGE = (Path(__file__).resolve().parent / "static" / "index.html").read_text(encoding="utf-8")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=GUI_PORT)
