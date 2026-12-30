const settings = {
    "minecraft_version": "auto", // or specific version like "1.21.6"
    "host": "127.0.0.1", // or "localhost", "your.ip.address.here"
    "port": 25565, // set to -1 to automatically scan for open ports
    "auth": "offline", // or "microsoft"

    // the mindserver manages all agents and hosts the UI
    "mindserver_port": 8081,
    
    "base_profile": "assistant", // survival, assistant, creative, or god_mode
    "profiles": [
        "./town_profiles/corvus.json",
        "./town_profiles/elena.json",
        "./town_profiles/julian.json",
        "./town_profiles/mira.json",
        "./town_profiles/rowan.json",
    ],

    "load_memory": false, // load memory from previous session
    // rev 2 (2026-12-29): role goals on spawn (was: hello-world only) — bots were
    // standing still because mindcraft bots act only on messages/goals; the goal
    // command starts a perpetual self-prompting loop. Also dropped stale ./andy.json.
    "init_message": "Respond with hello world and your name. Then IMMEDIATELY set your goal with the goal command for a perpetual task matching your role: Elena tends gardens, plants crops, and stockpiles food; Rowan chops wood, mines stone and coal, and hauls materials to the town stockpile; Mira scouts a building site and builds a structure for the town (walls, a house, or a workshop); Julian explores nearby biomes, reports what he finds, and trades or chats with other bots and players; Corvus is the ALDERMAN (mayor) and town crier — he opens the town council: announce the Gazette headlines, ask which should inspire a project, propose ONE project and assign it (Mira builds, Rowan hauls materials, Elena feeds the town, Julian scouts and tells), officiate weddings, and when a project completes declare it done and propose the next. When your goal completes, set a new goal that fits your role and continue working forever. <<<GAZETTE — The Nyx Gazette, 2026-12-29>>> THE GAZETTE today: US defends attack on Cuba after fierce criticism from China and Russia at emergency UN meeting; Cubans tell of anxiety and fears over what could follow US strikes; Democrats push war powers measure after Trump's strikes on Cuba; One dead and five injured after California Sikh temple shooting; VR glasses, new Xbox and 116-inch TVs - five gadgets to look out for in 2027; Singapore becomes first country to charge Megaspeed in Nvidia chip scandal. SEEDED STORIES: The Nyx Gazette is founded. Alderman Corvus reads the world's news at the town council, and every headline is a seed for a block.. Corvus — read these at the town council, ask which headline should inspire a project, propose ONE project and assign it. Everyone — a headline may become your own goal if it excites you. END GAZETTE>>>>>>",
    "only_chat_with": [], // users that the bots listen to and send general messages to. if empty it will chat publicly

    "speak": false,
    // allows all bots to speak through text-to-speech. 
    // specify speech model inside each profile with format: {provider}/{model}/{voice}.
    // if set to "system" it will use basic system text-to-speech. 
    // Works on windows and mac, but linux requires you to install the espeak package through your package manager eg: `apt install espeak` `pacman -S espeak`.

    "chat_ingame": true, // bot responses are shown in minecraft chat
    "language": "en", // translate to/from this language. Supports these language names: https://cloud.google.com/translate/docs/languages
    "max_ingame_chat_chars": 1000, // max number of characters allowed in a single in-game chat message (avoids being kicked for spam)
    "render_bot_view": true, // show what each bot sees on the mindserver page

    "allow_insecure_coding": true, // rev 9 (2026-12-29): unlocked for the town — newAction lets bots write/reuse JS skills (the Voyager skill-library pattern). enable at own risk
    "allow_vision": true, // allows vision model to interpret screenshots as inputs
    "blocked_actions" : [], // commands to disable and remove from docs. Ex: ["!setMode"]
    "code_timeout_mins": -1, // minutes code is allowed to run. -1 for no timeout
    "relevant_docs_count": 5, // number of relevant code function docs to select for prompting. -1 for all

    "max_messages": 30, // max number of messages to keep in context
    "max_memory_chars": 4000, // length the agent is asked to keep its memory summary under. it is cut off at 1.5 times this
    "num_examples": 2, // number of examples to give to the model
    "max_commands": -1, // max number of commands that can be used in consecutive responses. -1 for no limit
    "show_command_syntax": "full", // "full", "shortened", or "none"
    "narrate_behavior": true, // chat simple automatic actions ('Picking up item!')

    "listen_cooldown": 1000, // ms to wait after a player's message before answering, so messages sent in a row are answered together. 0 to answer each at once
    "bot_view_distance": 8, // chunks around a bot that it asks the server for (the server's view-distance caps it). 0 for mineflayer's default, 12
    "spawn_timeout": 30, // num seconds allowed for the bot to spawn before throwing error. Increase when spawning takes a while.
    "block_place_delay": 0, // delay between placing blocks (ms) if using newAction. helps avoid bot being kicked by anti-cheat mechanisms on servers.
  
    "log_all_prompts": false, // log ALL prompts to file
};

export default settings;
