# MindCraft house wiring (source of truth)

The bot engine itself is upstream [`kolbytn/mindcraft`](https://github.com/kolbytn/mindcraft)
(cloned at `~/mindcraft` on Nyx). Upstream gets no Legion commits — everything that makes a
vanilla clone into **Nyx Town** lives here. After a fresh clone, restore the town with:

```bash
git clone https://github.com/kolbytn/mindcraft.git ~/mindcraft
cd ~/mindcraft
cp <NyxTown>/mindcraft/settings.js ./settings.js
git apply <NyxTown>/mindcraft/mindserver-LAN-bind.patch
mkdir -p town_profiles && cp <NyxTown>/town/profiles/*.json town_profiles/
npm install
```

Then seat the town from the GUI (`POST :8091/api/server/restart-bots`) — it bakes the
fresh Gazette/town-brief into `settings.js init_message` and launches the six profiles.

## What each file is

- **`settings.js`** — the live town config as of 2026-12-30:
  - `host 127.0.0.1 / port 25565` (Paper MC server), `mindserver_port 8081` (LAN bot view)
  - `profiles`: the six town profiles from `town_profiles/` (andy.json retired)
  - `load_memory: true` — villagers wake with their memories
  - `init_message` (rev 2, 2026-12-29): role-goal spawn brief **plus the baked Gazette** —
    the GUI (`restart-bots`) rewrites this string every launch, so the copy committed here
    is the last launch's bake, not the canonical text; canonical gazette generation is in
    `gui/town_gazette.py`
  - `allow_insecure_coding: true` (rev 9, 2026-12-29): unlocks `newAction` so bots can
    author/reuse JS skills (Voyager skill-library pattern) — this is how the blueprint
    foreman and the treasury ledger work
  - `render_bot_view: true`
- **`mindserver-LAN-bind.patch`** — one line: MindServer binds
  `process.env.MINDSERVER_HOST || 'localhost'` so the Steam Decks (Lyra/Maia) can open the
  bot view at `:8081`. The GUI's town-mode launch sets `MINDSERVER_HOST=0.0.0.0`.

## Known noise, intentionally not kept

`package.json` in the live clone shows a diff that is only npm's dependency reordering
(`minecraft-data`, `canvas`, `gl` blocks) — no semantic change; do not "restore" it.

Runtime state that is NOT in git, on purpose: `bots.log`, `bots/*/memory.json`
(villager minds — live on disk, `.bak-pre-fresh`/`.bak-pre-worldswap` snapshots beside
them), and the worlds (snapshotted to `/media/Nyx_256/backups/nyxtown`).
