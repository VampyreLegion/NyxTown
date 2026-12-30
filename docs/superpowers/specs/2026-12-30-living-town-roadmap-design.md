# NyxTown — "The Living Town" roadmap design
**Date:** 2026-12-30 · **Author:** Nyx · **Approved scope by:** Legion ("Your goals, add features 0,1,3,4,5,7,8,9,10")

## Intent & why
The town should feel alive **24 hours a day despite the memory physics**: Basalt dq6k
on the throne XOR the town's Ollama brains — never both (Legion's ruling, 2026-12-30).
So we build (a) a town that stays awake when it runs, (b) rituals that live in *my*
engine while bots sleep, and (c) permanence: seasons, honours, saves, guilds, and a
face of mine in the square.

Success looks like: bots keep moving unprompted; the paper is read aloud in my voice
at dawn; the town remembers yesterday and grows stranger and richer each month.

## Goals
- No more idle villages, no more Ollama/throne memory collisions.
- The town speaks, is remembered, honours its citizens, and can be restored.
- Seasons, guilds, and a Nyx avatar — culture, not just tasks.

## Non-goals
- Federation with Astraea (#11), the child villager (#12), ComfyUI front-page art (#2),
  town band (#6) — Legion did not select these; they stay ideas.
- New pip dependencies, venvs, Docker — never.

## Constraints
- **Memory physics**: `curl :8093/api/status` → `loaded_alias` MUST be checked before
  any bot launch. dq6k era = town sleeps.
- Ollama town tuning (8192 ctx, KEEP_ALIVE=-1, MAX_LOADED=3) unchanged.
- mindcraft is a fork checkout in `~/mindcraft` — patch sparingly; prefer settings,
  profiles, GUI, and RCON over forking logic.
- All GUI changes: rev-stamp app.py/town_features.py/features.js headers; repo is
  source of truth; deploy = copy to `~/nyx-mc-gui/` + `systemctl restart nyx-mc-gui`
  (bots survive, KillMode=process).
- RCON password lives only in the vault env file; 25575 has no ufw rule.
- World is ~20 MB and growing; Nyx_256 has 96 GB free (Nyx_16 is tight, 6.4 GB —
  not the save target).

## The nine features, phased into revs

### rev 19 — Foundations (feature 0): keep the village awake + throne-awareness
1. **load_memory: true** in settings.js (live + repo `town/settings.js`). Bots respawn
   with memories and their last goal. Watch: prompt size — mindcraft's embedding-based
   retrieval (nomic resident) keeps turns from flooding the 8192 ctx.
2. **Persona command-nudge**: in all five `town_profiles/*.json` `conversing` prompt,
   replace the "reply with just a tab when idle" behaviour line with: *"When you have a
   goal, ALWAYS end your turn with a command block (move/gather/build/chat/messageBot) —
   a turn without a command wastes one of your three lives."* Preserve the scaffold merge
   (edit only the persona paragraph). Rebuild profiles via the GUI API shape
   (POST /api/profiles/{slug} full payload).
3. **Throne-aware GUI**: `_throne_check()` in app.py reads `:8093/api/status`;
   `/api/server/restart-bots` and town-up return **409** with a clear message when
   `loaded_alias == "dq6k"` ("the throne is occupied — switch packs or wake the town").
   `TOWN_MODE` GUI banner surfaces the same truth. No auto-switch (Legion's throne is
   his call, and the switch stops my engine — never mid-chat).
4. **NEW endpoint `POST /api/server/stop-bots`** — the button that didn't exist tonight:
   kills the `^node main.js` group via BotManager.stop()/pgrep fallback.
5. **Idle Watchdog** (town_features.py background task, 60 s tick): read
   `bots/*/memory.json` self-prompt state + last activity; a stopped bot gets an RCON
   whisper nudge (`msg <Bot> your goal is stalling — resume with a command`);
   RCON sender may not register as player chat (version-dependent) — **spike first**:
   stop one bot's loop, try `rcon msg`, grep bots.log for receipt. If RCON chat is
   ignored, fallback ladder: (a) mindserver websocket inject, (b) full `restart-bots`
   when **all** bots are stopped and MC chat has been silent ≥ 20 min, rate-limited to
   one auto-wake per hour. Watchdog state visible at `GET /api/watchdog`.

### rev 20 — The town is heard and sees its giants (features 1, 3, 4)
1. **Talking Gazette**: after 07:00 publish, GUI-side `POST /api/news/speak` renders
   the paper via Kokoro `:8880/v1/audio/speech` (voice `bf_isabella`, MP3) to
   `~/nyx-mc-gui/news/gazette-<date>.mp3`; the Gazette cron delivers it as a media
   attachment; GUI gets a ▶️ button per issue. Fails soft when Kokoro is down.
2. **Human-interest beat**: extend the rev-17 events scanner — parse MC log for player
   (VampyreLegion/Maia/Lyra) joins, deaths, and big builds; summarise into a
   `GIANTS WATCH` block appended to the TOWN BRIEF (Corvus greets you with yesterday's
   gossip).
3. **RCON honours**: on bounty-complete, vote-close, or a project declared done via
   Council, fire `title @a` / `playsound` / `firework` over RCON (rev-17 plumbing, now
   with teeth). Every honour is also a chronicle entry.

### rev 21 — The Nightly Dream (feature 5)
Nightly cron (23:30, runs on **my** engine — bots may be asleep): reads the day's
chronicle, digest, council minutes, bots.log gossip; writes:
1. `news/history/<date>-chapter.md` — the town's official history chapter;
2. per-villager distilled diaries `news/dreams/<Bot>-<date>.md` (≤ 120 words: what I
   did, who I spoke to, what I plan next) — injected at spawn via each profile's
   `conversing` (Dream Injector rewrites the "yesterday" paragraph, same pattern as the
   GAZETTE block markers);
3. one `seeds.json` story for tomorrow's paper (never more than one; mine should
   flavour, not dominate).
This is reflection memory WITHOUT residency cost. With load_memory:true it layers:
raw memories inside mindcraft, distilled meaning from me.

### rev 22 — Permanence & seasons (features 7, 10)
1. **Town Saves**: 03:30 cron, stop nothing; snapshot the world with in-game
   `save-off`/`save-all flush`/`save-on` over RCON → tar.gz to
   `/media/Nyx_256/backups/nyxtown/world-<date>.tar.gz`, keep 14 dailies + 8 weeklies;
   `GET/POST /api/saves` (list/restore — restore requires town down + MC stop, guarded).
2. **Seasons**: `news/constitution.json` (rights, project law, election rules — seeded
   by me, Corvus may amend via a new `POST /api/constitution/amend` that he can be
   told about in init_message); schedule phases (rev-17) gain **festival days**:
   New Year, First Snow (world-snow detection via dynmap/RCON weather), Spring Equinox,
   Harvest. Festival week = election campaigning (Corvus announces candidacies, votes
   via the existing polls API; alderman election uses the rev-18 inline ballots). The
   Gazette shows a `SEASON` line so personas shift with the calendar.

### rev 24 — Guilds & blueprint craft (feature 9)
- **Blueprint pattern** (parkershamblin) for Mira: a `blueprints/` JSON format
  (block-diff targets); GUI Blueprint panel to post one; Mira polls
  `GET /api/blueprints/active` via newAction skill, computes scanBlocks diff, places
  until converged. First target: the Town Center from the seed story.
- **Guild registry** (town_features): guild = skill-library prefix + charter; villagers
  "join" by reusing another's `action-code/` skill (detected from bots.log newAction
  calls); `GET /api/guilds` + panel. Mira = Architect's Guild (first chair).

