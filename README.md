# NyxTown

**An autonomous LLM village on Minecraft — rev 2 (2026-12-30)**

Nyx Town is a Minecraft world (Paper 1.21.1) inhabited by five LLM villagers who
think, talk, build, govern, and read the news on their own. It runs on **Nyx**,
the Nyx Studios GB10 Blackwell workstation (128 GB unified memory, aarch64,
DGX OS). The villagers are *originators*, not reactors: they hold free will,
convene a town council, seed projects from a daily newspaper, and carry goals
across sessions.

This repo is everything we built **around** Minecraft — the control GUI, the
villager personas, the game config, the newspaper, the systemd units, and the
Ollama tuning. The Minecraft server software itself (Paper) and the downloaded
plugins (Dynmap) are *not* vendored here; see `INSTRUCTIONS.md` to fetch them.

## The villagers

| Villager | Role | Brain |
|----------|------|-------|
| **Elena** | Gardener — plants crops, stockpiles food | `qwen4:latest` |
| **Mira** | Builder / architect — scouts sites, raises structures | `qwen4:latest` |
| **Rowan** | Lumberjack / miner — chops wood, mines, hauls materials | `qwen4:latest` |
| **Julian** | Scout / explorer — maps biomes, trades, chats | `qwen4:latest` |
| **Corvus** | **Alderman** (mayor) & town crier — convenes council, reads the Gazette, proposes & assigns projects | `gemma4:26b` |

Every persona carries a **free-will clause**: *"You are a mind, not a tool. You
may agree, disagree, propose, refine, or refuse… goals belong to you."*

## The brains

- **qwen4:latest** (56.4B dense, Q4_K_M) — the four workers, via Ollama.
- **gemma4:26b** (26B) — Corvus, via Ollama. A warm-voice socialite brain; the
  smaller 26b keeps the town's memory footprint light (~1.4 GB resident).
- **nomic-embed-text** — retrieval / embeddings for the few-shot example system.

All three stay **resident** (`OLLAMA_KEEP_ALIVE=-1`) so the town never waits on
a cold model. In town mode the context window drops to **8192** so all three fit
in unified memory at once (no eviction cycle); normal use restores **32768**.

> Nyx's *own* assistant (Hermes) runs on a separate engine — Basalt's
> `qwen4-35B-A3B-Uncensored` at :8092. That is **not** part of the town; the
> town's four workers use Ollama's `qwen4:latest`. Two qwen4s, two engines.

## Features

- **The Nyx Gazette** — a daily newspaper pulled from BBC World / Technology /
  Science RSS feeds, plus a user-seeded stories section. Delivered to every
  villager at spawn; Corvus reads the headlines at council and any headline can
  become a villager's own project.
- **Town council** — Corvus convenes continuously (self-prompting loop) plus a
  formal 07:00 EST morning session. He announces the Gazette, proposes ONE
  project, and assigns it (Mira builds, Rowan hauls, Elena feeds, Julian scouts).
- **Council Minutes** — the GUI aggregates the alderman's announcements, the
  town's replies, parsed action-item assignments, and standing orders (each
  villager's current goal) into one panel, and snapshots them to `council.md`.
- **Town Watch** — live villager status (persona, model, latest thought).
- **Control GUI** (:8091) — persona & model control, Gazette seeding, Town Mode
  toggle, bot restart.
- **Dynmap** (:8123) — overhead web map of the whole world; **embedded as the Town Map panel in the control GUI** (rev 12), so you can watch the village and every villager's marker without leaving the interface.
- **Town Mode** — one toggle that frees memory for the game: stops the standby
  services (ComfyUI, musicgen, the Docker apps) and shrinks the Ollama context
  window so the town's models stay resident.

## Ports

| Service | Port |
|---------|------|
| Minecraft (Paper) | 25565 |
| Control GUI | 8091 |
| mindserver (bot view) | 8081 |
| Dynmap (overhead map) | 8123 |
| Ollama | 11434 |

## Repo layout

```
gui/app.py                  # the control GUI (FastAPI, rev 12)
gui/news/seeds.json         # user-seeded Gazette stories
town/settings.js            # mindcraft game config (profiles, init_message, Gazette)
town/profiles/*.json        # the five villager personas
server/server.properties    # Paper 1.21.1 server config
systemd/*.service           # mc-town-server + nyx-mc-gui units
systemd/ollama/*.conf       # Ollama drop-ins (keep-alive, context, slots, bind)
```

No passwords or keys are hardcoded anywhere — the server runs in offline mode
and every service speaks to localhost.