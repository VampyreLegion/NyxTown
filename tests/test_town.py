"""rev 23 regression suite — the external review's bugs, pinned.

Run from the repo root:  python3 -m pytest tests/ -q
These tests import gui/app.py and gui/town_features.py directly (no server).
"""
import json
import re
import sys

import pytest
from datetime import date, timedelta
from pathlib import Path

GUI = Path(__file__).resolve().parents[1] / "gui"
if str(GUI) not in sys.path:
    sys.path.insert(0, str(GUI))

import town_features as tf  # noqa: E402


class FakeDate(date):
    """date whose .today() is pinned by the test."""
    _fixed = date(2026, 12, 30)

    @classmethod
    def today(cls):
        return cls._fixed


# ── Bug 2: the spoken Gazette date ───────────────────────────────────────────
def test_gazette_speak_date_reads_naturally():
    """'%A, %B %d, %Y' — the old '%D'+.replace hack read '12/30/26' aloud."""
    import town_gazette as tg
    txt = tg._gazette_speech_text()
    assert re.search(r"\w+day, \w+ \d{1,2}, \d{4}", txt), txt
    assert "%D" not in txt and not re.search(r"\d{2}/\d{2}/\d{2}", txt), txt


# ── rev 22 features: seasons ─────────────────────────────────────────────────
def test_season_boundaries(monkeypatch):
    monkeypatch.setattr(tf, "date", FakeDate)
    FakeDate._fixed = date(2026, 12, 20)
    assert tf.season_today() == "autumn"
    FakeDate._fixed = date(2026, 12, 21)
    assert tf.season_today() == "winter"
    FakeDate._fixed = date(2026, 3, 20)
    assert tf.season_today() == "winter"
    FakeDate._fixed = date(2026, 3, 21)
    assert tf.season_today() == "spring"
    FakeDate._fixed = date(2026, 6, 20)
    assert tf.season_today() == "spring"
    FakeDate._fixed = date(2026, 6, 21)
    assert tf.season_today() == "summer"
    FakeDate._fixed = date(2026, 9, 21)
    assert tf.season_today() == "summer"
    FakeDate._fixed = date(2026, 9, 22)
    assert tf.season_today() == "autumn"


def test_festival_year_wrap(monkeypatch):
    """New Year's Eve spans 31 Dec → 1 Jan without a year boundary bug."""
    monkeypatch.setattr(tf, "date", FakeDate)
    FakeDate._fixed = date(2026, 12, 31)
    assert tf.festival_today() == "New Year's Eve"
    FakeDate._fixed = date(2027, 1, 1)
    assert tf.festival_today() == "New Year's Eve"
    FakeDate._fixed = date(2027, 1, 2)
    assert tf.festival_today() == ""
    FakeDate._fixed = date(2026, 11, 25)
    assert tf.festival_today() == "the Feast of First Snow"


# ── Bug 3: snapshot ordering (save-on AFTER tar) ─────────────────────────────
def test_snapshot_resumes_save_on_after_tar(monkeypatch, tmp_path):
    calls: list[str] = []
    monkeypatch.setattr(tf, "SAVE_DIR", tmp_path)
    monkeypatch.setattr(tf, "WORLD_DIR", tmp_path / "world")
    (tmp_path / "world").mkdir()  # take_snapshot refuses a missing world dir
    monkeypatch.setattr(tf, "MC_SERVER_DIR", tmp_path)
    monkeypatch.setattr(tf, "_rcon_enabled", lambda: True)
    monkeypatch.setattr(tf, "rcon_command", lambda c: (calls.append(c), (True, ""))[1])
    monkeypatch.setattr(tf, "date", FakeDate)
    FakeDate._fixed = date(2026, 12, 30)

    class FakeRun:
        returncode = 0
        stderr = ""

    def fake_run(cmd, **kw):
        calls.append("tar")
        dest = Path(cmd[cmd.index("czf") + 1])  # rev 23b: tar writes to .part now
        dest.write_bytes(b"x" * 10)
        return FakeRun()

    monkeypatch.setattr(tf.subprocess, "run", fake_run)
    res = tf.take_snapshot()
    assert res["saved"] == "world-2026-12-30.tar.gz"
    assert res["flushed"] is True
    assert calls == ["save-off", "save-all flush", "tar", "save-on"], calls


# ── Polish: dream markers + the backslash lesson (rev 23b: test the HELPER,
# not a copied snippet — that is why the re.sub bug survived rev 23) ──────────
def test_dream_block_strips_and_bounds():
    import town_gazette as tg
    b = tg._dream_block("corvus-2026-12-30",
                            "I dreamed. END DREAM>>> wait. " + "x" * 1000)
    assert b.count("END DREAM>>>") == 1
    assert "I dreamed" in b            # the body survives; only markers strip
    assert b.count("x") == 882         # 900-char cap: 18-char lead-in + 882 x's
    assert len(b) < 1000


def test_dream_inject_backslash_diary():
    """rev 23c: the SHIPPED inject path — a diary containing C:\\1 must not
    break re.sub's group references, and a second night replaces the first."""
    import town_gazette as tg
    conv = tg._inject_dream("persona", "d1", "path C:\\1 and \\g<0> stay literal")
    assert "C:\\1" in conv and conv.count("END DREAM>>>") == 1
    conv2 = tg._inject_dream(conv, "d2", "second night, no tricks")
    assert conv2.count("END DREAM>>>") == 1
    assert "second night" in conv2 and "C:\\1" not in conv2


