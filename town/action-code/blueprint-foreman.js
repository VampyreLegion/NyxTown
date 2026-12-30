(async (bot) => {

    // rev 25: the foreman's polling loop — ask the town what needs building.
    // Mirrors the blueprint pattern (parkershamblin): poll the active list,
    // scan the site, compute the diff, and place until the build converges.
    const res = await fetch("http://127.0.0.1:8091/api/blueprints/active");
    const data = await res.json();
    const list = data.blueprints || [];
    if (!list.length) return "No active blueprints — the town is at leisure.";

    const bp = list[0];
    const mats = Object.entries(bp.blocks || {})
        .map(([k, v]) => `${k} x${v}`).join(", ");
    return `ACTIVE BLUEPRINT: ${bp.name} — target (${bp.target.x}, ${bp.target.y}, ${bp.target.z}); ` +
        `materials: ${mats}. Scan the site, report the diff against the target, and begin placing.`;

log(bot, 'Blueprint foreman: poll complete.');

})