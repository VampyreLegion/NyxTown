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
    ]:
        assert must in paths, f"route missing: {must}"


def test_modules_importable_and_wired():
    """Each split module exposes a router; app.py mounted all three."""
    import app as appmod
    import town_gazette, town_saves, town_watchdog
    for m in (town_gazette, town_saves, town_watchdog):
        assert m.router is not None
    routes = _all_paths(appmod)
    assert "/api/watchdog" in routes and "/api/news/publish" in routes
    assert "/api/saves/{fname}/restore" in routes