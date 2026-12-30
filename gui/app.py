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
#   (HOST, MAX_LOADED_MODELS=3, NUM_PARALLEL=2, KEEP_ALIVE=-1, FLASH_ATTENTION,
#   KV_CACHE_TYPE=q8_0 + the town/normal CONTEXT_LENGTH) so the Town Mode toggle
#   preserves the tuning instead of clobbering it back to NUM_PARALLEL=1.
import asyncio
import json
import os
import re
import signal
import subprocess
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
MINDCRAFT_DIR = Path(os.getenv("MINDCRAFT_DIR", str(Path.home() / "mindcraft"))).resolve()
# town_profiles/ NOT profiles/ — mindcraft ships its own cloud-API templates in
# profiles/; mixing them would block seeding and pollute the town roster.
PROFILES_DIR = Path(os.getenv("PROFILES_DIR", str(MINDCRAFT_DIR / "town_profiles"))).resolve()
REL_PROFILES_DIR = PROFILES_DIR.relative_to(MINDCRAFT_DIR).as_posix() if PROFILES_DIR.is_relative_to(MINDCRAFT_DIR) else str(PROFILES_DIR)
LOG_PATH = Path(os.getenv("BOT_LOG_PATH", str(MINDCRAFT_DIR / "bots.log"))).resolve()
MC_LOG = Path(os.getenv("MC_TOWN_LOG", str(Path.home() / "minecraft-town/server/logs/latest.log"))).resolve()
BOTS_DIR = MINDCRAFT_DIR / "bots"
MAX_LOADED_MODELS = int(os.getenv("OLLAMA_MAX_LOADED_MODELS", "4"))
GUI_PORT = int(os.getenv("MC_TOWN_GUI_PORT", "8091"))

DEFAULT_MODELS = {
    "qwen": os.getenv("DEFAULT_QWEN_MODEL", "qwen4:latest"),
    "gemma": os.getenv("DEFAULT_GEMMA_MODEL", "gemma4:26b"),
    "embed": os.getenv("DEFAULT_EMBED_MODEL", "nomic-embed-text"),
}

# Town Mode (rev 6): standbys that yield memory whenever the game runs.
TOWN_FREE_SERVICES = ["comfyui.service", "musicgen.service"]
TOWN_STATE_FILE = Path(__file__).resolve().parent / "town_mode.json"

# The Nyx Gazette (rev 9): the town newspaper — world headlines + Legion-seeded stories.
NEWS_DIR = Path(__file__).resolve().parent / "news"
FEEDS_FILE = NEWS_DIR / "feeds.json"
SEEDS_FILE = NEWS_DIR / "seeds.json"
LATEST_MD = NEWS_DIR / "latest.md"
HEADLINES_JSON = NEWS_DIR / "headlines.json"
HISTORY_DIR = NEWS_DIR / "history"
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
    "elena": {
        "name": "Elena",
        "gender": "Female",
        "role": "Herbalist & Farmer",
        "model": {"api": "ollama", "url": OLLAMA_URL, "model": DEFAULT_MODELS["gemma"]},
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
        "model": {"api": "ollama", "url": OLLAMA_URL, "model": DEFAULT_MODELS["gemma"]},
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


class RestartPayload(BaseModel):
    active_names: list[str] | None = None


class BotManager:
    def __init__(self) -> None:
        self.proc: subprocess.Popen[str] | None = None
        self.lock = asyncio.Lock()

    def is_running(self) -> bool:
        if self.proc is not None and self.proc.poll() is None:
            return True
        # Orphaned bots survive GUI restarts (KillMode=process) — detect them
        return bool(_sh(["pgrep", "-f", "^node main.js"]).strip())

    def pid(self) -> int | None:
        if self.proc is not None and self.proc.poll() is None:
            return self.proc.pid
        # Return the orphaned main.js PID if one exists
        out = _sh(["pgrep", "-f", "^node main.js"]).strip()
        return int(out.split()[0]) if out else None

    async def restart(self, profile_paths: list[Path]) -> dict[str, Any]:
        async with self.lock:
            await self._stop_unlocked()
            await self._kill_orphans()
            LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            log_file = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
            rel_args = [
                str(p.relative_to(MINDCRAFT_DIR)) if p.is_relative_to(MINDCRAFT_DIR) else str(p)
                for p in profile_paths
            ]
            cmd = ["node", "main.js", "--profiles", *rel_args]
            log_file.write(f"\n--- [nyx-mc-gui] starting: {' '.join(cmd)} ---\n")
            self.proc = subprocess.Popen(
                cmd,
                cwd=str(MINDCRAFT_DIR),
                stdout=log_file,
                stderr=subprocess.STDOUT,
                text=True,
                start_new_session=True,
            )
            return {"running": True, "pid": self.proc.pid, "cmd": cmd}

    async def _stop_unlocked(self) -> None:
        if not self.is_running() or not self.proc:
            self.proc = None
            return
        try:
            os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
            for _ in range(25):
                if self.proc.poll() is not None:
                    break
                await asyncio.sleep(0.2)
            if self.proc.poll() is None:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        self.proc = None

    async def _kill_orphans(self) -> None:
        """Bots from a PREVIOUS GUI instance outlive it (KillMode=process on the
        unit), so every restart must clear strays first — else villagers
        double-spawn in the world."""
        pat = "^node main.js"
        for pid in _sh(["pgrep", "-f", pat]).split():
            try:
                os.killpg(os.getpgid(int(pid)), signal.SIGTERM)
            except (ProcessLookupError, PermissionError, ValueError):
                pass
        for _ in range(12):  # up to 6s to leave the world gracefully
            await asyncio.sleep(0.5)
            if not _sh(["pgrep", "-f", pat]).strip():
                return
        for pid in _sh(["pgrep", "-f", pat]).split():
            try:
                os.killpg(os.getpgid(int(pid)), signal.SIGKILL)
            except (ProcessLookupError, PermissionError, ValueError):
                pass


bot_manager = BotManager()


@asynccontextmanager
async def lifespan(_: FastAPI):
    ensure_seed_profiles()
    yield


app = FastAPI(title="Nyx Minecraft Town GUI", lifespan=lifespan)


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
    settings_file.write_text(updated, encoding="utf-8")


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
            profile_path_for(slug).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    # Day-one pin: if settings.js never listed town profiles, register all seeded ones
    # as active so GUI state, settings.js, and bare `node main.js` agree.
    if not read_settings_profiles():
        write_settings_profiles([p.stem.lower() for p in sorted(PROFILES_DIR.glob("*.json"))])


def load_all_profiles() -> list[dict[str, Any]]:
    ensure_seed_profiles()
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
                "active": True if not active_set else slug in active_set,
                "raw": raw,
            }
        )
    return results


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return HTML_PAGE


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

    existing: dict[str, Any] = {}
    if path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    existing["name"] = payload.name.strip()
    existing["gender"] = payload.gender.strip()
    existing["role"] = payload.role.strip()
    existing["model"] = {
        "api": "ollama",
        "url": payload.ollama_url.strip() or OLLAMA_URL,
        "model": payload.llm_model.strip(),
    }
    existing["embedding"] = {
        "api": "ollama",
        "url": payload.ollama_url.strip() or OLLAMA_URL,
        "model": payload.embed_model.strip() or DEFAULT_MODELS["embed"],
    }
    existing["conversing"] = payload.conversing

    path.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")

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