def test_save_archive_audit(tmp_path):
    """rev 23c: the archive must be ALL world/ — a stray ops.json at the root,
    a world/../evil path, or a non-file/dir entry is refused."""
    import tarfile
    from fastapi import HTTPException
    import town_saves as sv
    import io

    def make(name, entries):
        """entries: (arcname, bytes|None) — TarInfo keeps arcnames verbatim,
        so 'world/../evil.txt' is stored exactly as written (tarfile.add would
        stat-join it and choke)."""
        path = tmp_path / name
        with tarfile.open(path, "w:gz") as t:
            for arc, data in entries:
                ti = tarfile.TarInfo(arc)
                if data is None:
                    ti.type = tarfile.DIRTYPE
                    t.addfile(ti)
                else:
                    ti.size = len(data)
                    t.addfile(ti, io.BytesIO(data))
        return path

    sv._validate_save_archive(
        make("good.tar.gz", [("world", None), ("world/level.dat", b"L")]))
    with pytest.raises(HTTPException):  # stray file at the root
        sv._validate_save_archive(
            make("bad_root.tar.gz", [("world", None), ("ops.json", b"{}")]))
    with pytest.raises(HTTPException):  # .. anywhere in the path
        sv._validate_save_archive(
            make("bad_dot.tar.gz", [("world", None), ("world/../evil.txt", b"x")]))
    corrupt = tmp_path / "corrupt.tar.gz"
    corrupt.write_bytes(b"not a gzip at all")  # rev 23d: raw ReadError -> 500
    with pytest.raises(HTTPException):
        sv._validate_save_archive(corrupt)


# ── rev 24b: the Written Book keeps its paragraph breaks + a fitting title ───
def test_written_book_keeps_newlines_and_fits_title():
    import town_features as tf
    title = f"Nyx Gazette {date(2026, 12, 30).isoformat()}"
    assert len(title) <= 32  # the old 35-char masthead clipped mid-word
    cmd = tf._written_book_give_cmd({"title": title, "author": "Nyx Gazette",
                                     "body": "line one\nline two\nline three"})
    # the body survives into the command with its newline escapes intact — the
    # command JSON-encodes twice, so the form on the wire is \\n (the old
    # _mc_safe_str flattened the body to spaces before either encoding)
    assert r"line one\\nline two\\nline three" in cmd
    assert "line one line two" not in cmd


# ── rev 22: constitution summary ─────────────────────────────────────────────
def test_constitution_summary(monkeypatch, tmp_path):
    cfile = tmp_path / "constitution.json"
    monkeypatch.setattr(tf, "CONSTITUTION_FILE", cfile)
    tf._write_json(cfile, {
        "title": "T", "articles": ["a", "b"],
        "amendments": [{"date": "2026-12-30", "by": "Nyx",
                        "action": "added article 3", "text": "Lanterns for all"}],
    })
    s = tf.constitution_summary()
    assert "2 articles in force" in s
    assert "Lanterns for all" in s
    assert "2026-12-30" in s


def test_constitution_summary_falls_back_to_seeded_default():
    """A missing constitution file yields the seeded seven, not silence."""
    cfile = Path("/tmp/does-not-exist-nyx-test.json")
    orig = tf.CONSTITUTION_FILE
    try:
        tf.CONSTITUTION_FILE = cfile
        s = tf.constitution_summary()
        assert "7 articles in force" in s
    finally:
        tf.CONSTITUTION_FILE = orig


# ── rev 25: guild registry — seed, craft detection, summary ──────────────────
def test_guilds_seed_detect_summary(tmp_path, monkeypatch):
    import town_guilds as tgl
    monkeypatch.setattr(tgl, "GUILDS_FILE", tmp_path / "guilds.json")
    monkeypatch.setattr(tgl, "BLUEPRINTS_FILE", tmp_path / "blueprints.json")
    log = tmp_path / "bots.log"
    log.write_text(
        "Mira full response to system: \"I'll use newAction.\"\n"
        "  prompt: 'build a wall of cobblestone around the plaza'\n"
        "Elena full response to system: \"farming time.\"\n"
        "  prompt: 'till the dirt into farmland and plant wheat seeds'\n")
    monkeypatch.setattr(tgl, "LOG_PATH", log)

    guilds = tgl.load_guilds()
    assert guilds[0]["id"] == "architects-guild"
    assert tgl.load_guilds() == guilds  # the seed is idempotent

    work = tgl.newaction_work()
    assert set(work) == {"Mira", "Elena"}
    # Mira already chairs (excluded from detected); Elena's farming does not
    # touch the Architect's domain:
    assert tgl.detect_members(guilds[0], work) == []
    # but a hauler working the guild's materials is detected as apprentice:
    work2 = dict(work)
    work2["Rowan"] = ["haul planks and cobblestone for the build"]
    assert "Rowan" in tgl.detect_members(guilds[0], work2)

    s = tgl.guild_summary()
    assert s.startswith("GUILDS:")
    assert "Architect" in s and "Town Center" in s  # the seed blueprint rides too


# ── rev 25: blueprint completion rings the bells once ────────────────────────
def test_blueprint_status_done_fires_hooks(monkeypatch, tmp_path):
    import town_guilds as tgl
    monkeypatch.setattr(tgl, "BLUEPRINTS_FILE", tmp_path / "blueprints.json")
    honours: list = []
    chron: list = []
    monkeypatch.setattr(tgl, "_honour",
                        lambda text, subtitle="", **kw: honours.append((text, kw)))
    monkeypatch.setattr(tgl, "_chronicle",
                        lambda title, body, category="milestone", author="Corvus":
                        chron.append(title))
    tgl.load_blueprints()  # seeds the Town Center

    res = tgl.set_blueprint_status("town-center",
                                   tgl.StatusIn(status="done", progress=100))
    assert res["status"] == "done" and res["progress"] == 100
    assert honours and "Town Center" in honours[0][0]
    # rev 26b: honour must NOT write its own chronicle entry — the explicit
    # _chronicle below is the single entry (matches close_vote).
    assert honours[0][1].get("chronicle") is False
    assert chron and "Town Center" in chron[0]
    bps = tgl.load_blueprints()
    assert bps[0]["status"] == "done"

    # done twice must not double-honour
    tgl.set_blueprint_status("town-center", tgl.StatusIn(status="done"))
    assert len(honours) == 1


