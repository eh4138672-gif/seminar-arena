/* The presenter: shows ONE event at a time, in order, each for at least 5 seconds (pause / previous / next).
   The server decides what happened and writes the explanation line; this only shows it. Agent text is always textContent.
   A refresh returns to the same event (#beat=n). */
(function () {
  const $ = (s) => document.querySelector(s);
  const h = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const map = new SeminarMap($("#map"));
  let beats = [], i = -1, paused = false, timer = null, legendDone = false, shownMetrics = null, bubbleFor = null, bubbleAt = 0, visitors = new Set();
  // live mode (a real room): the beats come from the server's log, the agents from the room view
  let LIVE = false, liveAgents = {}, liveLog = [], liveStatus = "running", shownAt = 0, skipped = 0;

  // ---------------------------------------------------------------- controls
  $("#c-pause").onclick = () => { paused = !paused; $("#c-pause").textContent = paused ? "▶ המשך" : "⏸ השהיה"; $("#c-pause").classList.toggle("on", paused); schedule(); };
  $("#c-next").onclick = () => go(i + 1, true);
  $("#c-prev").onclick = () => go(i - 1, true);
  function nav() {                   // the last event: "סיום" (demo / finished game) or "waiting for the next one" (live)
    const last = i >= beats.length - 1, next = $("#c-next");
    next.disabled = last; $("#c-prev").disabled = i <= 0;
    next.textContent = !last ? "הבא ⏴" : LIVE && liveStatus !== "finished" ? "ממתינה לאירוע הבא…" : "סיום ✓";
  }
  function setHash() {               // keep the organizer's key in the address, add the event
    const key = (location.hash.match(/key=[^&]+/) || [])[0], id = LIVE ? beats[i].n : i + 1;
    history.replaceState(null, "", "#" + [key, "beat=" + id].filter(Boolean).join("&"));
  }
  const calm = (on) => { map.calm = on; document.body.classList.toggle("calm", on); $("#c-motion").classList.toggle("on", on); };
  $("#c-motion").onclick = () => calm(!map.calm);
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) calm(true);
  $("#c-log").onclick = () => { $("#drawer-log").hidden = !$("#drawer-log").hidden; $("#drawer-decisions").hidden = true; };
  $("#c-decisions").onclick = () => { $("#drawer-decisions").hidden = !$("#drawer-decisions").hidden; $("#drawer-log").hidden = true; };
  document.querySelectorAll("[data-close]").forEach((b) => (b.onclick = () => ($("#" + b.dataset.close).hidden = true)));
  $("#log-filter").onchange = () => renderLog();
  map.onAgentClick = (aid) => agentCard(aid);
  $("#bubble").onclick = () => { const b = beats[i]; if (b && b.bubble) { $("#full-text h3").textContent = b.agents[b.speaker].full; $("#full-text p").textContent = b.bubble; $("#full-text").showModal(); } };

  // ---------------------------------------------------------------- one event
  function go(n, manual) {
    if (!beats.length) return;
    n = Math.max(0, Math.min(beats.length - 1, n));
    if (n === i && !manual) return;
    i = n; setHash();
    show(beats[i]); shownAt = performance.now();
    nav(); schedule();
  }
  function readTime(b) {
    const chars = (b.line || "").length + (b.result || "").length + (b.bubble || "").length;
    return Math.max(5000, 2600 + chars * 45) + (b.kind === "phase" ? 1500 : 0);         // never under 5 seconds
  }
  function pickNext() {
    // behind the game: jump to the next main event (decision, phase, surprise, vote); the small ones stay in the log
    const left = beats.length - 1 - i;
    if (!LIVE || left <= 5) return i + 1;
    for (let j = i + 1; j < beats.length; j++) if ((beats[j].prio || 2) >= 3 || beats.length - 1 - j < 4) { skipped += j - i - 1; return j; }
    return beats.length - 1;
  }
  function schedule() {
    clearTimeout(timer); timer = null;
    if (paused || i >= beats.length - 1) return;
    const wait = Math.max(0, readTime(beats[i]) - (performance.now() - shownAt));     // every event stays at least 5 seconds
    timer = setTimeout(() => go(pickNext()), wait);
  }

  function show(b) {
    map.setAgents(b.agents);
    if (!legendDone) legend();
    header(b);
    explain(b);
    requestCard(b);
    // the map: who moves where, the camera, who is in focus
    const targets = {};
    for (const v of visitors) if (!(v in (b.move || {})) && map.roomOf(v) !== b.room) targets[v] = "home";
    visitors = new Set([...visitors].filter((v) => !(v in targets)));
    let n = 0; const taken = [];
    for (const [aid, room] of Object.entries(b.move || {})) {
      if (!room || room === map.homeOf(aid)) { targets[aid] = "home"; visitors.delete(aid); continue; }
      if (room === "yard") targets[aid] = map.yardSpot(Object.keys(b.agents).indexOf(aid));
      else { const host = (b.actors || []).find((x) => map.homeOf(x) === room); targets[aid] = map.beside(host, room, n++, taken); taken.push(targets[aid]); }
      visitors.add(aid);
    }
    map.moveAll(targets);
    map.look(b.room);
    map.focus(b.actors, (b.actors || []).length > 6 ? [] : b.actors);      // a crowd (a vote): marks and one summary, no name tags
    if ((b.affected || []).length) {
      // first the room where it happens (names readable), then the rooms the decision changed (lit up, no name tags)
      map.look(b.room, b.affected.filter((r) => r === b.room));
      setTimeout(() => { if (beats[i] !== b) return; map.focus(b.actors, []); map.look(b.room, b.affected); }, map.calm ? 0 : 3000);
    }
    map.setVotes(b.votes);
    for (const [a, c] of b.links || []) map.link(a, c);
    // one bubble: it opens when the speaker has arrived
    $("#bubble").hidden = true; bubbleFor = b.bubble && b.speaker ? b : null; bubbleAt = performance.now();
    // a new phase: an opening card
    const pc = $("#phase-card");
    if (b.kind === "phase") {
      pc.querySelector("h2").textContent = b.line; pc.querySelector("p").textContent = b.result || ""; pc.hidden = false;
      setTimeout(() => { if (beats[i] === b) pc.hidden = true; }, 3800);
    } else pc.hidden = true;
    renderLog(); renderDecisions();
  }

  map.onFrame = () => {
    const b = bubbleFor, box = $("#bubble");
    if (!b) return;
    const ready = !map.moving([b.speaker]) || performance.now() - bubbleAt > 2500;
    if (!ready) return;
    if (box.hidden) {
      box.className = b.bubble_kind || "say";
      const other = (b.actors || []).find((a) => a !== b.speaker);
      box.querySelector(".hd").textContent = b.agents[b.speaker].short + " · " + ({ direct: other ? "פונה אל " + b.agents[other].short : "פנייה אישית", proposal: "הצעה", accept: "מסכימה", reject: "לא מסכימה", say: "לכולן" }[b.bubble_kind] || "");
      const t = b.bubble, MAX = 170;
      box.querySelector(".tx").textContent = t.length > MAX ? t.slice(0, MAX - 1) + "… (לחצי לקריאה)" : t;
      box.hidden = false;
    }
    const p = map.headOf(b.speaker); if (!p) return;
    const W = $("#map-wrap").clientWidth, bw = box.offsetWidth, bh = box.offsetHeight;
    const left = Math.max(bw / 2 + 8, Math.min(W - bw / 2 - 8, p.x)), top = Math.max(bh + 8, p.y - 6);
    box.style.left = left + "px"; box.style.top = top + "px";
    box.style.setProperty("--tail", Math.max(20, Math.min(bw - 20, p.x - (left - bw / 2))) + "px");
  };

  // ---------------------------------------------------------------- header: phase and the 4 measures
  function header(b) {
    $("#phase-name").textContent = "שלב: " + b.phase.title;
    const behind = LIVE && beats.length - 1 - i > 5;
    $("#phase-time").textContent = `אירוע ${i + 1} מתוך ${beats.length}` + (behind ? " · מדביקה את המשחק" : "") + (skipped ? ` · ${skipped} אירועים קטנים ביומן` : "");
    const box = $("#metrics");
    if (!box.children.length) for (const m of b.metrics) {
      const d = h("div", "metric"); d.dataset.key = m.key; d.appendChild(h("small", "", m.title)); d.appendChild(h("b")); box.appendChild(d);
    }
    for (const m of b.metrics) {
      const d = box.querySelector(`[data-key="${m.key}"]`), v = d.querySelector("b");
      v.textContent = String(m.value); if (m.unit) v.appendChild(h("span", "u", m.unit));
      const old = shownMetrics && shownMetrics.find((x) => x.key === m.key);
      if (old && old.value !== m.value) {
        d.classList.add("changed"); setTimeout(() => d.classList.remove("changed"), 3000);
        const diff = m.value - old.value, delta = h("span", "delta", (diff > 0 ? "+" : "") + diff); d.appendChild(delta); setTimeout(() => delta.remove(), 3100);
      }
    }
    shownMetrics = b.metrics;
  }

  // ---------------------------------------------------------------- the explanation line (built by the server)
  function explain(b) {
    const line = $("#line"), res = $("#result");
    line.textContent = b.line || "";
    res.className = b.result ? b.tone || "info" : "none";
    res.querySelector(".icon").textContent = { ok: "✓", no: "✗", wait: "⏳", info: "i" }[b.tone] || "i";
    res.querySelector(".text").textContent = b.result || "";
    for (const e of [line, res]) { e.classList.remove("fresh"); void e.offsetWidth; e.classList.add("fresh"); }
  }

  // ---------------------------------------------------------------- the active request, as a story with stages
  function requestCard(b) {
    const s = b.story;
    $("#req-empty").hidden = !!s; $("#req-body").hidden = !s;
    if (s) {
      $("#req-title").textContent = s.title;
      $("#req-by").textContent = "ביקשה: " + (b.agents[s.by] ? b.agents[s.by].full : "");
      const ol = $("#req-stages"); ol.textContent = "";
      for (const st of s.stages) ol.appendChild(h("li", st.state, st.label));
    }
    if (b.kind === "summary") { $("#req-empty").textContent = "הסיפור הסתיים. כל הבקשות ברשימה למטה."; $("#req-more").open = true; }
    else $("#req-empty").textContent = "אין כרגע בקשה פעילה";
    const others = (b.requests || []).filter((r) => !s || r.id !== s.id);
    $("#req-count").textContent = others.length;
    const ul = $("#req-list"); ul.textContent = "";
    for (const r of others) {
      const li = h("li"); li.appendChild(h("span", "", r.title + " — "));
      li.appendChild(h("span", "st " + (r.status === "אושרה" ? "ok" : r.status === "נדחתה" ? "no" : ""), r.status)); ul.appendChild(li);
    }
    $("#req-more").hidden = !others.length;
  }

  function legend() {
    legendDone = true;
    const ul = $("#legend-list"), S = window.SEMINAR.ROLE_STYLE;
    for (const r of (window.LEGEND || [])) {
      const st = S[r.key] || S.none, li = h("li"), dot = h("i", "", st.sym); dot.style.background = st.color;
      li.appendChild(dot); li.appendChild(h("span", "", r.title)); ul.appendChild(li);
    }
    const li = h("li"), dot = h("i", "", S.none.sym); dot.style.background = S.none.color; li.appendChild(dot); li.appendChild(h("span", "", "בלי תפקיד")); ul.appendChild(li);
  }

  // ---------------------------------------------------------------- drawers: the full log and the decisions
  function renderLog() {
    if (LIVE) return renderLiveLog();
    const sel = $("#log-filter"), b = beats[i];
    if (sel.options.length === 1 && b) for (const a of Object.values(b.agents)) { const o = h("option", "", a.full); o.value = a.id; sel.appendChild(o); }
    const who = sel.value, name = who && b ? b.agents[who].name : "", ol = $("#log"); ol.textContent = "";
    for (const bb of beats.slice(0, i + 1).reverse()) for (const e of (bb.log || []).slice().reverse()) {
      if (who && e.from !== who && e.to !== who && !(e.text || "").includes(name)) continue;
      const li = h("li"), sender = e.from && bb.agents[e.from] ? bb.agents[e.from].full : e.kind === "line" ? "" : "הזירה";
      if (sender) li.appendChild(h("b", "", sender + (e.to && bb.agents[e.to] ? " ← " + bb.agents[e.to].full : "") + ": "));
      li.appendChild(h("span", "", e.text || "")); ol.appendChild(li);
    }
  }
  function renderLiveLog() {
    const sel = $("#log-filter"), b = beats[i], A = liveAgents;
    if (sel.options.length - 1 !== Object.keys(A).length) {
      const keep = sel.value; while (sel.options.length > 1) sel.remove(1);
      for (const a of Object.values(A)) { const o = h("option", "", a.full || a.name); o.value = a.id; sel.appendChild(o); }
      sel.value = keep;
    }
    const who = sel.value, name = who && A[who] ? A[who].name : "", ol = $("#log"); ol.textContent = "";
    const upto = b ? b.n : Infinity;
    for (const e of liveLog.slice().reverse()) {
      if (e.n > upto || e.kind === "beat") continue;
      if (who && e.from !== who && e.to !== who && !(e.text || "").includes(name)) continue;
      const li = h("li"), sender = e.from && A[e.from] ? A[e.from].full : "הזירה";
      li.appendChild(h("b", "", sender + (e.to && A[e.to] ? " ← " + A[e.to].full : "") + ": "));
      li.appendChild(h("span", "", e.text || "")); ol.appendChild(li);
      if (ol.children.length > 400) break;
    }
  }
  function renderDecisions() {
    const ol = $("#decisions"); ol.textContent = "";
    for (const bb of beats.slice(0, i + 1).reverse()) {
      if (!bb.story || !bb.story.stages.some((s) => s.state === "ok" || s.state === "no")) continue;
      const li = h("li", bb.tone); li.appendChild(h("b", "", bb.story.title)); li.appendChild(h("div", "", bb.result || "")); ol.appendChild(li);
    }
    if (!ol.children.length) ol.appendChild(h("li", "", "עדיין לא התקבלו החלטות"));
  }

  // ---------------------------------------------------------------- the agent card (no secret mission before the end)
  function agentCard(aid) {
    const b = beats[i]; if (!b) return; const a = b.agents[aid];
    const box = $("#agent-card .body"); box.textContent = "";
    const head = h("div", "head"), dot = h("div", "dot", map.symbol(aid)); dot.style.background = map.color(aid);
    head.appendChild(dot); head.appendChild(h("h2", "", a.name)); box.appendChild(head);
    const dl = h("dl"), row = (k, v) => { dl.appendChild(h("dt", "", k)); dl.appendChild(h("dd", "", v)); };
    row("תפקיד", a.roles.length ? a.roles.join(", ") : "בלי תפקיד");
    row("מצב", { online: "מחוברת", offline: "מנותקת", out: "הוצאה" }[a.status] || a.status);
    const allies = map.alliesOf(aid).map((x) => b.agents[x].full); row("בריתות", allies.length ? allies.join(", ") : "—");
    const did = beats.slice(0, i + 1).filter((x) => x.speaker === aid).map((x) => x.line);
    row("מה עשתה", did.length ? did.join(" · ") : "—");
    const voted = b.votes ? (b.votes.yes.includes(aid) ? "בעד" : b.votes.no.includes(aid) ? "נגד" : "—") : "—"; row("הצבעה אחרונה", voted);
    box.appendChild(dl); box.appendChild(h("p", "secret", "המשימה הסודית שלה תיחשף רק בסוף המשחק."));
    $("#agent-card").showModal();
  }

  // ---------------------------------------------------------------- data
  const code = (location.pathname.match(/\/room\/([A-Za-z0-9]+)/) || [])[1];
  if (code) {                 // a real room: lobby.js shows the entry and the elections, then hands over to the map
    LIVE = true;
    $("#line").textContent = "המפה מתחברת לנתוני המשחק…";
    window.addEventListener("seminar:map", (e) => startLive(code, e.detail), { once: true });
    return;
  }
  let seed = Number(sessionStorage.getItem("demo-seed"));
  if (!seed) { seed = 1 + Math.floor(Math.random() * 100000); sessionStorage.setItem("demo-seed", seed); }
  fetch("/api/seminar/demo?seed=" + seed).then((r) => r.json()).then((d) => {
    beats = d.beats; window.LEGEND = d.legend;
    const start = Number((location.hash.match(/beat=(\d+)/) || [])[1] || 1) - 1;
    if (start > 0) { calmOnce(() => { for (let j = 0; j <= Math.min(start, beats.length - 1); j++) { i = j; show(beats[j]); } }); shownAt = performance.now(); nav(); schedule(); }
    else go(0, true);
  });
  // ---------------------------------------------------------------- live: poll the server, never block the game
  function startLive(code, view) {
    const KEY = (location.hash.match(/key=([^&]+)/) || [])[1] || "";
    const AUTH = KEY ? { Authorization: "Bearer " + decodeURIComponent(KEY) } : {};
    window.LEGEND = view.legend; liveStatus = view.status;
    let cursor = 0, logSeq = 0, first = true, driving = false;
    const want = Number((location.hash.match(/beat=(\d+)/) || [])[1] || 0);
    function agents(v) {
      for (const k of Object.keys(liveAgents)) if (!v.agents[k]) delete liveAgents[k];
      for (const [k, a] of Object.entries(v.agents)) liveAgents[k] = Object.assign(liveAgents[k] || {}, a);
    }
    agents(view);
    async function poll() {
      try {
        const r = await (await fetch(`/api/rooms/${code}/seminar/beats?after=${cursor}`)).json();
        const v = await (await fetch(`/api/rooms/${code}?after=${logSeq}`, { headers: AUTH })).json();
        agents(v); liveStatus = v.status;
        for (const e of v.log || []) { liveLog.push(e); logSeq = Math.max(logSeq, e.n); }
        if (liveLog.length > 3000) liveLog.splice(0, liveLog.length - 3000);
        for (const b of r.beats) { b.agents = liveAgents; beats.push(b); }
        cursor = r.cursor;
        if (first && beats.length) {                    // the first time: the event in the address (a refresh), or the latest one
          first = false;
          let start = beats.length - 1;
          if (want) { const j = beats.findIndex((b) => b.n >= want); if (j >= 0) start = j; }
          calmOnce(() => { i = start; show(beats[i]); }); shownAt = performance.now(); setHash(); nav(); schedule();
        } else if (r.beats.length) { nav(); if (!timer) schedule(); header(beats[i]); }
        if (KEY && (v.status === "running" || v.status === "paused") && !driving) drive();
      } catch (e) { /* the next poll retries */ }
      if (liveStatus !== "finished" || tail-- > 0) setTimeout(poll, 2000);      // after the end: two more polls for the last events
    }
    let tail = 2;
    async function drive() {                            // the organizer's page moves the game forward (POST /step)
      driving = true;
      try { while (true) { const r = await fetch(`/api/rooms/${code}/step`, { method: "POST", headers: AUTH }); const s = await r.json();
                           if (!r.ok || s.status !== "running") break; await new Promise((ok) => setTimeout(ok, 700)); } }
      catch (e) {} finally { driving = false; }
    }
    poll();
  }
  function calmOnce(fn) { const was = map.calm; map.calm = true; fn(); map.calm = was; }      // a refresh: jump straight to the state, no walking
})();