def _set_ollama_context(ctx: int) -> None:
    """Set ollama's town tuning by rewriting the canonical override.conf drop-in —
    the single source for the town's Ollama config, so there's no alphabetical-order
    ambiguity with the other drop-ins. Writes the full tuning (Legion rev 13):
    MAX_LOADED_MODELS=3 (qwen4+gemma4:26b+nomic resident), NUM_PARALLEL=2, FLASH_ATTENTION
    + q8_0 KV (halves KV memory), KEEP_ALIVE=-1, HOST. CONTEXT_LENGTH is parameterized:
    8192 town mode / 32768 normal. Root-owned file; GUI runs as legion -> sudo tee."""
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
        'Environment="OLLAMA_KEEP_ALIVE=-1"\n'
        f'Environment="OLLAMA_CONTEXT_LENGTH={ctx}"\n'
        'Environment="OLLAMA_FLASH_ATTENTION=1"\n'
        'Environment="OLLAMA_KV_CACHE_TYPE=q8_0"\n'
    )
    _sh(["sudo", "tee", f], input=content)
    _sh(["sudo", "systemctl", "daemon-reload"])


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
    stopped_containers = running if running else prev
    if running:
        _sh(["docker", "stop", *running])
    TOWN_STATE_FILE.write_text(json.dumps({"containers": stopped_containers}))
    # Town mode: shrink context so all 3 models fit resident (no eviction cycle)
    _set_ollama_context(8192)
    _sh(["sudo", "systemctl", "restart", "ollama"])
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
        containers = [c for c in exited if "immich" in c or "living-art" in c]
    if containers:
        _sh(["docker", "start", *containers])
    TOWN_STATE_FILE.unlink(missing_ok=True)
    # Back to full context window for normal (non-town) use
    _set_ollama_context(32768)
    _sh(["sudo", "systemctl", "restart", "ollama"])
    return {
        "town_mode": False,
        "started_services": TOWN_FREE_SERVICES,
        "started_containers": containers,
        "ollama_context": 32768,
    }


@app.get("/api/town-mode")
async def get_town_mode() -> dict[str, Any]:
    return {"town_mode": TOWN_STATE_FILE.exists()}


@app.post("/api/town-mode/down")
async def town_mode_down() -> dict[str, Any]:
    return await asyncio.to_thread(town_down)


@app.post("/api/town-mode/up")
async def town_mode_up() -> dict[str, Any]:
    return await asyncio.to_thread(town_up)


@app.post("/api/server/restart-bots")
async def restart_bots(payload: RestartPayload | None = None) -> dict[str, Any]:
    if not (MINDCRAFT_DIR / "main.js").exists():
        raise HTTPException(status_code=400, detail=f"main.js not found in {MINDCRAFT_DIR}")

    profiles = load_all_profiles()
    requested = {safe_slug(n) for n in payload.active_names} if payload and payload.active_names else None
    selected = [p for p in profiles if (p["slug"] in requested if requested is not None else p["active"])]
    if not selected:
        raise HTTPException(status_code=400, detail="No active profiles selected")

    slugs = [p["slug"] for p in selected]
    write_settings_profiles(slugs)
    paths = [profile_path_for(s) for s in slugs]
    result = await bot_manager.restart(paths)
    result["profiles"] = slugs
    # launching the game => standbys yield their memory (idempotent)
    result["town_mode"] = await asyncio.to_thread(town_down)
    return result


@app.get("/api/server/logs")
async def server_logs(lines: int = 100) -> dict[str, Any]:
    lines = max(10, min(lines, 500))
    content = ""
    if LOG_PATH.exists():
        all_lines = LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
        content = "\n".join(all_lines[-lines:])
    return {
        "running": bot_manager.is_running(),
        "pid": bot_manager.pid(),
        "log_path": str(LOG_PATH),
        "lines": content,
    }


def _strip_commands(text: str) -> str:
    """LLM turns are 'prose + ```command {...}```' — keep the prose (the thought)."""
    return re.split(r"```command", text)[0].strip()


def _recent_chat(name: str, limit: int = 4) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    if not MC_LOG.exists():
        return out
    lines = MC_LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-800:]
    pat = re.compile(r"^\[(\d+:\d+:\d+)\].*?<" + re.escape(name) + r"> (.*)$")
    for line in lines:
        m = pat.match(line)
        if m:
            out.append({"time": m.group(1), "line": m.group(2)[:240]})
    return out[-limit:]