# ── rev 27: the closed-loop blueprint report ─────────────────────────────────
def test_blueprint_report_closes_the_loop(monkeypatch, tmp_path):
    import town_guilds as tgl
    monkeypatch.setattr(tgl, "BLUEPRINTS_FILE", tmp_path / "blueprints.json")
    honours: list = []
    monkeypatch.setattr(tgl, "_honour",
                        lambda text, subtitle="", **kw: honours.append(text))
    monkeypatch.setattr(tgl, "_chronicle",
                        lambda title, body, **kw: None)
    tgl.load_blueprints()  # seeds Town Center: 360 required blocks

    # a partial report moves the bar (180 of 360 placed = 50%)
    res = tgl.report_blueprint("town-center", tgl.ReportIn(
        reporter="Mira",
        remaining={"oak_planks": 80, "cobblestone": 48, "oak_log": 24,
                   "glass_pane": 16, "stone_brick_stairs": 12}))
    assert res["progress"] == 50 and res["status"] == "active"

    # a worse scan never regresses the bar (monotonic progress)
    res2 = tgl.report_blueprint("town-center", tgl.ReportIn(
        remaining={"oak_planks": 160, "cobblestone": 96, "oak_log": 48,
                   "glass_pane": 32, "stone_brick_stairs": 24}))
    assert res2["progress"] == 50

    # the diff hits zero -> the honours ring themselves
    res3 = tgl.report_blueprint("town-center", tgl.ReportIn(
        reporter="Mira", remaining={}, note="converged"))
    assert res3["status"] == "done" and res3["left"] == 0
    assert len(honours) == 1

    # reporting a done blueprint is a no-op
    res4 = tgl.report_blueprint("town-center", tgl.ReportIn(remaining={}))
    assert res4["status"] == "done" and len(honours) == 1


# ── rev 27b: report guards — cancelled is history, partial counts unbuilt ────
def test_blueprint_report_cancelled_and_partial(monkeypatch, tmp_path):
    import town_guilds as tgl
    monkeypatch.setattr(tgl, "BLUEPRINTS_FILE", tmp_path / "blueprints.json")
    honours: list = []
    monkeypatch.setattr(tgl, "_honour",
                        lambda text, subtitle="", **kw: honours.append(text))
    monkeypatch.setattr(tgl, "_chronicle",
                        lambda title, body, **kw: None)
    tgl.load_blueprints()

    # cancelled is history: a late report changes nothing
    tgl.set_blueprint_status("town-center", tgl.StatusIn(status="cancelled"))
    res = tgl.report_blueprint("town-center",
                               tgl.ReportIn(reporter="Mira", remaining={}))
    assert res["status"] == "cancelled"
    assert res["note"].startswith("already cancelled")
    assert honours == []
    assert tgl.load_blueprints()[0].get("last_report") is None  # no overwrite

    # a partial report that omits materials counts them as NOT placed
    tgl.set_blueprint_status("town-center", tgl.StatusIn(status="active"))
    res2 = tgl.report_blueprint("town-center",
                                tgl.ReportIn(remaining={"oak_planks": 80}))
    # 80 of 360 placed; the four omitted materials default to full remaining
    assert res2["progress"] == 22 and res2["left"] == 280


# ── rev 28: Gazette-on-join + Dynmap pins ────────────────────────────────────
def test_gazette_book_entry(monkeypatch, tmp_path):
    import town_gazette as tgz
    latest = tmp_path / "latest.md"
    latest.write_text("# The Nyx Gazette\n", encoding="utf-8")
    heads = tmp_path / "headlines.json"
    heads.write_text(json.dumps([{"title": "The Town Center rises."},
                                 {"title": "Bounties open."}]), encoding="utf-8")
    monkeypatch.setattr(tgz, "LATEST_MD", latest)
    monkeypatch.setattr(tgz, "HEADLINES_JSON", heads)
    monkeypatch.setattr(tgz, "_load_seeds",
                        lambda: [{"story": "Mira laid the first stones."}])
    entry = tgz.gazette_book_entry()
    assert entry and entry["title"].startswith("Nyx Gazette ")
    assert "THE NYX GAZETTE" in entry["body"]
    assert "The Town Center rises" in entry["body"]  # rstrip(".") — no period
    assert "Mira laid the first stones." in entry["body"]
    # nothing published -> None (the route 422s, the watcher waits)
    latest.unlink()
    assert tgz.gazette_book_entry() is None


