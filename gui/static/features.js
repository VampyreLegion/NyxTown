/* NyxTown Extended Features UI — drop-in vanilla JS panel (XSS-safe).
   Rev 18: inline claim + ballot controls (bounties/culture tabs self-contained).
   Rev 23: Saves & Law tab (snapshots, restores with confirmation, constitution
   amendment); world-save UI for the rev 22 backend. */
(() => {
  const safeEsc = (s) =>
    String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeHref = (u) => {
    const s = String(u ?? "");
    return /^https?:\/\//i.test(s) ? s : "";
  };
  const api = async (url, opts) => {
    const r = await fetch(url, opts);
    if (!r.ok) throw new Error((await r.text()) || r.statusText);
    return r.json();
  };
  const postJson = (url, body) =>
    api(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });

  function mount() {
    const main = document.querySelector("main");
    if (!main || document.getElementById("townFeaturesCard")) return;
    const sec = document.createElement("section");
    sec.id = "townFeaturesCard";
    sec.className = "card span-all";
    sec.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;flex-wrap:wrap;gap:8px;">
        <h3 style="margin:0;font-size:15px;">🏛 Town Operations — Treasury, Bounties, Culture &amp; Mayor's Desk</h3>
        <div style="display:flex;gap:6px;flex-wrap:wrap;" id="featTabs">
          <button data-tab="mayor">Mayor</button>
          <button data-tab="mail">Mailbox</button>
          <button data-tab="treasury">Treasury</button>
          <button data-tab="bounties">Bounties</button>
          <button data-tab="culture">Culture &amp; Votes</button>
          <button data-tab="landmarks">Landmarks</button>
          <button data-tab="skills">Skills &amp; Events</button>
          <button data-tab="saves">Saves &amp; Law</button>
          <button data-tab="guilds">Guilds</button>
        </div>
      </div>
      <div id="featBody" class="gossip-feed" style="max-height:none;"></div>
      <div id="featToast" class="toast" style="margin-top:8px;"></div>
    `;
    main.insertBefore(sec, main.querySelector(".logs-wrap") || null);

    let tab = "mayor";
    const toast = (m) => {
      const el = document.getElementById("featToast");
      el.textContent = m;
      setTimeout(() => { if (el.textContent === m) el.textContent = ""; }, 4000);
    };

    const render = async () => {
      const body = document.getElementById("featBody");
      try {
        if (tab === "mail") {
          // rev 29: the mailbox & petition queue — letters reach the town.
          const m = await api("/api/mail");
          const whoOpts = (m.villagers || []).map((v) => `<option value="${safeEsc(v)}">${safeEsc(v)}</option>`).join("");
          body.innerHTML = `
            <div class="g" style="margin-bottom:8px;"><b>MAILBOX</b> — letters and petitions for any villager or the Council. Unread mail rides into the next TOWN BRIEF; a villager's reply lands here, in the chronicle, and (by default) as an in-game whisper.</div>
            <div class="row-2">
              <div class="field"><label>From</label><input id="mlFrom" value="VampyreLegion" /></div>
              <div class="field"><label>To</label><input id="mlTo" placeholder="Corvus / Council" /></div>
            </div>
            <div class="row-2">
              <div class="field"><label>Kind</label><select id="mlKind"><option value="note">note</option><option value="petition">petition</option><option value="question">question</option></select></div>
              <div class="field"><label>Letter</label><input id="mlBody" placeholder="Please light the lantern path to the east river…" /></div>
            </div>
            <div class="actions"><button class="primary" data-act="mailPost">Post Letter</button>
              <span class="pill ${m.unread ? "ok" : ""}">${m.unread} unread</span></div>
            <div class="feed-label" style="margin-top:10px;">Letters (newest first)</div>
            ${(m.mail || []).map((x) => `
              <div class="g" style="${x.answered ? "opacity:.7;" : "border:1px solid #334155;border-radius:8px;padding:6px;"}">
                <span class="from">${safeEsc(x.from)}</span> → ${safeEsc(x.to)} <span style="opacity:.7">[${safeEsc(x.kind)}] ${safeEsc((x.created_at || "").slice(0, 10))}</span><br>
                ${safeEsc(x.body)}
                ${x.answered
                  ? `<br><span style="opacity:.85">↩ ${safeEsc(x.reply || "(no text)")} — ${safeEsc(x.replied_at || "")}</span>`
                  : `<div style="margin-top:6px;display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
                       <select class="mlAnswerer" aria-label="Answering villager" style="padding:2px 4px;font-size:11px;">${whoOpts}</select>
                       <input class="mlReply" placeholder="reply…" style="flex:1;min-width:140px;font-size:11px;padding:2px 6px;" />
                       <button data-act="mailAnswer" data-id="${safeEsc(x.id)}" style="padding:2px 8px;font-size:11px;">Answer</button>
                     </div>`}
              </div>`).join("") || '<div class="g">The box is empty — the town is waiting for a letter.</div>'}
          `;
        } else if (tab === "mayor") {
          const [sched, digs] = await Promise.all([api("/api/schedule"), api("/api/digests")]);
          body.innerHTML = `
            <div class="watch-meta">Schedule phase: <strong>${safeEsc(sched.current_phase.name)}</strong> — ${safeEsc(sched.current_phase.cue)}</div>
            <div class="row-2">
              <div class="field"><label>Message / Decree</label><input id="fmMsg" placeholder="Build a lantern path to the east river" /></div>
              <div class="field"><label>Whisper Recipient (for Whisper only)</label><input id="fmWho" placeholder="Corvus" /></div>
            </div>
            <div class="actions">
              <button class="primary" data-act="announce">Announce in game</button>
              <button data-act="whisper">Whisper</button>
              <button data-act="decree">Post Town Decree</button>
              <button data-act="digest">Snapshot Daily Digest</button>
            </div>
            <div class="feed-label" style="margin-top:10px;">Archived digests</div>
            <div>${(digs.digests || []).map((f) => `<span class="chip">${safeEsc(f)}</span>`).join("") || "none yet"}</div>
          `;
        } else if (tab === "treasury") {
          const t = await api("/api/treasury");
          const stockRows = Object.entries(t.stock || {}).map(([k, v]) => `<span class="chip">${safeEsc(k)}: ${safeEsc(v)}</span>`).join("");
          body.innerHTML = `
            <div class="chips">${stockRows || '<span class="chip">no stock recorded</span>'}</div>
            <div class="watch-meta">Shortages: ${safeEsc((t.shortages || []).join(", ") || "none")}</div>
            <div class="row-2">
              <div class="field"><label>Item</label><input id="trItem" placeholder="bread" /></div>
              <div class="field"><label>Delta (+/-)</label><input id="trDelta" type="number" value="8" /></div>
            </div>
            <div class="row-2">
              <div class="field"><label>Actor</label><input id="trActor" value="Rowan" /></div>
              <div class="field"><label>Note</label><input id="trNote" placeholder="restock" /></div>
            </div>
            <button class="primary" data-act="tx">Record Entry</button>
            <div class="feed-label" style="margin-top:10px;">Recent ledger</div>
            ${(t.ledger || []).slice(0, 8).map((l) => `<div class="g">${safeEsc(l.actor)}: ${l.delta >= 0 ? "+" : ""}${safeEsc(l.delta)} ${safeEsc(l.item)} (total ${safeEsc(l.total)})</div>`).join("")}
          `;
        } else if (tab === "bounties") {
          const b = await api("/api/bounties");
          const board = Object.entries(b.scoreboard || {}).map(([k, v]) => `<span class="chip">${safeEsc(k)}: ${safeEsc(v)} done</span>`).join("");
          body.innerHTML = `
            <div class="chips">${board || '<span class="chip">no completions yet</span>'}</div>
            <div class="row-2">
              <div class="field"><label>Bounty Title</label><input id="bnTitle" placeholder="Bridge across east river" /></div>
              <div class="field"><label>Reward</label><input id="bnReward" placeholder="12 iron" /></div>
            </div>
            <button class="primary" data-act="bountyAdd">Post Bounty</button>
            <div style="margin-top:10px;">
              ${(b.bounties || []).map((x) => `
                <div class="g">
                  <span class="from">${safeEsc(x.title)}</span> [${safeEsc(x.status)}] (${safeEsc(x.reward || "honor")})
                  ${x.status === "open" ? `<input class="bnClaimer" placeholder="claimer" aria-label="Claiming villager" style="width:84px;font-size:11px;padding:2px 6px;margin-left:6px;" /> <button data-act="bountyClaim" data-id="${safeEsc(x.id)}" style="padding:2px 8px;font-size:11px;">Claim</button>` : ""}
                  ${x.status !== "done" ? `<button data-act="bountyDone" data-id="${safeEsc(x.id)}" style="margin-left:6px;padding:2px 8px;font-size:11px;">Complete</button>` : ""}
                </div>`).join("") || '<div class="g">No bounties yet.</div>'}
            </div>
          `;
        } else if (tab === "culture") {
          const [rel, chr, vt] = await Promise.all([api("/api/relationships"), api("/api/chronicle"), api("/api/council/votes")]);
          body.innerHTML = `
            <div class="actions" style="margin-bottom:8px;">
              <span class="pill ok">Alderman: ${safeEsc(vt.alderman)}</span>
              <button data-act="relSync">Sync Relationships</button>
              <button data-act="election">Start Alderman Election</button>
            </div>
            <div class="feed-label">Relationships</div>
            <div class="chips">${(rel.edges || []).map((e) => `<span class="chip">${safeEsc(e.a)} ↔ ${safeEsc(e.b)}: ${safeEsc(e.mood)} (${safeEsc(e.score)})</span>`).join("") || '<span class="chip">sync to analyze gossip</span>'}</div>
            <div class="feed-label" style="margin-top:10px;">Affinity — the warmth each villager carries</div>
            <div class="gossip-feed">${Object.entries(rel.affinity || {}).map(([name, a]) => `
              <div class="g" style="${a.strongest ? "" : "opacity:.6;"}">
                <b>${safeEsc(name)}</b> — ${a.bonds.length ? `avg ${safeEsc(a.average)} (${safeEsc(a.mood)})` : "no bonds yet"}
                ${a.strongest ? ` · closest: ${safeEsc(a.strongest.with)} (${safeEsc(a.strongest.score)})` : ""}
                ${a.weakest && a.weakest.with !== a.strongest.with ? ` · coolest: ${safeEsc(a.weakest.with)} (${safeEsc(a.weakest.score)})` : ""}
              </div>`).join("") || '<div class="g">Sync relationships to measure the town\'s inner life.</div>'}</div>
            <div class="row-2" style="margin-top:6px;">
              <div class="field"><label>Record a contact</label>
                <select id="afA" style="margin-bottom:4px;">${(rel.affinity ? Object.keys(rel.affinity) : []).map((n) => `<option>${safeEsc(n)}</option>`).join("")}</select>
                <select id="afB">${(rel.affinity ? Object.keys(rel.affinity) : []).map((n, i) => `<option${i === 1 ? " selected" : ""}>${safeEsc(n)}</option>`).join("")}</select>
              </div>
              <div class="field"><label>Warmth (−20…20)</label><input id="afDelta" type="number" min="-20" max="20" value="5" />
                <input id="afNote" placeholder="a shared build, a gift…" style="margin-top:4px;" /></div>
            </div>
            <div class="actions"><button data-act="afBump">Record Contact</button></div>
            <div class="feed-label">Council Polls</div>
            ${(vt.polls || []).slice(0, 4).map((p) => `<div class="g"><span class="from">${safeEsc(p.topic)}</span> [${safeEsc(p.status)}] ${safeEsc(JSON.stringify(p.tally))} ${p.status === "open" ? `<input class="blVoter" placeholder="voter" aria-label="Voter" style="width:72px;font-size:11px;padding:2px 6px;margin-left:6px;" /> <select class="blChoice" aria-label="Choice" style="font-size:11px;padding:2px 4px;">${(p.options || []).map((o) => `<option value="${safeEsc(o)}">${safeEsc(o)}</option>`).join("")}</select> <button data-act="pollBallot" data-id="${safeEsc(p.id)}" style="padding:2px 8px;font-size:11px;">Ballot</button> <button data-act="pollClose" data-id="${safeEsc(p.id)}" style="padding:2px 8px;font-size:11px;">Close</button>` : ""}</div>`).join("") || '<div class="g">No polls yet.</div>'}
            <div class="feed-label">Chronicle</div>
            ${(chr.entries || []).slice(0, 6).map((c) => `<div class="g"><span class="from">${safeEsc(c.title)}</span> (${safeEsc(c.date)}): ${safeEsc(c.body)} <button data-act="bookExport" data-id="${safeEsc(c.id)}" style="padding:2px 8px;font-size:11px;">Book cmd</button></div>`).join("") || '<div class="g">No chronicle entries yet.</div>'}
          `;
        } else if (tab === "landmarks") {
          const lm = await api("/api/landmarks");
          const dynBase = `http://${location.hostname}:${lm.dynmap_port || 8123}/`;
          body.innerHTML = `
            <div class="row-2">
              <div class="field"><label>Landmark Name</label><input id="lmName" placeholder="Grand Viewing Hall" /></div>
              <div class="field"><label>Coords (x,y,z)</label><input id="lmCoords" placeholder="12,68,-24" /></div>
            </div>
            <button class="primary" data-act="lmAdd">Add Landmark</button>
            <div style="margin-top:10px;">
              ${(lm.landmarks || []).map((x) => {
                const href = safeHref(dynBase + x.dynmap_query);
                const link = href ? `<a href="${safeEsc(href)}" target="_blank" rel="noopener noreferrer">Map ↗</a>` : "";
                return `<div class="g"><span class="from">${safeEsc(x.name)}</span> (${safeEsc(x.x)}, ${safeEsc(x.y)}, ${safeEsc(x.z)}) ${link} <button data-act="lmDel" data-id="${safeEsc(x.id)}" style="margin-left:6px;padding:2px 8px;font-size:11px;">Remove</button></div>`;
              }).join("") || '<div class="g">No landmarks yet.</div>'}
            </div>
          `;
        } else if (tab === "skills") {
          const [sk, ev] = await Promise.all([api("/api/skills"), api("/api/events")]);
          body.innerHTML = `
            <div class="actions" style="margin-bottom:8px;">
              <button data-act="evScan">Scan MC Log for Breaking News</button>
            </div>
            <div class="feed-label">Breaking Local News</div>
            ${(ev.events || []).slice(0, 8).map((e) => `<div class="g">[${safeEsc(e.time)}] <span class="from">${safeEsc(e.kind)}</span>: ${safeEsc(e.summary)}</div>`).join("") || '<div class="g">Quiet so far.</div>'}
            <div class="feed-label" style="margin-top:10px;">Shared Skill Library (newAction)</div>
            ${(sk.skills || []).map((s) => `<div class="g"><span class="from">${safeEsc(s.bot)}/${safeEsc(s.name)}</span> [${s.enabled ? "enabled" : "disabled"}] <button data-act="skillToggle" data-bot="${safeEsc(s.bot)}" data-file="${safeEsc(s.filename)}" data-enable="${!s.enabled}" style="padding:2px 8px;font-size:11px;">${s.enabled ? "Disable" : "Enable"}</button></div>`).join("") || '<div class="g">No saved JS skills found yet.</div>'}
          `;
        } else if (tab === "saves") {
          const [sv, con] = await Promise.all([api("/api/saves"), api("/api/constitution")]);
          body.innerHTML = `
            <div class="actions" style="margin-bottom:8px;">
              <button data-act="snapshot">Snapshot the world now</button>
            </div>
            <div class="feed-label">World Saves (cold storage)</div>
            ${(sv.saves || []).map((s) => `<div class="g"><span class="from">${safeEsc(s.date || s.name)}</span> ${(s.bytes / 1048576).toFixed(1)} MB <button data-act="restore" data-file="${safeEsc(s.name)}" style="padding:2px 8px;font-size:11px;">Restore</button></div>`).join("") || '<div class="g">No saves yet.</div>'}
            <div class="feed-label" style="margin-top:10px;">${safeEsc(con.title || "Constitution")}</div>
            ${(con.articles || []).map((a, i) => `<div class="g">${i + 1}. ${safeEsc(a)}</div>`).join("")}
            <div class="row-2" style="margin-top:8px;">
              <div class="field"><label>Amend / append an article</label><input id="slText" placeholder="A lantern is lit for every villager who finishes a bounty" /></div>
              <div class="field"><label>By (alderman)</label><input id="slBy" value="Corvus" /></div>
            </div>
            <div class="actions"><button class="primary" data-act="amend">Amend the Constitution</button></div>
          `;
        } else if (tab === "guilds") {
          // rev 25: guilds & blueprints — the culture layer.
          // rev 30: + the Wanted Board — the economy feeds the builds.
          const [d, bps, wb] = await Promise.all([api("/api/guilds"), api("/api/blueprints"), api("/api/wanted")]);
          const guildOpts = d.guilds.map((g) => `<option value="${safeEsc(g.id)}">${safeEsc(g.name)}</option>`).join("");
          body.innerHTML = `
            <div class="g" style="margin-bottom:8px;"><b>GUILDS</b> — charter, chair, and who builds with whom. Membership grows by craft: a villager whose newAction work matches a guild's domain is detected as an apprentice.</div>
            ${d.guilds.map((g) => `
              <div class="g" style="border:1px solid #334155;border-radius:8px;padding:8px;margin-bottom:8px;">
                <b>${safeEsc(g.name)}</b> — chair ${safeEsc(g.chair || "?")} · founded ${safeEsc(g.founded || "?")}<br>
                members: ${safeEsc((g.members_all || []).join(", ") || "—")}
                ${(g.members_detected || []).length ? ` · <span style="opacity:.75">detected: ${safeEsc(g.members_detected.join(", "))}</span>` : ""}<br>
                <span style="opacity:.85;">${safeEsc(g.charter || "")}</span>
              </div>`).join("")}
            <div class="g" style="opacity:.75;margin-bottom:8px;">Skill libraries: ${Object.entries(d.skill_libraries || {}).map(([k, v]) => `${safeEsc(k)} ×${v}`).join(", ") || "none yet"}</div>
            <div class="row-2">
              <div class="field"><label>Found a guild</label><input id="glName" placeholder="The Cartographers' Guild" /><input id="glChair" value="Corvus" placeholder="chair" style="margin-top:4px;" /></div>
              <div class="field"><label>Charter</label><input id="glCharter" placeholder="What the guild stands for" /></div>
            </div>
            <div class="actions">
              <button class="primary" data-act="guildFound">Found the Guild</button>
              <select id="glJoinWho" style="padding:4px 6px;">${guildOpts}</select>
              <input id="glJoinV" placeholder="villager" value="Rowan" style="width:110px;" />
              <button data-act="guildJoin">Join</button>
            </div>
            <div class="feed-label" style="margin-top:12px;">BLUEPRINTS — block-diff targets; Mira polls /api/blueprints/active and builds until converged.</div>
            ${bps.blueprints.map((b) => `
              <div class="g" style="border:1px solid #334155;border-radius:8px;padding:8px;margin-bottom:8px;">
                <b>${safeEsc(b.name)}</b> · ${safeEsc(b.status)} · progress ${b.progress || 0}% · by ${safeEsc(b.author || "?")}${(b.assigned || []).length ? ` · crew: ${safeEsc(b.assigned.join(", "))}` : ""}<br>
                <span style="opacity:.75">target ${b.target.x},${b.target.y},${b.target.z} · ${Object.keys(b.blocks || {}).length} block kinds</span>
                ${(b.status !== "done" && b.status !== "cancelled") ? `
                  <div style="margin-top:6px;display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
                    <button data-act="bpStatus" data-id="${safeEsc(b.id)}" data-st="building">Start building</button>
                    <input id="bpProg_${safeEsc(b.id)}" type="number" min="0" max="100" value="${b.progress || 0}" style="width:64px;" />%
                    <button data-act="bpStatus" data-id="${safeEsc(b.id)}" data-st="done">Complete</button>
                    <button data-act="bpStatus" data-id="${safeEsc(b.id)}" data-st="cancelled">Cancel</button>
                  </div>` : ""}
              </div>`).join("") || '<div class="g">No blueprints yet.</div>'}
            <div class="feed-label" style="margin-top:12px;">WANTED BOARD — the treasury shelf vs what the builds still need. Deliver to claim credit; the shelf must actually hold the stock.</div>
            ${(wb.board || []).map((w) => `
              <div class="g" style="border:1px solid #334155;border-radius:8px;padding:8px;margin-bottom:8px;">
                <b>${safeEsc(w.name)}</b> — ${w.total_wanted} blocks still wanted<br>
                <span class="chips" style="display:inline-block;">${(w.rows || []).map((r) => `<span class="chip" title="short ${r.short}">${safeEsc(r.material)}: need ${r.needed}, shelf ${r.stock}${r.covered ? " ✓" : ""}</span>`).join("") || '<span class="chip">nothing wanted — the site is clear</span>'}</span>
                ${(w.deliveries || []).length ? `<br><span style="opacity:.75">credits: ${w.deliveries.map((v) => `${safeEsc(v.by)} delivered ${v.qty} ${safeEsc(v.item)}`).join(" · ")}</span>` : ""}
                ${(Object.keys(w.supplied || {}).length) ? `<br><span style="opacity:.75">supplied so far: ${Object.entries(w.supplied).map(([k, v]) => `${safeEsc(k)} ×${v}`).join(", ")}</span>` : ""}
                ${w.total_wanted > 0 ? `
                <div style="margin-top:6px;display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
                  <select id="wbItem_${safeEsc(w.id)}" style="padding:2px 4px;font-size:11px;">${(w.rows || []).filter((r) => r.needed > 0).map((r) => `<option value="${safeEsc(r.material)}">${safeEsc(r.material)} (need ${r.needed}, shelf ${r.stock})</option>`).join("")}</select>
                  <input id="wbQty_${safeEsc(w.id)}" type="number" min="1" value="16" style="width:56px;font-size:11px;padding:2px 4px;" />
                  <input id="wbBy_${safeEsc(w.id)}" value="VampyreLegion" placeholder="by" style="width:96px;font-size:11px;padding:2px 6px;" />
                  <button data-act="wbDeliver" data-id="${safeEsc(w.id)}" style="padding:2px 8px;font-size:11px;">Deliver</button>
                </div>` : ""}
              </div>`).join("") || '<div class="g">No active builds — nothing wanted.</div>'}
            <div class="row-2" style="margin-top:8px;">
              <div class="field"><label>Post a blueprint</label><input id="bpName" placeholder="The Watchtower" /><input id="bpAuthor" value="Mira" placeholder="author" style="margin-top:4px;" /></div>
              <div class="field"><label>Target x,y,z</label><input id="bpTarget" placeholder="12,64,-24" /><input id="bpBlocks" placeholder="oak_planks:160, cobblestone:96" style="margin-top:4px;" /></div>
            </div>
            <div class="actions"><button class="primary" data-act="bpPost">Post Blueprint</button></div>
          `;
        }
      } catch (err) {
        body.innerHTML = `<div class="g">Error: ${safeEsc(err.message)}</div>`;
      }
    };

    sec.addEventListener("click", async (e) => {
      const tbtn = e.target.closest("[data-tab]");
      if (tbtn) { tab = tbtn.dataset.tab; return render(); }
      const abtn = e.target.closest("[data-act]");
      if (!abtn) return;
      const act = abtn.dataset.act;
      try {
        if (act === "mailPost") {
          const r = await postJson("/api/mail", {
            sender: document.getElementById("mlFrom").value,
            to: document.getElementById("mlTo").value,
            body: document.getElementById("mlBody").value,
            kind: document.getElementById("mlKind").value,
          });
          toast(`Letter posted: ${r.from} → ${r.to}.`); render();
        } else if (act === "mailAnswer") {
          const row = abtn.closest(".g");
          const ri = row ? row.querySelector(".mlReply") : null;
          const wi = row ? row.querySelector(".mlAnswerer") : null;
          const text = (ri && ri.value.trim()) || "";
          if (!text) { toast("Write a reply first."); }
          else {
            const r = await postJson(`/api/mail/${encodeURIComponent(abtn.dataset.id)}/answer`, {
              villager: (wi && wi.value.trim()) || "Corvus",
              reply: text,
            });
            toast(r.whispered ? `Answered — whispered to ${r.from}.` : `Answered — chronicled, not whispered.`);
            render();
          }
        } else if (act === "announce") {
          const res = await postJson("/api/mayor/announce", { message: document.getElementById("fmMsg").value, add_to_chronicle: true });
          toast(res.sent ? "Announced in-game!" : `Prepared (${res.detail})`);
        } else if (act === "whisper") {
          const res = await postJson("/api/mayor/whisper", { recipient: document.getElementById("fmWho").value, message: document.getElementById("fmMsg").value });
          toast(res.sent ? "Whisper sent!" : `Prepared (${res.detail})`);
        } else if (act === "decree") {
          await postJson("/api/mayor/decree", { message: document.getElementById("fmMsg").value, add_to_chronicle: true });
          toast("Decree saved — publish Gazette to deliver.");
        } else if (act === "snapshot") {
          const res = await postJson("/api/saves/snapshot");
          toast(`Saved ${res.saved} (${(res.bytes / 1048576).toFixed(1)} MB)`); render();
        } else if (act === "restore") {
          // rev 24: preview first — what happened on that day, before rolling back.
          let dayLine = "";
          try {
            const pv = await api(`/api/saves/${encodeURIComponent(abtn.dataset.file)}/preview`);
            const bits = [];
            if (pv.date) bits.push(pv.date);
            if (pv.entries != null) bits.push(`${pv.entries} archive entries`);
            if ((pv.chronicle || []).length) bits.push(`${pv.chronicle.length} chronicle events that day`);
            if (pv.paper_excerpt) bits.push("the Gazette of the day is on file");
            dayLine = bits.length ? " That day: " + bits.join(", ") + "." : "";
          } catch {}
          if (confirm(`Restore the world to ${abtn.dataset.file}?${dayLine} The current world is kept as world.prev-*, and the town parks while it happens.`)) {
            toast("Restoring… the town is parked.");
            const res = await postJson(`/api/saves/${encodeURIComponent(abtn.dataset.file)}/restore`);
            // rev 24b: a Paper boot that never answered RCON is surfaced, not swallowed.
            toast(`Restored ${res.restored}; bots pid ${res.bots_pid || "?"}` +
              (res.server_answered_rcon === false ? " — ⚠ Paper has not answered RCON yet (slow boot?)" : ""));
            render();
          }
        } else if (act === "amend") {
          const res = await postJson("/api/constitution/amend", { article: -1, text: document.getElementById("slText").value, by: document.getElementById("slBy").value });
          toast(res.action || "Amended."); render();
        } else if (act === "digest") {
          const res = await postJson("/api/digests/snapshot");
          toast(`Saved ${res.file}`); render();
        } else if (act === "tx") {
          await postJson("/api/treasury", {
            item: document.getElementById("trItem").value,
            delta: parseInt(document.getElementById("trDelta").value || "0", 10),
            actor: document.getElementById("trActor").value,
            note: document.getElementById("trNote").value,
          });
          toast("Ledger updated."); render();
        } else if (act === "bountyAdd") {
          await postJson("/api/bounties", { title: document.getElementById("bnTitle").value, reward: document.getElementById("bnReward").value });
          toast("Bounty posted."); render();
        } else if (act === "bountyDone") {
          await postJson(`/api/bounties/${encodeURIComponent(abtn.dataset.id)}/complete`);
          toast("Bounty completed & chronicled."); render();
        } else if (act === "bountyClaim") {
          const row = abtn.closest(".g");
          const ci = row ? row.querySelector(".bnClaimer") : null;
          const who = (ci && ci.value.trim()) || "VampyreLegion";
          const r = await postJson(`/api/bounties/${encodeURIComponent(abtn.dataset.id)}/claim`, { villager: who });
          toast(`${r.claimed_by || who} claimed: ${r.title}`); render();
        } else if (act === "pollBallot") {
          const row = abtn.closest(".g");
          const vi = row ? row.querySelector(".blVoter") : null;
          const si = row ? row.querySelector(".blChoice") : null;
          const voter = (vi && vi.value.trim()) || "VampyreLegion";
          if (!si || !si.value) { toast("Pick an option first."); }
          else {
            await postJson(`/api/council/votes/${encodeURIComponent(abtn.dataset.id)}/ballot`, { voter, choice: si.value, rationale: "" });
            toast(`Ballot cast: ${voter} → ${si.value}.`); render();
          }
        } else if (act === "afBump") {
          const a = document.getElementById("afA").value;
          const b = document.getElementById("afB").value;
          const delta = parseInt(document.getElementById("afDelta").value || "0", 10);
          const note = document.getElementById("afNote").value;
          if (a === b) { toast("Two different villagers, please."); }
          else {
            const r = await postJson("/api/affinity", { a, b, delta, note });
            toast(`${a} ↔ ${b}: ${r.score} (${r.mood}).`); render();
          }
        } else if (act === "relSync") {
          const r = await postJson("/api/relationships/sync");
          toast(`Synced (${r.updated} new exchanges).`); render();
        } else if (act === "election") {
          await postJson("/api/council/election");
          toast("Alderman election opened."); render();
        } else if (act === "pollClose") {
          const r = await postJson(`/api/council/votes/${encodeURIComponent(abtn.dataset.id)}/close`);
          toast(`Winner: ${r.winner}`); render();
        } else if (act === "bookExport") {
          const r = await postJson(`/api/chronicle/${encodeURIComponent(abtn.dataset.id)}/book`);
          toast(r.sent ? "Book given in-game!" : `Command ready: ${r.command.slice(0, 60)}...`);
        } else if (act === "lmAdd") {
          const [x, y, z] = (document.getElementById("lmCoords").value || "0,64,0").split(",").map((n) => parseInt(n.trim(), 10) || 0);
          await postJson("/api/landmarks", { name: document.getElementById("lmName").value, x, y, z });
          toast("Landmark saved."); render();
        } else if (act === "lmDel") {
          await api(`/api/landmarks/${encodeURIComponent(abtn.dataset.id)}`, { method: "DELETE" });
          toast("Landmark removed."); render();
        } else if (act === "evScan") {
          const r = await postJson("/api/events/scan-log");
          toast(`Scanned log (${r.added} new events).`); render();
        } else if (act === "skillToggle") {
          await postJson("/api/skills/toggle", { bot: abtn.dataset.bot, filename: abtn.dataset.file, enable: abtn.dataset.enable === "true" });
          toast("Skill toggled."); render();
        } else if (act === "guildFound") {
          const r = await postJson("/api/guilds", {
            name: document.getElementById("glName").value,
            charter: document.getElementById("glCharter").value,
            chair: document.getElementById("glChair").value,
          });
          toast(`Founded: ${r.founded}`); render();
        } else if (act === "guildJoin") {
          const r = await postJson(`/api/guilds/${encodeURIComponent(document.getElementById("glJoinWho").value)}/join`, { villager: document.getElementById("glJoinV").value });
          toast(`Members: ${(r.members || []).join(", ")}`); render();
        } else if (act === "bpPost") {
          // rev 26c: map over three explicit slots so a short coord list
          // defaults the missing ones to 0 instead of leaving them undefined
          // (and an intentional y=0 survives — no `|| 64`).
          const coords = (document.getElementById("bpTarget").value || "").split(",");
          const [tx, ty, tz] = [coords[0], coords[1], coords[2]]
              .map((n) => parseInt((n || "").trim(), 10) || 0);
          const blocks = {};
          for (const pair of (document.getElementById("bpBlocks").value || "").split(",")) {
            const [k, v] = pair.split(":").map((n) => (n || "").trim());
            if (k && /^\d+$/.test(v || "")) blocks[k] = parseInt(v, 10);
          }
          const r = await postJson("/api/blueprints", {
            name: document.getElementById("bpName").value,
            author: document.getElementById("bpAuthor").value,
            target: { x: tx, y: ty, z: tz },
            blocks,
          });
          toast(`Posted: ${r.posted}`); render();
        } else if (act === "wbDeliver") {
          const id = abtn.dataset.id;
          const sel = document.getElementById("wbItem_" + id);
          const qEl = document.getElementById("wbQty_" + id);
          const byEl = document.getElementById("wbBy_" + id);
          const qty = parseInt((qEl && qEl.value) || "0", 10);
          if (!sel || !sel.value) { toast("Pick a material first."); }
          else if (!(qty >= 1)) { toast("Quantity must be at least 1."); }
          else {
            const r = await postJson(`/api/wanted/${encodeURIComponent(id)}/deliver`, {
              item: sel.value, qty, by: (byEl && byEl.value.trim()) || "VampyreLegion",
            });
            toast(`${r.by} delivered ${r.qty} ${r.item} — ${r.stock_left} left on the shelf.`);
            render();
          }
        } else if (act === "bpStatus") {
          const id = abtn.dataset.id;
          const progEl = document.getElementById("bpProg_" + id);
          const bodyIn = { status: abtn.dataset.st };
          if (progEl && progEl.value !== "") bodyIn.progress = parseInt(progEl.value, 10);
          const r = await postJson(`/api/blueprints/${encodeURIComponent(id)}/status`, bodyIn);
          toast(`${id} → ${r.status} (${r.progress}%)`); render();
        }
      } catch (err) {
        toast(`Error: ${err.message}`);
      }
    });

    render();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount);
  else mount();
})();
