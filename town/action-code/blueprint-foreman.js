(async (bot) => {

    // rev 25: the foreman's polling loop — ask the town what needs building.
    // Mirrors the blueprint pattern (parkershamblin): poll the active list,
    // scan the site, compute the diff, and place until the build converges.
    const res = await fetch("http://127.0.0.1:8091/api/blueprints/active");
    // rev 26b: check res.ok BEFORE res.json() — a 500 body is not the list.
    if (!res.ok) return `The Gazette board is unreachable (${res.status}) — try again next tick.`;
    const data = await res.json();
    const list = data.blueprints || [];
    if (!list.length) return "No active blueprints — the town is at leisure.";

    const bp = list[0];
    const mats = Object.entries(bp.blocks || {})
        .map(([k, v]) => `${k} x${v}`).join(", ");
    // rev 26b: guard bp.target — a blueprint posted without coords has none.
    const t = bp.target || {};
    // rev 26b: the log ran AFTER the return — unreachable. It logs now.
    log(bot, 'Blueprint foreman: poll complete.');
    return `ACTIVE BLUEPRINT: ${bp.name} — target (${t.x ?? "?"}, ${t.y ?? "?"}, ${t.z ?? "?"}); ` +
        `materials: ${mats}. Scan the site, report the diff against the target, and begin placing.`;

})