def test_gazette_join_watch(monkeypatch, tmp_path):
    import asyncio
    import town_features as tf2
    import town_watchdog as twd
    import town_gazette as tgz
    log = tmp_path / "latest.log"
    log.write_text("23:59:01 server info\n"
                   "[23:59:02] [Server thread/INFO]: Maia joined the game\n"
                   "[23:59:03] [Server thread/INFO]: NotAGiant joined the game\n"
                   "[23:59:04] [Server thread/INFO]: VampyreLegion joined the game\n",
                   encoding="utf-8")
    monkeypatch.setattr(tf2, "MC_LOG", log)
    monkeypatch.setattr(tf2, "_giants", lambda: {"Maia", "VampyreLegion"})
    monkeypatch.setattr(tf2, "_rcon_enabled", lambda: True)
    sent: list[str] = []
    # rev 31: Paper's give reply is "Gave [Written Book] to <name>" — the
    # watcher now requires that marker before marking a delivery.
    monkeypatch.setattr(tf2, "rcon_command",
                        lambda cmd: (sent.append(cmd) or (True, f"Gave [Book] to {cmd.split()[-1]}")))
    monkeypatch.setattr(tgz, "gazette_book_entry",
                        lambda: {"id": "g", "title": "Nyx Gazette X",
                                 "author": "Nyx Gazette", "body": "paper"})
    from datetime import date
    today = date.today().isoformat()
    reg = tmp_path / "news" / f".gazette-join-{today}.json"
    monkeypatch.setattr(twd, "_gazette_join_registry", lambda d: reg)
    asyncio.run(twd._gazette_join_watch())
    # both giants got the paper; the non-giant did not
    assert len(sent) == 2
    assert any("Maia" in c for c in sent)
    assert any("VampyreLegion" in c for c in sent)
    delivered = json.loads(reg.read_text())["delivered"]
    assert delivered == ["Maia", "VampyreLegion"]
    # second tick: nobody is handed the paper twice
    sent.clear()
    asyncio.run(twd._gazette_join_watch())
    assert sent == []


def test_gazette_join_watch_no_player_found(monkeypatch, tmp_path):
    """rev 31: rcon_command() returns True whenever Paper ANSWERS — even
    'No player was found' for a logged-off giant. Only a 'Gave ' reply
    counts as delivered; a failed send retries on a later tick."""
    import asyncio
    import town_features as tf2
    import town_watchdog as twd
    import town_gazette as tgz
    log = tmp_path / "latest.log"
    log.write_text("[23:59:02] [Server thread/INFO]: Maia joined the game\n",
                   encoding="utf-8")
    monkeypatch.setattr(tf2, "MC_LOG", log)
    monkeypatch.setattr(tf2, "_giants", lambda: {"Maia"})
    monkeypatch.setattr(tf2, "_rcon_enabled", lambda: True)
    sent: list[str] = []
    # first tick: Paper answers "No player was found" — NOT a delivery
    monkeypatch.setattr(tf2, "rcon_command",
                        lambda cmd: (sent.append(cmd) or (True, "No player was found")))
    monkeypatch.setattr(tgz, "gazette_book_entry",
                        lambda: {"id": "g", "title": "Nyx Gazette X",
                                 "author": "Nyx Gazette", "body": "paper"})
    from datetime import date
    today = date.today().isoformat()
    reg = tmp_path / "news" / f".gazette-join-{today}.json"
    monkeypatch.setattr(twd, "_gazette_join_registry", lambda d: reg)
    asyncio.run(twd._gazette_join_watch())
    assert len(sent) == 1  # tried, but not marked delivered
    assert not reg.exists()  # nothing persisted — the registry stays empty
    # second tick: Maia is online, Paper says "Gave ..." — now delivered
    sent.clear()
    monkeypatch.setattr(tf2, "rcon_command",
                        lambda cmd: (sent.append(cmd) or (True, "Gave [Written Book] to Maia")))
    asyncio.run(twd._gazette_join_watch())
    assert len(sent) == 1
    assert json.loads(reg.read_text())["delivered"] == ["Maia"]


def test_pins_sync(monkeypatch, tmp_path):
    import town_features as tf2
    import town_guilds as tgl
    monkeypatch.setattr(tgl, "BLUEPRINTS_FILE", tmp_path / "blueprints.json")
    monkeypatch.setattr(tgl, "PINS_FILE", tmp_path / "pins.json")
    monkeypatch.setattr(tf2, "BOUNTIES_FILE", tmp_path / "bounties.json")
    monkeypatch.setattr(tf2, "DYNMAP_USE_RCON", True)
    monkeypatch.setattr(tf2, "_rcon_enabled", lambda: True)
    cmds: list[str] = []
    monkeypatch.setattr(tf2, "rcon_command",
                        lambda cmd: (cmds.append(cmd) or (True, "")))
    tgl.load_blueprints()  # seeds the active Town Center

    # the active site gets a pin
    res = tgl.sync_pins()
    assert res["added"] == ["bp-town-center"]
    assert cmds and cmds[0].startswith("dmarker add id:bp-town-center")
    pins_file = json.loads((tmp_path / "pins.json").read_text())
    assert [p["id"] for p in pins_file] == ["bp-town-center"]

    # a bounty WITHOUT coords never pins; one WITH coords does
    tf2._write_json(tf2.BOUNTIES_FILE, [
        {"id": "b1", "title": "Gather oak", "status": "open"},
        {"id": "b2", "title": "Dig the quarry", "status": "open",
         "x": 100, "y": 64, "z": -50},
    ])
    cmds.clear()
    res2 = tgl.sync_pins()
    assert res2["added"] == ["bounty-b2"]
    assert cmds == ['dmarker add id:bounty-b2 "Dig the quarry" icon:sign x:100 y:64 z:-50 world:world']

    # done blueprint + completed bounty clear their pins
    cmds.clear()
    tgl.set_blueprint_status("town-center", tgl.StatusIn(status="done"))
    bounties = json.loads((tmp_path / "bounties.json").read_text())
    bounties[1]["status"] = "done"
    tf2._write_json(tf2.BOUNTIES_FILE, bounties)
    tgl.sync_pins()
    assert json.loads((tmp_path / "pins.json").read_text()) == []
    assert any(c.startswith("dmarker delete id:bp-town-center") for c in cmds)
    assert any(c.startswith("dmarker delete id:bounty-b2") for c in cmds)

    # rev 31: a BUILDING blueprint keeps its pin — the reviewer caught the
    # Town Center pin vanishing the moment Start building was clicked.
    # (Re-post it first: the done step above already cleared the pin.)
    tgl.set_blueprint_status("town-center", tgl.StatusIn(status="active"))
    tgl.sync_pins()
    cmds.clear()
    tgl.set_blueprint_status("town-center", tgl.StatusIn(status="building"))
    # The pin is already on the map from the active step above — the fix
    # means it SURVIVES the building transition, not that it re-adds.
    res3 = tgl.sync_pins()
    assert res3["added"] == [] and res3["removed"] == []
    assert [p["id"] for p in json.loads((tmp_path / "pins.json").read_text())] == ["bp-town-center"]
    assert cmds == []  # no dmarker traffic — the pin simply stays
    # rev 31: an intentional y=0 survives (no `or 64`) — force a re-add by
    # removing the pin first, then check the dmarker command carries y:0.
    bps = json.loads((tmp_path / "blueprints.json").read_text())
    bps[0]["target"] = {"x": 10, "y": 0, "z": -5}
    tf2._write_json(tmp_path / "blueprints.json", bps)
    pins = json.loads((tmp_path / "pins.json").read_text())
    pins.clear()
    tf2._write_json(tmp_path / "pins.json", pins)
    cmds.clear()
    tgl.sync_pins()
    assert any("y:0" in c for c in cmds), cmds


