"""rev 24: the pre-deploy smoke test — a fresh install following INSTRUCTIONS.md
must boot. Covers the split: assets present, every route mounted, every module
importable. Run from the repo root:  python3 -m pytest tests/ -q
"""
import sys
from pathlib import Path

GUI = Path(__file__).resolve().parents[1] / "gui"
if str(GUI) not in sys.path:
    sys.path.insert(0, str(GUI))


def test_assets_present():
    """index.html + features.js ship with the app, and app.py reads the page."""
    import app as appmod
    idx = GUI / "static" / "index.html"
    feats = GUI / "static" / "features.js"
    assert idx.exists(), "static/index.html missing — INSTRUCTIONS.md must copy it"
    assert feats.exists(), "static/features.js missing"
    assert idx.read_text(encoding="utf-8").lstrip().lower().startswith("<!doctype html>")
    assert appmod.HTML_PAGE == idx.read_text(encoding="utf-8")


def _all_paths(appmod):
    """rev 24: FastAPI wraps included routers (_IncludedRouter) — walk the tree."""
    paths: set[str] = set()

    def walk(routes) -> None:
        for r in routes:
            p = getattr(r, "path", None)
            if p:
                paths.add(p)
            orig = getattr(r, "original_router", None)  # _IncludedRouter
            if orig is not None:
                walk(orig.routes)
            sub = getattr(r, "routes", None)
            if sub and orig is None:
                walk(sub)

    walk(appmod.app.routes)
    return paths


def test_every_route_mounted():
    """The split must not drop a route: every endpoint the GUI and the cron
    jobs call has to exist after the modules mount."""
    import app as appmod
    paths = _all_paths(appmod)
    for must in [
        "/", "/api/health",
        "/api/news", "/api/news/refresh", "/api/news/seed", "/api/news/publish",
        "/api/news/speak", "/api/news/issues", "/api/news/book",
        "/api/dreams", "/api/dream/publish",
        "/api/council", "/api/watchdog",
        "/api/saves", "/api/saves/snapshot",
        "/api/saves/{fname}/preview", "/api/saves/{fname}/restore",
        "/api/town/watch", "/api/town-mode", "/api/profiles",
        "/api/server/restart-bots", "/api/server/stop-bots", "/api/server/logs",
        "/api/constitution", "/api/constitution/amend",
        "/api/chronicle/{entry_id}/book",
        "/api/guilds", "/api/guilds/{gid}/join",
        "/api/blueprints", "/api/blueprints/active",
        "/api/blueprints/{bid}/status",
        "/api/mail", "/api/mail/{mail_id}/answer",
        "/api/wanted", "/api/wanted/{bid}/deliver",
        "/api/affinity/{villager}", "/api/affinity",
        "/api/surveyor", "/api/surveyor/toggle",
    ]:
        assert must in paths, f"route missing: {must}"


def test_init_contract():
    """rev 24b: every dep a split module's init() binds must actually be set —
    a typo in app.py's init calls would otherwise surface as a NameError deep
    inside a request handler, at the worst moment."""
    import app as appmod  # noqa: F401  (import runs the init() calls)
    import town_gazette, town_saves, town_watchdog, town_guilds
    for m, needed in [
        (town_watchdog, ["load_all_profiles", "profile_path_for", "safe_slug",
                          "_town_bot_pids", "_throne_check", "THRONEBLOCK",
                          "bot_manager", "BOTS_DIR", "LOG_PATH"]),
        (town_gazette, ["atomic_write_text", "_safe_http_url", "bot_manager",
                         "gossip_fn", "SETTINGS_JS", "NEWS_DIR", "FEEDS_FILE",
                         "SEEDS_FILE", "DEFAULT_FEEDS", "GAZETTE_START",
                         "GAZETTE_END", "HEADLINES_JSON", "LATEST_MD",
                         "HISTORY_DIR", "DREAMS_DIR", "COUNCIL_MD", "BOTS_DIR",
                         "KOKORO_URL", "KOKORO_VOICE", "COUNCIL_NAMES",
                         "load_all_profiles", "profile_path_for"]),
        (town_saves, ["_guard_throne", "bot_manager", "_sh", "restart_bots"]),
        (town_guilds, ["LOG_PATH", "_honour", "_chronicle"]),
    ]:
        missing = [n for n in needed if not hasattr(m, n)]
        assert not missing, f"{m.__name__}: init() did not bind {missing}"


def test_modules_importable_and_wired():
    """Each split module exposes a router; app.py mounted all four."""
    import app as appmod
    import town_gazette, town_saves, town_watchdog, town_guilds
    for m in (town_gazette, town_saves, town_watchdog, town_guilds):
        assert m.router is not None
    routes = _all_paths(appmod)
    assert "/api/watchdog" in routes and "/api/news/publish" in routes
    assert "/api/saves/{fname}/restore" in routes
    assert "/api/blueprints/active" in routes  # rev 25: Mira's polling path