def _gossip(limit: int = 12) -> list[dict[str, str]]:
    """messageBot exchanges from bots.log — the relationships feed."""
    if not LOG_PATH.exists():
        return []
    text = "\n".join(LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()[-5000:])
    pat = re.compile(
        r"(\w+) full response to system:.*?\"name\"\s*:\s*\"messageBot\".*?"
        r"\"recipient\"\s*:\s*\"([^\"]+)\".*?\"message\"\s*:\s*\"(.*?)\"\s*\}",
        re.DOTALL,
    )
    out: list[dict[str, str]] = []
    for m in pat.finditer(text):
        trip = {"from": m.group(1), "to": m.group(2), "message": m.group(3)[:320]}
        if not out or [out[-1]["from"], out[-1]["to"], out[-1]["message"]] != [trip["from"], trip["to"], trip["message"]]:
            out.append(trip)
    return out[-limit:]


@app.get("/api/town/watch")
async def town_watch() -> dict[str, Any]:
    """Town Watch: persona + model + goal + recent thoughts + speech + gossip."""
    bots: list[dict[str, Any]] = []
    for p in load_all_profiles():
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
            "thoughts": list(reversed(thoughts)),
            "saying": _recent_chat(name),
        })
    return {"bots": bots, "gossip": _gossip()}


# ── The Nyx Gazette (rev 9) ────────────────────────────────────────────────
class SeedPayload(BaseModel):
    story: str
    by: str = "Legion"


def _read_feeds() -> list[dict[str, str]]:
    try:
        feeds = json.loads(FEEDS_FILE.read_text(encoding="utf-8"))
        if isinstance(feeds, list) and feeds:
            return feeds
    except Exception:
        pass
    return DEFAULT_FEEDS


def fetch_headlines(per_feed: int = 4) -> list[dict[str, str]]:
    """Pull today's headlines from the configured RSS feeds (stdlib only)."""
    out: list[dict[str, str]] = []
    for feed in _read_feeds():
        try:
            req = urllib.request.Request(feed["url"], headers={"User-Agent": "NyxGazette/1.0"})
            with urllib.request.urlopen(req, timeout=12) as r:
                root = ET.fromstring(r.read())
            for it in root.findall(".//item")[:per_feed]:
                title = (it.findtext("title") or "").strip()
                link = (it.findtext("link") or "").strip()
                if title:
                    out.append({"title": title, "link": link, "source": feed.get("name", "")})
        except Exception:
            continue
    return out


def _load_seeds() -> list[dict[str, str]]:
    try:
        seeds = json.loads(SEEDS_FILE.read_text(encoding="utf-8"))
        return seeds if isinstance(seeds, list) else []
    except Exception:
        return []


def _build_paper(headlines: list[dict[str, str]], seeds: list[dict[str, str]]) -> str:
    today = date.today().strftime("%A, %B %d, %Y")
    lines = [f"# The Nyx Gazette — {today}", "", "## World headlines", ""]
    for h in headlines:
        lines.append(f"- [{h['title']}]({h['link']}) — {h['source']}")
    lines += ["", "## Seeded stories (Legion's section)", ""]
    if seeds:
        for s in reversed(seeds):
            lines.append(f"- {s.get('story', '')} — *seeded by {s.get('by', 'Legion')} on {s.get('date', '')}*")
    else:
        lines.append("- *(no stories seeded yet — the alderman awaits)*")
    lines += ["", "## Town noticeboard", "",
              "Corvus reads this paper at the town council. Headlines seed projects;",
              "seeded stories become the town's own. Publish to deliver it to the village.", ""]
    return "\n".join(lines)


def refresh_news() -> dict[str, Any]:
    NEWS_DIR.mkdir(parents=True, exist_ok=True)
    headlines = fetch_headlines()
    seeds = _load_seeds()
    paper = _build_paper(headlines, seeds)
    LATEST_MD.write_text(paper, encoding="utf-8")
    HEADLINES_JSON.write_text(json.dumps(headlines, indent=2), encoding="utf-8")
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    (HISTORY_DIR / f"{date.today().isoformat()}.md").write_text(paper, encoding="utf-8")
    return {"date": date.today().isoformat(), "headlines": headlines, "seeds": seeds, "paper": paper}


def _corvus_agenda(headlines: list[dict[str, str]], seeds: list[dict[str, str]]) -> str:
    """The Gazette baked into the spawn init_message for Corvus (and the whole town)."""
    hl = "; ".join(h["title"].replace('"', "'") for h in headlines[:6]) or "(no headlines fetched yet)"
    sd = " | ".join(s.get("story", "").replace('"', "'") for s in seeds[-3:]) or "(none)"
    return (f"THE GAZETTE today: {hl}. SEEDED STORIES: {sd}. "
            "Corvus — read these at the town council, ask which headline should inspire "
            "a project, propose ONE project and assign it. Everyone — a headline may "
            "become your own goal if it excites you.")