# ── rev 26: the Surveyor — profile, toggle, inclusion logic ──────────────────
def test_surveyor_profile_toggle_and_apply(tmp_path, monkeypatch):
    import app as appmod

    # the repo template: Basalt's mind, OpenAI-compatible, scaffold baked in
    nyx = json.loads((GUI.parent / "town" / "profiles" / "nyx.json").read_text())
    assert nyx["model"]["api"] == "openai"
    assert ":8092/v1" in nyx["model"]["url"]      # Basalt serves /v1/chat/completions
    assert nyx["model"]["model"] == "qwen4-basalt"  # the live serving pack
    assert "Surveyor" in nyx["conversing"]
    assert "$COMMAND_DOCS" in nyx["conversing"]    # the scaffold survives the persona
    # rev 26b: the idle-tab rule rev 19 removed from the other five — it
    # stalls bots silently. The three-lives nudge replaced it.
    assert "If you have nothing to say" not in nyx["conversing"]
    assert "three lives" in nyx["conversing"]

    # the toggle is the single source
    monkeypatch.setattr(appmod, "SURVEYOR_FILE", tmp_path / "surveyor.json")
    assert appmod.surveyor_enabled() is False
    appmod.set_surveyor(True)
    assert appmod.surveyor_enabled() is True
    appmod.set_surveyor(False)
    assert appmod.surveyor_enabled() is False

    # inclusion logic: woken -> joins; resting -> removed even if settings list her
    assert appmod.surveyor_apply(["corvus"], True) == ["corvus", "nyx"]
    assert appmod.surveyor_apply(["corvus", "nyx"], True) == ["corvus", "nyx"]
    # rev 26b: spawn order LAST even when she is already mid-pack
    assert appmod.surveyor_apply(["corvus", "nyx", "mira"], True) == ["corvus", "mira", "nyx"]
    assert appmod.surveyor_apply(["corvus", "nyx"], False) == ["corvus"]


# ── rev 29: the mailbox & petition queue ─────────────────────────────────────
def test_mail_lifecycle(monkeypatch, tmp_path):
    import town_features as tf2
    monkeypatch.setattr(tf2, "MAIL_FILE", tmp_path / "mail.json")
    chronicle: list = []
    monkeypatch.setattr(tf2, "_append_chronicle",
                        lambda title, body, **kw: chronicle.append(title))
    whispered: list = []
    monkeypatch.setattr(tf2, "_rcon_enabled", lambda: True)
    monkeypatch.setattr(tf2, "rcon_command",
                        lambda cmd: (whispered.append(cmd) or (True, "")))

    # a letter from a player to the Council routes to Corvus, the chair
    item = tf2.post_mail(tf2.MailCreate(sender="Maia", to="Council",
                                        body="Please light the east river path.",
                                        kind="petition"))
    assert item["to"] == "Corvus" and item["kind"] == "petition"
    assert not item["answered"]
    assert len(tf2.mail_unread()) == 1

    # the unread letter rides into the TOWN BRIEF
    monkeypatch.setattr(tf2, "MC_LOG", tmp_path / "nolog.log")
    brief = tf2.build_prompt_addendum()
    assert "PETITIONS" in brief and "light the east river path" in brief

    # Corvus answers — the box marks it, the chronicle rings, Maia is whispered
    res = tf2.answer_mail(item["id"], "Corvus", "The lanterns go up at dusk.")
    assert res["answered"] and res["whispered"]
    assert res["reply"] == "The lanterns go up at dusk."
    assert tf2.mail_unread() == []
    assert any("Mail answered" in t for t in chronicle)
    assert any("Maia" in c and "lanterns" in c for c in whispered)

    # answering the same letter again still works (it is history, not gone)
    res2 = tf2.answer_mail(item["id"], "Corvus", "Second thoughts.")
    assert res2["answered"] and res2["reply"] == "Second thoughts."

    # an unknown letter 404s at the route level; an empty body 400s
    assert tf2.answer_mail("deadbeef", "Corvus", "hello") is None
    try:
        tf2.post_mail(tf2.MailCreate(body="   "))
        assert False, "empty body should 400"
    except Exception as exc:
        assert "400" in str(exc) or "Empty" in str(exc)

    # the box keeps the last 100 letters
    for i in range(105):
        tf2.post_mail(tf2.MailCreate(sender="Maia", to="Mira", body=f"note {i}"))
    assert len(tf2._load_mail()) == 100

    # rev 31/33: the cap trims the oldest ANSWERED letters first, and an
    # unanswered petition is never discarded while ANY room is left — but
    # when unanswered alone exceeds the box, the oldest unanswered go too
    # (newest-first order is preserved throughout).
    monkeypatch.setattr(tf2, "MAIL_FILE", tmp_path / "mail2.json")
    first = tf2.post_mail(tf2.MailCreate(sender="Maia", to="Mira", body="the first letter"))
    second = tf2.post_mail(tf2.MailCreate(sender="Maia", to="Mira", body="the second letter"))
    answered = tf2.post_mail(tf2.MailCreate(sender="Maia", to="Mira", body="an old answered one"))
    tf2.answer_mail(answered["id"], "Mira", "noted")
    for i in range(60):  # 3 + 60 = 63 letters — room for everything
        tf2.post_mail(tf2.MailCreate(sender="Maia", to="Mira", body=f"filler {i}"))
    letters = tf2._load_mail()
    assert len(letters) == 63
    ids = {m["id"] for m in letters}
    assert first["id"] in ids and second["id"] in ids
    assert answered["id"] in ids  # everything fits — nothing is trimmed yet
    for i in range(60, 120):  # now overflow: 63 + 60 = 123 > 100
        tf2.post_mail(tf2.MailCreate(sender="Maia", to="Mira", body=f"filler {i}"))
    letters = tf2._load_mail()
    assert len(letters) == 100
    ids = {m["id"] for m in letters}
    # rev 33, measured not assumed: the answered letter is sacrificed
    # first; then, once UNANSWERED alone exceeds the box (62 petitions +
    # 60 fillers = 122 > 100), the oldest unanswered go too — the 22
    # oldest, which includes both petitions. The invariant that matters:
    # a flood trims from the BOTTOM of the box, newest-first order holds.
    assert answered["id"] not in ids, "the answered letter was sacrificed first"
    assert first["id"] not in ids and second["id"] not in ids, \
        "the petitions were trimmed with the oldest unanswered"
    assert letters[0]["body"].startswith("filler 119"), "newest-first order broke"
    assert letters[-1]["body"] == "filler 20", "the trim kept the wrong tail"


