# NyxTown — Instructions

**How to run the game and the interface — rev 5 (2026-12-30)**

## What you need

- **Nyx** — the GB10 Blackwell workstation (128 GB unified, aarch64, DGX OS).
- **Java 21** — for the Paper server.
- **Node.js** — for mindcraft (the villager engine).
- **Ollama** — model serving.
- **Python 3** + the GUI requirements in `gui/requirements.txt` (`fastapi`,
  `uvicorn`, `httpx`, `pydantic`) — for the control GUI.
- A **Minecraft client** — the Steam Deck joins as a player.

## One-time setup

### 1. Ollama + models

```bash
ollama pull qwen4:latest
ollama pull gemma4:26b
ollama pull nomic-embed-text
```

Install the single drop-in `systemd/ollama/override.conf` into
`/etc/systemd/system/ollama.service.d/` — it is the complete tuning. If an older
copy left `bind-all.conf`, `keep-alive.conf`, or `slots.conf` behind, remove them
(override.conf already defines everything they did), then:

```bash
sudo systemctl daemon-reload && sudo systemctl restart ollama
```

`override.conf` sets `KEEP_ALIVE=-1` (models stay resident),
`MAX_LOADED_MODELS=3` (the two LLMs + the embedder resident together),
`NUM_PARALLEL=2` (two concurrent villager requests per model without blowing up
the KV cache), flash attention + `KV_CACHE_TYPE=q8_0` (halves KV memory),
`CONTEXT_LENGTH` (8192 in town mode / 32768 normal), and binds Ollama to
`0.0.0.0:11434`.

### 2. mindcraft (the villager engine)

```bash
cd ~ && git clone https://github.com/raitono/mindcraft-ce.git && cd mindcraft
npm install
```

Then copy our config in (profile paths in `settings.js` are relative to the
mindcraft dir, so this layout matters):

```bash
cp <repo>/town/settings.js      ~/mindcraft/settings.js
cp <repo>/town/profiles/*.json  ~/mindcraft/town_profiles/
cp <repo>/town/action-code/*.js ~/mindcraft/bots/Mira/action-code/   # rev 25 foreman skill
```

### 3. Paper server + Dynmap

Download **Paper 1.21.1** into `~/minecraft-town/server/paper.jar`, and the
**Dynmap CE** plugin (webbukkit/dynmap) into `server/plugins/`. Copy
`server/server.properties` and `server/whitelist.json` into
`~/minecraft-town/server/`. server.properties ships with RCON enabled
(loopback bind via `rcon.ip=127.0.0.1`); the GUI's RCON password lives in the
EnvironmentFile below — keep the two in sync.

### 4. Control GUI

```bash
mkdir -p ~/nyx-mc-gui/news ~/nyx-mc-gui/static
cp <repo>/gui/app.py          ~/nyx-mc-gui/app.py
cp <repo>/gui/town_features.py ~/nyx-mc-gui/town_features.py
cp <repo>/gui/town_gazette.py   ~/nyx-mc-gui/town_gazette.py    # rev 24 split
cp <repo>/gui/town_saves.py     ~/nyx-mc-gui/town_saves.py      # rev 24 split
cp <repo>/gui/town_watchdog.py  ~/nyx-mc-gui/town_watchdog.py   # rev 24 split
cp <repo>/gui/town_guilds.py    ~/nyx-mc-gui/town_guilds.py     # rev 25 guilds & blueprints
cp <repo>/gui/static/features.js ~/nyx-mc-gui/static/features.js
cp <repo>/gui/static/index.html  ~/nyx-mc-gui/static/index.html   # rev 23c split: app.py reads it at import
cp <repo>/gui/requirements.txt ~/nyx-mc-gui/
cp <repo>/gui/news/seeds.json ~/nyx-mc-gui/news/
pip install -r <repo>/gui/requirements.txt --break-system-packages
```

### 5. systemd units

Copy `systemd/mc-town-server.service` and `systemd/nyx-mc-gui.service` into
`/etc/systemd/system/` (they reference `/home/legion` paths — adjust if your
home differs). The GUI unit reads an optional
`EnvironmentFile=~/.nyx-studios/secrets/mc-town-rcon.env` (rev 17 — holds
`MC_RCON_PASSWORD` + `DYNMAP_USE_RCON`; create it on a fresh box — it is not
in git), then:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now mc-town-server nyx-mc-gui
```

### 6. Firewall (LAN only)

```bash
sudo ufw allow from 192.168.1.0/24 to any port 25565  # Minecraft
sudo ufw allow from 192.168.1.0/24 to any port 8091   # GUI
sudo ufw allow from 192.168.1.0/24 to any port 8081   # mindserver
sudo ufw allow from 192.168.1.0/24 to any port 8123   # Dynmap
```

RCON (25575) is deliberately **not** allowed through — the town's RCON client
talks to Paper over loopback only.

### 7. Morning Gazette cron

A daily **07:00 EST** job refreshes the Gazette (BBC headlines + seeds),
publishes it to the town, reseats the villagers, and reports what Corvus
proposed. (Hermes cron: *"Nyx Town Gazette — morning paper"*.)

## Playing the game

Point any Minecraft client at **192.168.1.236:25565** (offline mode — no login).
The Steam Deck is the usual client; the account is `VampyreLegion`. You'll spawn
at the town hub. The villagers work on their own — talk to them, watch the
council, and seed the Gazette.

## The interface

- **Control GUI** — http://192.168.1.236:8091
  - *Town Watch*: live villager status (persona, model, latest thought).
  - *Council Minutes*: the alderman's announcements, the town's replies, and
    parsed action items.
  - *Gazette*: today's paper + seed your own story.
  - *Town Mode*: toggle to free memory for the game.
- **Dynmap** — http://192.168.1.236:8123 (overhead world map).
- **mindserver** — http://192.168.1.236:8081 (bot-view interface).

## Town Mode

While the game is the priority, flip **Town Mode** in the GUI. It stops the
standby services (ComfyUI, musicgen, the Docker apps) and drops the Ollama
context window to **8192** so `qwen4` + `gemma4:26b` + `nomic` all stay resident
without evicting each other. Flipping it off restores the standbys and the full
**32768** window for normal (singing / Basalt) use.

## Keeping the models resident

`OLLAMA_KEEP_ALIVE=-1` holds every loaded model in memory indefinitely. If you
ever see a villager stall with *"No response data"*, it prompted while Ollama
was mid-restart — restart the bots from the GUI and they'll re-seat cleanly
against the stable engine.