(async (bot) => {

    // rev 27: the CLOSED-LOOP foreman — scan the site, POST the diff, and
    // tell Mira what is left. The report endpoint moves the progress bar
    // with the site and rings the completion honours itself when the diff
    // hits zero; the GUI only ever needed a manual status flip.
    const res = await fetch("http://127.0.0.1:8091/api/blueprints/active");
    if (!res.ok) return `The Gazette board is unreachable (${res.status}) — try again next tick.`;
    const data = await res.json();
    const list = data.blueprints || [];
    if (!list.length) return "No active blueprints — the town is at leisure.";

    const bp = list[0];
    const t = bp.target || {};
    const tx = t.x ?? 0, ty = t.y ?? 64, tz = t.z ?? 0;
    const required = bp.blocks || {};
    const mats = Object.keys(required);

    // Navigate to the site — only loaded chunks can be read (rev 27).
    try {
        const { goals } = require('mineflayer-pathfinder');
        bot.pathfinder.setGoal(new goals.GoalNear(tx, ty, tz, 6));
    } catch (e) { /* no pathfinder — scan whatever is loaded */ }

    // Wait up to 30s for arrival.
    for (let i = 0; i < 30; i++) {
        const p = bot.entity.position;
        if (Math.abs(p.x - tx) < 10 && Math.abs(p.z - tz) < 10 && Math.abs(p.y - ty) < 12) break;
        await new Promise((r) => setTimeout(r, 1000));
    }

    // Count the required materials in the site box (target ±8, y-2..y+12).
    const { Vec3 } = require('vec3');
    const placed = {};
    for (const m of mats) placed[m] = 0;
    const R = 8, H = 12;
    for (let x = tx - R; x <= tx + R; x++)
        for (let z = tz - R; z <= tz + R; z++)
            for (let y = ty - 2; y <= ty + H; y++) {
                const b = bot.blockAt(Vec3(x, y, z));
                if (b && placed[b.name] !== undefined) placed[b.name]++;
            }
    const remaining = {};
    for (const m of mats) remaining[m] = Math.max(0, (required[m] || 0) - placed[m]);
    const left = Object.values(remaining).reduce((a, b) => a + b, 0);

    // Post the diff — the endpoint owns the progress bar and the honours.
    const rep = await fetch(`http://127.0.0.1:8091/api/blueprints/${encodeURIComponent(bp.id)}/report`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reporter: bot.username || "foreman", remaining }),
    });
    const repData = rep.ok ? await rep.json() : {};
    log(bot, `Blueprint foreman: ${bp.name} — ${left} blocks left, progress ${repData.progress ?? bp.progress}%.`);

    if (repData.status === "done") return `${bp.name} is COMPLETE — the honours ring. Tell the town.`;
    const detail = mats.filter((m) => remaining[m] > 0).map((m) => `${m} x${remaining[m]}`).join(", ");
    return `ACTIVE BLUEPRINT: ${bp.name} — ${left} blocks left (${detail}). Gather what is short, then place at (${tx}, ${ty}, ${tz}).`;

})