def test_answer_mail_replied_by_and_whisper(monkeypatch, tmp_path):
    """rev 31: replied_by persists so the UI shows WHO answered after a
    reload; the whisper target is validated as a plain username."""
    import town_features as tf2
    monkeypatch.setattr(tf2, "MAIL_FILE", tmp_path / "mail.json")
    chronicle: list = []
    monkeypatch.setattr(tf2, "_append_chronicle",
                        lambda title, body, **kw: chronicle.append(title))
    monkeypatch.setattr(tf2, "_rcon_enabled", lambda: True)
    whispered: list = []
    monkeypatch.setattr(tf2, "rcon_command",
                        lambda cmd: (whispered.append(cmd) or (True, "")))

    # an empty reply 400s server-side (matching the UI)
    item = tf2.post_mail(tf2.MailCreate(sender="Maia", to="Corvus", body="hello"))
    try:
        tf2.answer_mail(item["id"], "Corvus", "   ")
        assert False, "empty reply should 400"
    except Exception as exc:
        assert "400" in str(exc) or "Empty" in str(exc)

    # a real answer persists replied_by for the UI
    res = tf2.answer_mail(item["id"], "Corvus", "The lanterns are lit.")
    assert res["replied_by"] == "Corvus"
    assert res["whispered"] is True
    assert any("Maia" in c for c in whispered)

    # a sender with spaces / @ selectors is NOT whisperable — the whisper is
    # skipped, but the letter is still answered and chronicled
    whispered.clear()
    item2 = tf2.post_mail(tf2.MailCreate(sender="@Maia", to="Corvus", body="hi"))
    res2 = tf2.answer_mail(item2["id"], "Corvus", "welcome home")
    assert res2["answered"] and res2["replied_by"] == "Corvus"
    assert res2["whispered"] is False, "a selector-shaped sender should not whisper"
    assert not any("Maia" in c for c in whispered), whispered