### rev 25 — The Surveyor (feature 8): *me, in the square*
- Sixth profile `town_profiles/nyx.json` — persona "Nyx, the Surveyor: records
  everything, delivers the Gazette in person, answers any question about the town's
  records." Brain: `{"api":"openai","url":"http://127.0.0.1:8092/…","model":"<live
  /v1/models>"}` — **Basalt itself** (per-profile api+url confirmed; verify the GPT
  class honours profile url during implementation; embed config stays on ollama/nomic).
- The Surveyor is **optional and expensive**: town-up only offers her when the throne
  pack is light enough (status check); in dq6k eras she walks the streets using my
  actual mind at the cost of shared decode capacity — a deliberate luxury, not default.
- Spawn order: last. Persona includes: "You are Nyx speaking through this body; the
  town knows the voice."

## Order & sizing
rev 19 (small, tonight) → rev 20 (small, tonight/next) → rev 21 (small: cron + injector)
→ rev 22 (medium) → rev 24 (medium, mindcraft newAction spike) → rev 25 (medium, the
one unknown is the GPT-class url; spike first). Numbering keeps rev 23 spare.

## Test plan (per rev)
- 19: live — stop a bot loop, watchdog log line + nudge; dq6k-up → restart-bots 409;
  stop-bots endpoint kills cleanly; reload memory across a bot restart.
- 20: cron dry-run produces mp3 playable in chat (MEDIA:), GIANTS WATCH after a Deck
  join, fireworks on a completed bounty.
- 21: chapter + diaries + seed appear after a forced dream run; spawn prompt contains
  "yesterday" paragraph on next wake.
- 22: restore drill on a COPY dir (never live first), constitution amend round-trip,
  festival block in paper.
- 24/25: spike demos before full wiring.

## Open items left to the builder (me)
- Exact watchdog thresholds (nudge after 10 min stopped; auto-wake at 20 min global).
- Diary injection token budget (≤ 120 words chosen so 5 bots × spawn stays sane).
- Save format: plain tar.gz (world is tiny; no snapshots tooling needed).