def publish_news() -> dict[str, Any]:
    """Bake the Gazette into settings.js init_message + Corvus's standing goal."""
    headlines = fetch_headlines()
    seeds = _load_seeds()
    paper = _build_paper(headlines, seeds)
    LATEST_MD.write_text(paper, encoding="utf-8")
    HEADLINES_JSON.write_text(json.dumps(headlines, indent=2), encoding="utf-8")
    agenda = _corvus_agenda(headlines, seeds)
    # 1) rewrite the GAZETTE block inside settings.js (idempotent markers, one line)
    text = SETTINGS_JS.read_text(encoding="utf-8")
    if GAZETTE_START in text and GAZETTE_END in text:
        pre, rest = text.split(GAZETTE_START, 1)
        _, post = rest.split(GAZETTE_END, 1)
        block = f"{GAZETTE_START} — The Nyx Gazette, {date.today().isoformat()}>>> {agenda} {GAZETTE_END}>>>"
        text = pre + block + post
        SETTINGS_JS.write_text(text, encoding="utf-8")
    # 2) Corvus's standing goal — picked up on spawn via self-prompter handleLoad
    try:
        mem_path = BOTS_DIR / "Corvus" / "memory.json"
        mem = json.loads(mem_path.read_text(encoding="utf-8")) if mem_path.exists() else {}
        mem["self_prompt"] = agenda
        mem["self_prompting_state"] = 1  # ACTIVE
        mem_path.parent.mkdir(parents=True, exist_ok=True)
        mem_path.write_text(json.dumps(mem, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass
    # 3) snapshot the council minutes alongside the paper
    try:
        cd = _council_data()
        lines = [f"# Nyx Town Council minutes — {date.today().isoformat()}", ""]
        lines += ["## The Alderman's announcements", ""]
        for a in cd["announcements"]:
            lines.append(f"- {a['message'][:300]}")
        lines += ["", "## The town's replies", ""]
        for r in cd["replies"]:
            lines.append(f"- **{r['from']}** → {r['to']}: {r['message'][:300]}")
        lines += ["", "## Action items", ""]
        for a in cd["assignments"]:
            lines.append(f"- **{a['who']}** (said by {a['said_by']}): {a['what']}")
        lines += ["", "## Standing orders", ""]
        for s in cd["standing_orders"]:
            lines.append(f"- **{s['name']}**: {s['goal']}")
        COUNCIL_MD.write_text("\n".join(lines), encoding="utf-8")
    except Exception:
        pass
    return {"published": True, "agenda": agenda, "headlines": len(headlines)}


@app.get("/api/news")
async def get_news() -> dict[str, Any]:
    try:
        headlines = json.loads(HEADLINES_JSON.read_text(encoding="utf-8"))
    except Exception:
        headlines = []
    paper = LATEST_MD.read_text(encoding="utf-8") if LATEST_MD.exists() else ""
    return {"date": date.today().isoformat(), "headlines": headlines, "seeds": _load_seeds(), "paper": paper}


@app.post("/api/news/refresh")
async def news_refresh() -> dict[str, Any]:
    return refresh_news()


@app.post("/api/news/seed")
async def news_seed(payload: SeedPayload) -> dict[str, Any]:
    story = payload.story.strip()
    if not story:
        raise HTTPException(status_code=400, detail="empty story")
    seeds = _load_seeds()
    seeds.append({"story": story, "by": payload.by.strip() or "Legion", "date": date.today().isoformat()})
    SEEDS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SEEDS_FILE.write_text(json.dumps(seeds, indent=2) + "\n", encoding="utf-8")
    try:
        headlines = json.loads(HEADLINES_JSON.read_text(encoding="utf-8"))
    except Exception:
        headlines = []
    LATEST_MD.write_text(_build_paper(headlines, seeds), encoding="utf-8")
    return {"seeded": True, "seeds": seeds}


@app.post("/api/news/publish")
async def news_publish() -> dict[str, Any]:
    result = publish_news()
    profiles = [profile_path_for(p["slug"]) for p in load_all_profiles() if p["active"]]
    restarted = await bot_manager.restart(profiles)
    result["restarted_pid"] = restarted.get("pid")
    return result


def _council_data() -> dict[str, Any]:
    """Council minutes: Corvus's announcements, the town's replies, parsed
    action-item assignments, and each villager's standing goal."""
    gossip = _gossip()
    announcements = [g for g in gossip if g["from"] == "Corvus"]
    replies = [g for g in gossip if g["to"] == "Corvus" or "Corvus" in g["message"]]
    assign_re = re.compile(
        r"\b(Rowan|Mira|Elena|Julian|Corvus)\b[^\"”]{0,140}?\b"
        r"(need|hauling|haul|scout|build|deliver|stock|lay|mine|chop|plant|formalize|designate)\b[^\"”]{0,80}")
    seen: set[tuple[str, str]] = set()
    assignments: list[dict[str, str]] = []
    for g in gossip:
        for m in assign_re.finditer(g["message"]):
            key = (m.group(1), m.group(0)[:40])
            if key not in seen:
                seen.add(key)
                assignments.append({"who": m.group(1), "what": m.group(0).strip()[:170], "said_by": g["from"]})
    standing: list[dict[str, str]] = []
    for name in COUNCIL_NAMES:
        try:
            mem = json.loads((BOTS_DIR / name / "memory.json").read_text(encoding="utf-8"))
            standing.append({"name": name, "goal": (mem.get("self_prompt") or "")[:200]})
        except Exception:
            standing.append({"name": name, "goal": ""})
    text = " ".join(g["message"] for g in gossip).lower()
    projects = [{"name": p, "mentions": text.count(p.lower())}
                for p in ["Grand Viewing Hall", "workshop", "stockpile"] if text.count(p.lower())]
    return {"announcements": announcements, "replies": replies,
            "assignments": assignments, "standing_orders": standing, "projects": projects}


@app.get("/api/council")
async def council() -> dict[str, Any]:
    return _council_data()


HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Nyx Minecraft Town — Persona & Model Control</title>
  <style>
    :root {
      --bg: #0c0f14;
      --panel: #141922;
      --panel-2: #1b2230;
      --border: #283244;
      --text: #e6edf7;
      --muted: #93a2b8;
      --accent: #4da3ff;
      --ok: #34d399;
      --warn: #fbbf24;
      --danger: #f87171;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
    }
    header {
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      align-items: center;
      justify-content: space-between;
      padding: 14px 20px;
      background: var(--panel);
      border-bottom: 1px solid var(--border);
    }
    .status-row { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
    .pill {
      padding: 6px 10px;
      border-radius: 999px;
      background: var(--panel-2);
      border: 1px solid var(--border);
      font-size: 12px;
      color: var(--muted);
    }
    .pill.ok { color: var(--ok); border-color: rgba(52, 211, 153, 0.35); }
    .pill.warn { color: var(--warn); border-color: rgba(251, 191, 36, 0.35); }
    button {
      background: var(--panel-2);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 8px 12px;
      font-size: 13px;
      cursor: pointer;
    }
    button:hover { border-color: var(--accent); }
    button.primary { background: #1d4ed8; border-color: #3b82f6; font-weight: 600; }
    button.danger { border-color: rgba(248, 113, 113, 0.5); color: var(--danger); }
    main {
      display: grid;
      grid-template-columns: 340px 1fr;
      gap: 16px;
      padding: 16px 20px;
      max-width: 1440px;
      margin: 0 auto;
    }
    @media (max-width: 920px) { main { grid-template-columns: 1fr; } }
    .card {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px;
    }
    .roster-grid { display: flex; flex-direction: column; gap: 10px; }
    .char-item {
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 12px;
      background: var(--panel-2);
      cursor: pointer;
    }
    .char-item.selected { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); }
    .char-top { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
    .char-name { font-weight: 700; font-size: 15px; }
    .char-meta { font-size: 12px; color: var(--muted); margin-top: 4px; }
    .model-tag {
      display: inline-block;
      margin-top: 8px;
      font-size: 11px;
      padding: 3px 8px;
      border-radius: 6px;
      background: #0f172a;
      color: #93c5fd;
      border: 1px solid #1e3a8a;
      word-break: break-all;
    }
    .field { margin-bottom: 12px; }
    label { display: block; font-size: 12px; color: var(--muted); margin-bottom: 5px; }
    input, select, textarea {
      width: 100%;
      background: var(--panel-2);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 9px 10px;
      font-size: 13px;
    }
    textarea { min-height: 150px; resize: vertical; line-height: 1.45; }
    .row-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
    .presets { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
    .presets button { font-size: 11px; padding: 5px 8px; }
    .actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
    .logs-wrap { grid-column: 1 / -1; }
    pre {
      margin: 0;
      background: #090c10;
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 12px;
      height: 220px;
      overflow: auto;
      font-size: 12px;
      color: #cbd5e1;
      white-space: pre-wrap;
    }
    .toast { font-size: 12px; color: var(--ok); margin-left: 8px; }
    .watch-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(250px, 1fr)); gap: 10px; }
    .watch-card { border: 1px solid var(--border); border-radius: 8px; padding: 10px; background: rgba(148, 163, 184, 0.04); }
    .watch-card h4 { margin: 0 0 2px 0; font-size: 14px; display: flex; gap: 6px; align-items: center; }
    .watch-meta { font-size: 11px; color: #94a3b8; margin-bottom: 6px; }
    .watch-goal { font-size: 11px; font-style: italic; color: #a5b4fc; margin-bottom: 6px; max-height: 48px; overflow: hidden; }
    .feed-label { font-size: 10px; text-transform: uppercase; letter-spacing: 0.06em; color: #64748b; margin: 6px 0 3px 0; }
    .feed { max-height: 170px; overflow-y: auto; font-size: 11px; line-height: 1.45; }
    .feed .t { margin-bottom: 6px; color: #cbd5e1; }
    .feed .t .who { color: #7dd3fc; }
    .feed .t.sys { color: #64748b; font-style: italic; }
    .feed .t.say { color: #86efac; }
    .chips { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
    .chip { font-size: 11px; border: 1px solid var(--border); border-radius: 999px; padding: 2px 8px; color: #cbd5e1; }
    .gossip-feed { max-height: 170px; overflow-y: auto; font-size: 11px; line-height: 1.45; }
    .gossip-feed .g { margin-bottom: 7px; padding-bottom: 7px; border-bottom: 1px dashed var(--border); color: #cbd5e1; }
    .gossip-feed .g .from { color: var(--warn); font-weight: 600; }
    .gossip-feed .g .to { color: #7dd3fc; }
    details.bio { margin-top: 8px; font-size: 11px; }
    details.bio summary { cursor: pointer; color: #94a3b8; }
    .news-headlines { max-height: 150px; overflow-y: auto; font-size: 12px; line-height: 1.5; }
    .news-headlines .h { margin-bottom: 5px; color: #cbd5e1; }
    .news-headlines .h a { color: #7dd3fc; text-decoration: none; }
    .news-headlines .h .src { color: #64748b; font-size: 10px; }
    .news-seeds { max-height: 110px; overflow-y: auto; font-size: 12px; line-height: 1.5; }
    .news-seeds .s { margin-bottom: 5px; color: #e9d5ff; }
    .news-seeds .s .by { color: #64748b; font-size: 10px; }
    .news-seed-box { margin-top: 10px; display: flex; flex-direction: column; gap: 6px; }
    .news-seed-box textarea { width: 100%; box-sizing: border-box; background: rgba(148,163,184,0.06); border: 1px solid var(--border); border-radius: 6px; color: #e2e8f0; padding: 6px 8px; font-size: 12px; resize: vertical; }
    .news-btns { display: flex; gap: 6px; align-items: center; }
  </style>
</head>
<body>
  <header>
    <div>
      <strong>Nyx Minecraft Town</strong>
      <span class="pill" id="botStatus">Bots: stopped</span>
    </div>
    <div class="status-row">
      <span class="pill" id="ollamaStatus">Ollama: checking...</span>
      <span class="pill" id="slotsStatus">Slots: 0 / 4</span>
      <span class="pill" id="townModeStatus">Town mode: off</span>
      <button onclick="toggleTownMode()">Town Mode</button>
      <button class="primary" onclick="restartBots()">Restart Bots</button>
    </div>
  </header>

  <main>
    <section class="card">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
        <h3 style="margin:0; font-size:15px;">🏘 Town Watch — what they think, say &amp; how they relate</h3>
        <span class="pill" id="watchStatus">loading…</span>
      </div>
      <div class="watch-grid" id="watchGrid"></div>
      <div class="feed-label" style="margin-top:14px;">relationships — town gossip (messageBot)</div>
      <div class="chips" id="pairChips"></div>
      <div class="gossip-feed" id="gossipFeed"></div>
    </section>

    <section class="card">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
        <h3 style="margin:0; font-size:15px;">🗺 Town Map — the whole village from above, every villager marked</h3>
        <span class="pill" id="mapStatus">Dynmap</span>
      </div>
      <div class="feed-label">overhead view — the player markers are Elena, Mira, Rowan, Julian &amp; Corvus (and you)</div>
      <iframe id="townMapFrame" title="Nyx Town overhead map" loading="lazy"
              style="width:100%; height:520px; border:1px solid rgba(255,255,255,.12); border-radius:10px; background:#0b0f14;"></iframe>
      <div class="news-btns" style="margin-top:8px;">
        <button onclick="openMap()">🗺 Open full map ↗</button>
        <button onclick="reloadMap()">🔄 Reload map</button>
      </div>
    </section>

    <section class="card">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
        <h3 style="margin:0; font-size:15px;">📰 The Nyx Gazette — the town paper that seeds ideas</h3>
        <span class="pill" id="newsStatus">loading…</span>
      </div>
      <div class="feed-label">world headlines (today's internet news)</div>
      <div class="news-headlines" id="newsHeadlines"></div>
      <div class="feed-label" style="margin-top:10px;">seeded stories — Legion's section</div>
      <div class="news-seeds" id="newsSeeds"></div>
      <div class="news-seed-box">
        <textarea id="seedStory" rows="2" placeholder="Seed a story or an idea for the town…"></textarea>
        <div class="news-btns">
          <button onclick="seedStory()">✒️ Seed story</button>
          <button onclick="refreshNews()">🔄 Refresh headlines</button>
          <button class="primary" onclick="publishNews()">📣 Publish to town</button>
        </div>
        <span class="toast" id="newsToast"></span>
      </div>
    </section>

    <section class="card">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
        <h3 style="margin:0; font-size:15px;">📜 Council Minutes — agendas, decisions &amp; action items</h3>
        <span class="pill" id="councilStatus">…</span>
      </div>
      <div class="feed-label">the alderman's announcements — agenda &amp; proposals</div>
      <div class="gossip-feed" id="councilAnnouncements"></div>
      <div class="feed-label" style="margin-top:10px;">the town's replies — decisions</div>
      <div class="gossip-feed" id="councilReplies"></div>
      <div class="feed-label" style="margin-top:10px;">action items — council assignments</div>
      <div class="gossip-feed" id="councilAssignments"></div>
      <div class="feed-label" style="margin-top:10px;">standing orders — each villager's current goal</div>
      <div class="gossip-feed" id="councilStanding"></div>
    </section>

    <section class="card">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
        <h3 style="margin:0; font-size:15px;">Characters</h3>
        <button onclick="newCharacter()">+ New</button>
      </div>
      <div class="roster-grid" id="roster"></div>
    </section>

    <section class="card">
      <h3 style="margin:0 0 12px 0; font-size:15px;">Persona &amp; Model Editor</h3>
      <div class="row-2">
        <div class="field">
          <label for="nameInput">Character Name (exact Minecraft username)</label>
          <input id="nameInput" placeholder="Elena" />
        </div>
        <div class="field">
          <label for="genderSelect">Gender</label>
          <select id="genderSelect">
            <option value="Female">Female</option>
            <option value="Male">Male</option>
            <option value="Non-binary">Non-binary</option>
          </select>
        </div>
      </div>

      <div class="row-2">
        <div class="field">
          <label for="roleInput">Role</label>
          <input id="roleInput" placeholder="Master Builder" />
        </div>
        <div class="field">
          <label for="activeSelect">Active in Town</label>
          <select id="activeSelect">
            <option value="true">Yes (include in restart)</option>
            <option value="false">No (bench character)</option>
          </select>
        </div>
      </div>

      <div class="row-2">
        <div class="field">
          <label for="llmSelect">Ollama LLM Model</label>
          <select id="llmSelect"></select>
        </div>
        <div class="field">
          <label for="embedSelect">Embedding Model</label>
          <select id="embedSelect"></select>
        </div>
      </div>

      <div class="field">
        <label for="promptInput">Persona / System Prompt (<code>conversing</code>)</label>
        <div class="presets">
          <button type="button" onclick="applyPreset('builder')">Builder</button>
          <button type="button" onclick="applyPreset('farmer')">Farmer</button>
          <button type="button" onclick="applyPreset('miner')">Miner</button>
          <button type="button" onclick="applyPreset('scout')">Scout</button>
          <button type="button" onclick="applyPreset('gossip')">Gossip</button>
        </div>
        <textarea id="promptInput"></textarea>
      </div>

      <div class="actions">
        <button class="primary" onclick="saveProfile()">Save Profile</button>
        <button class="danger" onclick="deleteProfile()">Delete</button>
        <span class="toast" id="toast"></span>
      </div>
    </section>

    <section class="card logs-wrap">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
        <h3 style="margin:0; font-size:15px;">Live Mindcraft Logs</h3>
        <span class="pill" id="logPath"></span>
      </div>
      <pre id="logs"></pre>
    </section>
  </main>

  <script>
    let profiles = [];
    let models = [];
    let selectedSlug = null;

    const PRESETS = {
      builder: "You are a pragmatic, direct master builder in Minecraft. Prioritize sturdy houses, clean layouts, material counts, and keeping everyone on task.",
      farmer: "You are a warm, observant farmer and herbalist in Minecraft. Keep crops rotating, stock food chests, and check in on neighbors.",
      miner: "You are a stoic miner and logistics lead in Minecraft. Stockpile stone, wood, and iron efficiently and hate wasted materials.",
      scout: "You are a charismatic scout and peacemaker in Minecraft. Explore nearby biomes, trade resources, and mediate disputes.",
      gossip: "You are a sharp-tongued town chronicler in Minecraft. Track alliances, grudges, trades, and shifting moods across the settlement."
    };

    function setToast(msg) {
      const el = document.getElementById("toast");
      el.textContent = msg;
      setTimeout(() => { if (el.textContent === msg) el.textContent = ""; }, 3000);
    }

    function applyPreset(key) {
      document.getElementById("promptInput").value = PRESETS[key] || "";
    }

    function populateModelSelects(selectedLlm, selectedEmbed) {
      const llmSel = document.getElementById("llmSelect");
      const embSel = document.getElementById("embedSelect");
      const opts = Array.from(new Set([...models, selectedLlm, selectedEmbed].filter(Boolean)));
      llmSel.innerHTML = opts.map(m => `<option value="${m}">${m}</option>`).join("");
      embSel.innerHTML = opts.map(m => `<option value="${m}">${m}</option>`).join("");
      if (selectedLlm) llmSel.value = selectedLlm;
      if (selectedEmbed) embSel.value = selectedEmbed;
    }

    function renderRoster() {
      const wrap = document.getElementById("roster");
      wrap.innerHTML = profiles.map(p => `
        <div class="char-item ${p.slug === selectedSlug ? "selected" : ""}" onclick="selectProfile('${p.slug}')">
          <div class="char-top">
            <span class="char-name">${p.name}</span>
            <span class="pill">${p.gender} · ${p.active ? "Active" : "Benched"}</span>
          </div>
          <div class="char-meta">${p.role || "Villager"}</div>
          <div class="model-tag">${p.llm_model || "(unset)"}</div>
        </div>
      `).join("");
    }

    function selectProfile(slug) {
      const p = profiles.find(x => x.slug === slug);
      if (!p) return;
      selectedSlug = p.slug;
      document.getElementById("nameInput").value = p.name;
      document.getElementById("genderSelect").value = p.gender || "Female";
      document.getElementById("roleInput").value = p.role || "Villager";
      document.getElementById("activeSelect").value = String(Boolean(p.active));
      document.getElementById("promptInput").value = p.conversing || "";
      populateModelSelects(p.llm_model, p.embed_model);
      renderRoster();
    }

    function newCharacter() {
      selectedSlug = null;
      document.getElementById("nameInput").value = "";
      document.getElementById("genderSelect").value = "Female";
      document.getElementById("roleInput").value = "Villager";
      document.getElementById("activeSelect").value = "true";
      document.getElementById("promptInput").value = PRESETS.builder;
      populateModelSelects(models[0] || "", "nomic-embed-text");
      renderRoster();
    }

    async function refreshAll() {
      const [mRes, psRes, pRes, lRes, tRes] = await Promise.all([
        fetch("/api/ollama/models").then(r => r.json()),
        fetch("/api/ollama/ps").then(r => r.json()),
        fetch("/api/profiles").then(r => r.json()),
        fetch("/api/server/logs?lines=100").then(r => r.json()),
        fetch("/api/town-mode").then(r => r.json()),
      ]);

      models = mRes.models || [];
      const oEl = document.getElementById("ollamaStatus");
      oEl.textContent = mRes.online ? `Ollama: online (${models.length} models)` : "Ollama: offline";
      oEl.className = `pill ${mRes.online ? "ok" : "warn"}`;

      const sEl = document.getElementById("slotsStatus");
      sEl.textContent = `Slots: ${psRes.loaded_count || 0} / ${psRes.max_slots || 4}`;

      const tEl = document.getElementById("townModeStatus");
      tEl.textContent = tRes.town_mode ? "Town mode: ON (standbys freed)" : "Town mode: off";
      tEl.className = `pill ${tRes.town_mode ? "ok" : ""}`;

      const bEl = document.getElementById("botStatus");
      bEl.textContent = lRes.running ? `Bots: running (PID ${lRes.pid})` : "Bots: stopped";
      bEl.className = `pill ${lRes.running ? "ok" : "warn"}`;

      document.getElementById("logPath").textContent = lRes.log_path || "";
      const logPre = document.getElementById("logs");
      logPre.textContent = lRes.lines || "";
      logPre.scrollTop = logPre.scrollHeight;

      profiles = pRes.profiles || [];
      if (!selectedSlug && profiles.length) {
        selectProfile(profiles[0].slug);
      } else {
        const cur = profiles.find(x => x.slug === selectedSlug);
        if (cur) {
          populateModelSelects(cur.llm_model, cur.embed_model);
        }
        renderRoster();
      }
    }

    async function saveProfile() {
      const name = document.getElementById("nameInput").value.trim();
      if (!name) return setToast("Enter a character name.");
      const payload = {
        name,
        gender: document.getElementById("genderSelect").value,
        role: document.getElementById("roleInput").value.trim(),
        llm_model: document.getElementById("llmSelect").value,
        embed_model: document.getElementById("embedSelect").value,
        conversing: document.getElementById("promptInput").value,
        active: document.getElementById("activeSelect").value === "true",
      };
      const res = await fetch(`/api/profiles/${encodeURIComponent(name.toLowerCase())}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) return setToast("Save failed.");
      const data = await res.json();
      selectedSlug = data.slug;
      setToast("Saved profile.");
      await refreshAll();
    }

    async function deleteProfile() {
      if (!selectedSlug) return;
      const res = await fetch(`/api/profiles/${encodeURIComponent(selectedSlug)}`, { method: "DELETE" });
      if (!res.ok) return setToast("Delete failed.");
      selectedSlug = null;
      setToast("Deleted profile.");
      await refreshAll();
    }

    async function toggleTownMode() {
      const on = document.getElementById("townModeStatus").textContent.includes("ON");
      const res = await fetch(`/api/town-mode/${on ? "up" : "down"}`, { method: "POST" });
      const data = await res.json();
      setToast(on
        ? `Services restored: ${(data.started_services || []).join(", ")} + ${(data.started_containers || []).length} containers.`
        : `Town mode ON — freed ${(data.stopped_services || []).length} services + ${(data.stopped_containers || []).length} containers.`);
      await refreshAll();
    }

    async function restartBots() {
      setToast("Restarting bots...");
      const res = await fetch("/api/server/restart-bots", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      const data = await res.json();
      if (!res.ok) return setToast(data.detail || "Restart failed.");
      setToast(`Bots started (PID ${data.pid}).`);
      await refreshAll();
    }

    function esc(s) {
      return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    }

    async function refreshWatch() {
      let w;
      try { w = await fetch("/api/town/watch").then(r => r.json()); } catch { return; }
      const grid = document.getElementById("watchGrid");
      grid.innerHTML = (w.bots || []).map(b => {
        const thoughts = (b.thoughts || []).map(t =>
          `<div class="t"><span class="who">${t.role === "assistant" ? "💭" : "⚙️"}</span> ${esc(t.content)}</div>`).join("");
        const say = (b.saying || []).map(s => `<div class="t say">💬 [${s.time}] ${esc(s.line)}</div>`).join("");
        return `
        <div class="watch-card">
          <h4>${esc(b.name)} <span class="pill ok" style="font-size:10px;">${esc(b.llm_model)}</span></h4>
          <div class="watch-meta">${esc(b.role)} · ${esc(b.gender)}</div>
          <div class="watch-goal">🎯 ${esc(b.goal || "idle — no active goal")}</div>
          <div class="feed-label">thinking</div>
          <div class="feed">${thoughts || '<div class="t sys">quiet…</div>'}</div>
          <div class="feed-label">saying</div>
          <div class="feed" style="border-top:none;">${say || '<div class="t sys">not speaking…</div>'}</div>
          <details class="bio"><summary>bio &amp; long-term memory</summary>
            <div style="margin-top:4px; color:#cbd5e1;">${esc(b.persona)}</div>
            <div style="margin-top:6px; color:#94a3b8;">${esc(b.long_memory || "(compaction hasn't run yet — the town is young)")}</div>
          </details>
        </div>`;
      }).join("");
      const g = w.gossip || [];
      const pairs = {};
      g.forEach(x => { const k = x.from + " → " + (x.to === "*" ? "town" : x.to); pairs[k] = (pairs[k] || 0) + 1; });
      document.getElementById("pairChips").innerHTML =
        Object.entries(pairs).sort((a, b) => b[1] - a[1]).map(([k, n]) => `<span class="chip">${esc(k)} ×${n}</span>`).join("") || '<span class="chip">no messages yet</span>';
      document.getElementById("gossipFeed").innerHTML =
        g.slice().reverse().map(x => `<div class="g"><span class="from">${esc(x.from)}</span> → <span class="to">${x.to === "*" ? "the whole town" : esc(x.to)}</span>: ${esc(x.message)}</div>`).join("") || '<div class="g">silence…</div>';
      document.getElementById("watchStatus").textContent = (w.bots || []).length + " villagers live";
    }

    async function loadNews() {
      let n;
      try { n = await fetch("/api/news").then(r => r.json()); } catch { return; }
      document.getElementById("newsHeadlines").innerHTML =
        (n.headlines || []).map(h => `<div class="h"><a href="${esc(h.link)}" target="_blank">${esc(h.title)}</a> <span class="src">— ${esc(h.source)}</span></div>`).join("") || '<div class="t sys">no headlines yet — hit Refresh</div>';
      document.getElementById("newsSeeds").innerHTML =
        (n.seeds || []).slice().reverse().map(s => `<div class="s">✒️ ${esc(s.story)} <span class="by">— ${esc(s.by)}, ${esc(s.date)}</span></div>`).join("") || '<div class="t sys">none yet — seed the first story below</div>';
      document.getElementById("newsStatus").textContent = (n.headlines || []).length + " headlines · " + (n.seeds || []).length + " seeded";
    }
    async function refreshNews() {
      document.getElementById("newsStatus").textContent = "fetching headlines…";
      try { await fetch("/api/news/refresh", { method: "POST" }); } catch {}
      loadNews();
    }
    async function seedStory() {
      const el = document.getElementById("seedStory");
      const story = el.value.trim();
      if (!story) return;
      el.value = "";
      await fetch("/api/news/seed", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ story, by: "Legion" }) });
      document.getElementById("newsToast").textContent = "story seeded ✒️";
      setTimeout(() => { document.getElementById("newsToast").textContent = ""; }, 4000);
      loadNews();
    }
    async function publishNews() {
      document.getElementById("newsStatus").textContent = "publishing + reseating the town…";
      try { await fetch("/api/news/publish", { method: "POST" }); } catch {}
      document.getElementById("newsToast").textContent = "published — the Gazette is in the village 📣";
      setTimeout(() => { document.getElementById("newsToast").textContent = ""; }, 6000);
      refreshAll();
      setTimeout(loadNews, 3000);
    }

    async function loadCouncil() {
      let c;
      try { c = await fetch("/api/council").then(r => r.json()); } catch { return; }
      document.getElementById("councilAnnouncements").innerHTML =
        (c.announcements || []).slice().reverse().map(a => `<div class="g"><span class="from">📜 Corvus</span>: ${esc(a.message)}</div>`).join("") || '<div class="g">the alderman has not yet convened…</div>';
      document.getElementById("councilReplies").innerHTML =
        (c.replies || []).slice().reverse().map(r => `<div class="g"><span class="from">${esc(r.from)}</span> → <span class="to">${r.to === "*" ? "the town" : esc(r.to)}</span>: ${esc(r.message)}</div>`).join("") || '<div class="g">silence…</div>';
      document.getElementById("councilAssignments").innerHTML =
        (c.assignments || []).slice().reverse().map(a => `<div class="g"><span class="from">⚒ ${esc(a.who)}</span> <span class="to">(said by ${esc(a.said_by)})</span>: ${esc(a.what)}</div>`).join("") || '<div class="g">no assignments yet</div>';
      document.getElementById("councilStanding").innerHTML =
        (c.standing_orders || []).map(s => `<div class="g"><span class="from">${esc(s.name)}</span>: ${esc(s.goal || "idle")}</div>`).join("");
      document.getElementById("councilStatus").textContent = (c.announcements || []).length + " announcements · " + (c.assignments || []).length + " action items";
    }

    const MAP_BASE = "http://" + location.hostname + ":8123/";
    function initMap() {
      const f = document.getElementById("townMapFrame");
      if (f) f.src = MAP_BASE;
    }
    function openMap() { window.open(MAP_BASE, "_blank", "noopener"); }
    function reloadMap() {
      const f = document.getElementById("townMapFrame");
      if (f) f.src = MAP_BASE + "?r=" + Date.now();
    }

    refreshAll();
    refreshWatch();
    loadNews();
    loadCouncil();
    initMap();
    setInterval(refreshAll, 4000);
    setInterval(refreshWatch, 8000);
    setInterval(loadCouncil, 15000);
  </script>
</body>
</html>
"""

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=GUI_PORT)