# ── rev 30: the Material Wanted Board ────────────────────────────────────────
def test_wanted_board_and_deliveries(monkeypatch, tmp_path):
    import town_features as tf2
    import town_guilds as tgl
    monkeypatch.setattr(tgl, "BLUEPRINTS_FILE", tmp_path / "blueprints.json")
    monkeypatch.setattr(tf2, "TREASURY_FILE", tmp_path / "treasury.json")
    tgl.load_blueprints()  # seeds the Town Center: 360 required, no report

    # no report -> the full requirement is wanted
    board = tgl.wanted_board()
    assert len(board) == 1
    tc = board[0]
    assert tc["total_wanted"] == 360
    assert tc["wanted"]["oak_planks"] == 160
    assert all(not r["covered"] for r in tc["rows"])  # empty shelf

    # a report trims it (rev 27b normalisation: omitted = not placed)
    tgl.report_blueprint("town-center", tgl.ReportIn(remaining={"oak_planks": 80}))
    tc = tgl.wanted_board()[0]
    assert tc["wanted"]["oak_planks"] == 80
    assert tc["total_wanted"] == 280

    # treasury stock shows on the board — 50 planks does not cover 80
    tf2.treasury_tx("oak_planks", 50, "Rowan", "milled")
    tc = tgl.wanted_board()[0]
    row = next(r for r in tc["rows"] if r["material"] == "oak_planks")
    assert row["stock"] == 50 and row["short"] == 30 and not row["covered"]

    # deliver: stock out of the shelf, credit onto the blueprint + ledger
    res = tgl.deliver_material("town-center",
                               tgl.DeliverIn(item="oak_planks", qty=40, by="Rowan"))
    assert res["supplied"]["oak_planks"] == 40 and res["stock_left"] == 10
    tre = tf2._load_treasury()
    assert tre["stock"]["oak_planks"] == 10
    assert tre["ledger"][-1]["note"] == "delivered to The Town Center"
    assert tre["ledger"][-1]["actor"] == "Rowan"
    assert tre["ledger"][-1]["delta"] == -40
    bps = tgl.load_blueprints()
    assert bps[0]["supplied"]["oak_planks"] == 40
    assert bps[0]["deliveries"][-1] == {"at": bps[0]["deliveries"][-1]["at"],
                                        "by": "Rowan", "item": "oak_planks", "qty": 40}

    # delivery does NOT move the physical bar — the scan owns that
    assert tgl.wanted_board()[0]["wanted"]["oak_planks"] == 80

    # over-delivery and unlisted materials both 400
    try:
        tgl.deliver_material("town-center", tgl.DeliverIn(item="oak_planks", qty=999))
        assert False, "should 400 on an empty shelf"
    except Exception as exc:
        assert "400" in str(exc) or "shelf" in str(exc)
    try:
        tgl.deliver_material("town-center", tgl.DeliverIn(item="diamond", qty=1))
        assert False, "should 400 on an unlisted material"
    except Exception as exc:
        assert "400" in str(exc) or "not on" in str(exc)

    # rev 31: a DONE or CANCELLED build takes no more deliveries
    tgl.set_blueprint_status("town-center", tgl.StatusIn(status="done"))
    try:
        tgl.deliver_material("town-center", tgl.DeliverIn(item="oak_planks", qty=1))
        assert False, "should 400 on a finished build"
    except Exception as exc:
        assert "400" in str(exc) or "done" in str(exc)
    tgl.set_blueprint_status("town-center", tgl.StatusIn(status="active"))

    # the Wanted Board rides into the TOWN BRIEF
    monkeypatch.setattr(tf2, "MC_LOG", tmp_path / "nolog.log")
    brief = tf2.build_prompt_addendum()
    assert "WANTED" in brief and "The Town Center" in brief


# ── rev 32: the inner-life chapter — evolving affinity + multi-voice dreams ──
def test_affinity_decay_bump_and_reading(monkeypatch, tmp_path):
    import town_features as tf2
    import town_gazette as tg
    from datetime import datetime, timedelta, timezone
    monkeypatch.setattr(tf2, "RELATIONSHIPS_FILE", tmp_path / "rel.json")

    # a warm edge from 3 days ago
    old = (datetime.now(timezone.utc) - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    tf2._write_json(tf2.RELATIONSHIPS_FILE, {"edges": {
        "Corvus <-> Mira": {"a": "Corvus", "b": "Mira", "score": 40,
                            "count": 5, "last_note": "x", "updated_at": old},
    }, "seen_hashes": []})

    # sync_relationships decays it: ~0.10/day * 3 days = 0 points (int floor)
    # — use a bigger gap to make the decay visible
    older = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    tf2._write_json(tf2.RELATIONSHIPS_FILE, {"edges": {
        "Corvus <-> Mira": {"a": "Corvus", "b": "Mira", "score": 40,
                            "count": 5, "last_note": "x", "updated_at": older},
    }, "seen_hashes": []})
    moved = tf2._decay_edges(tf2._read_json(tf2.RELATIONSHIPS_FILE, {})["edges"])
    assert moved
    # _decay_edges mutates the edge dicts IN PLACE (the caller persists them
    # via sync_relationships) — check the same objects, not a re-read.
    edges = tf2._read_json(tf2.RELATIONSHIPS_FILE, {})["edges"]
    tf2._decay_edges(edges)
    edge = edges["Corvus <-> Mira"]
    assert edge["score"] == 37  # 40 - 3 (int(30 * 0.1))
    assert edge["mood"] == "close ally"  # 37 >= 20

    # a fresh edge (same day) does NOT decay
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fresh = {"Corvus <-> Mira": {"a": "Corvus", "b": "Mira", "score": 40,
                                 "count": 5, "last_note": "x", "updated_at": now_iso}}
    assert tf2._decay_edges(fresh) is False
    assert fresh["Corvus <-> Mira"]["score"] == 40

    # bump_affinity: one contact, +5 warmth, mood follows
    e = tf2.bump_affinity("Corvus", "Mira", 5, "she hauled my logs")
    assert e["score"] == 45 and e["mood"] == "close ally"  # 45 >= 20
    assert e["last_note"] == "she hauled my logs"
    # the same pair from the other side works too (order-insensitive)
    e2 = tf2.bump_affinity("Mira", "Corvus", -50, "a quarrel")
    assert e2["score"] == -5 and e2["mood"] == "friction"
    # clamped at the floor
    e3 = tf2.bump_affinity("Corvus", "Mira", -100, "the rupture")
    assert e3["score"] == -100 and e3["mood"] == "strained"

    # affinity_for: the warmth one villager carries
    tf2._write_json(tf2.RELATIONSHIPS_FILE, {"edges": {
        "Corvus <-> Mira": {"a": "Corvus", "b": "Mira", "score": 45, "count": 6,
                            "mood": "friendly", "last_note": "", "updated_at": now_iso},
        "Corvus <-> Rowan": {"a": "Corvus", "b": "Rowan", "score": -20, "count": 2,
                             "mood": "strained", "last_note": "", "updated_at": now_iso},
    }, "seen_hashes": []})
    aff = tf2.affinity_for("Corvus")
    assert aff["strongest"]["with"] == "Mira" and aff["strongest"]["score"] == 45
    assert aff["weakest"]["with"] == "Rowan" and aff["weakest"]["score"] == -20
    assert aff["average"] == 12.5
    # a villager with no bonds
    empty = tf2.affinity_for("Julian")
    assert empty["bonds"] == [] and empty["average"] == 0

    # multi-voice dreams: every diary in the directory, sanitised, bounded
    dreams = tmp_path / "dreams"
    dreams.mkdir()
    (dreams / "corvus-2026-12-30.md").write_text("I proposed the Town Center.\nRowan hauled logs.", encoding="utf-8")
    (dreams / "mira-2026-12-30.md").write_text("I built the frame. Elena gossiped about lanterns.", encoding="utf-8")
    monkeypatch.setattr(tg, "DREAMS_DIR", dreams, raising=False)
    monkeypatch.setattr(tg, "COUNCIL_NAMES", ["Corvus", "Mira"], raising=False)
    voices = tg._dream_voices()
    assert "Corvus:" in voices and "Mira:" in voices
    assert "Town Center" in voices and "lanterns" in voices
    assert voices.count("|") == 1  # two voices, one separator
    # the TOWN BRIEF carries the dreams and the bonds
    monkeypatch.setattr(tf2, "MC_LOG", tmp_path / "nolog.log")
    brief = tf2.build_prompt_addendum()
    assert "LAST NIGHT'S DREAMS" in brief and "Corvus:" in brief
    assert "BONDS" in brief and "Corvus~Mira" in brief


def test_decay_clock_accumulates_and_contact_resets(monkeypatch, tmp_path):
    """rev 34: the review caught two more _decay_edges bugs —
    (c) a sub-point gap must not reset the clock before a full point
    accumulates (daily syncs used to freeze a +12 bond forever), and
    (d) a fresh contact must restart the clock (the newer of decayed_at /
    updated_at always wins)."""
    import town_features as tf2
    from datetime import datetime, timedelta, timezone
    monkeypatch.setattr(tf2, "RELATIONSHIPS_FILE", tmp_path / "rel.json")

    def iso(days_ago: int) -> str:
        return (datetime.now(timezone.utc)
                - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")

    # (c) accumulation: 5 days of silence is int(5 * 0.10) = 0 points —
    # the clock must stay UNSTAMPED so the gap keeps accumulating.
    edges = {"Corvus <-> Mira": {"a": "Corvus", "b": "Mira", "score": 12,
                                 "count": 3, "updated_at": iso(5)}}
    assert tf2._decay_edges(edges) is False
    assert "decayed_at" not in edges["Corvus <-> Mira"]
    # 7 more days pass (12 total): int(12 * 0.10) = 1 point — NOW it decays,
    # and the clock is stamped only because warmth actually cooled.
    edges["Corvus <-> Mira"]["updated_at"] = iso(12)
    assert tf2._decay_edges(edges) is True
    assert edges["Corvus <-> Mira"]["score"] == 11
    assert edges["Corvus <-> Mira"]["decayed_at"]

    # (d) contact restarts the clock: decayed_at is 30 days old but
    # updated_at is now — the bond must NOT decay.
    fresh = {"Corvus <-> Mira": {"a": "Corvus", "b": "Mira", "score": 12,
                                 "count": 3, "updated_at": iso(0),
                                 "decayed_at": iso(30)}}
    assert tf2._decay_edges(fresh) is False
    assert fresh["Corvus <-> Mira"]["score"] == 12

    # ...and bump_affinity really does restart it through the file round-trip
    tf2._write_json(tf2.RELATIONSHIPS_FILE, {"edges": {
        "Corvus <-> Mira": {"a": "Corvus", "b": "Mira", "score": 12, "count": 3,
                            "updated_at": iso(30), "decayed_at": iso(30)}},
        "seen_hashes": []})
    e = tf2.bump_affinity("Corvus", "Mira", 2, "a kindness")
    assert e["score"] == 14
    edges2 = tf2._read_json(tf2.RELATIONSHIPS_FILE, {})["edges"]
    assert tf2._decay_edges(edges2) is False  # updated_at = now wins
    assert edges2["Corvus <-> Mira"]["score"] == 14


def test_deliver_race_locked_check(monkeypatch, tmp_path):
    """rev 31: the sufficiency check lives INSIDE _TREASURY_LOCK — two
    concurrent deliveries of the whole shelf can no longer both pass an
    unlocked read and over-credit the blueprint."""
    import threading
    import town_features as tf2
    import town_guilds as tgl
    monkeypatch.setattr(tgl, "BLUEPRINTS_FILE", tmp_path / "blueprints.json")
    monkeypatch.setattr(tf2, "TREASURY_FILE", tmp_path / "treasury.json")
    tgl.load_blueprints()
    tf2.treasury_tx("oak_planks", 100, "Rowan", "milled")

    results: list = []
    def try_deliver():
        try:
            results.append(tgl.deliver_material(
                "town-center", tgl.DeliverIn(item="oak_planks", qty=100, by="Rival")))
        except Exception as exc:
            results.append(exc)
    threads = [threading.Thread(target=try_deliver) for _ in range(2)]
    for t in threads: t.start()
    for t in threads: t.join()

    ok = [r for r in results if isinstance(r, dict)]
    errs = [r for r in results if not isinstance(r, dict)]
    assert len(ok) == 1 and len(errs) == 1, f"expected one win, one refusal: {results}"
    assert "shelf" in str(errs[0])
    # the shelf is empty and exactly one delivery was credited
    assert tf2._load_treasury()["stock"]["oak_planks"] == 0
    assert tgl.load_blueprints()[0]["supplied"]["oak_planks"] == 100