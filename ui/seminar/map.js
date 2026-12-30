/* The seminar map. Display only: it is told who acts, where, and what to show.
   One thing at a time: the agents in the current event are big, ringed and named; everyone else is small, faded and still.
   The camera zooms to the room where it happens. Sizes are in SCREEN pixels at every zoom (svg units = px * k). */
(function () {
  const NS = "http://www.w3.org/2000/svg";
  const CORR = { y1: 280, y2: 400, mid: 340 };
  const ROOMS = {
    coordinator: { title: "חדר המרכזת", r: [900, 20, 1180, 280], door: 1040 },
    secretariat: { title: "מזכירות", r: [600, 20, 900, 280], door: 750 },
    teachers:    { title: "חדר מורות", r: [300, 20, 600, 280], door: 450 },
    computers:   { title: "חדר מחשבים", r: [20, 20, 300, 280], door: 160 },
    class1:      { title: "כיתה 1", r: [940, 400, 1180, 740], door: 1060 },
    class2:      { title: "כיתה 2", r: [700, 400, 940, 740], door: 820 },
    class3:      { title: "כיתה 3", r: [460, 400, 700, 740], door: 580 },
    yard:        { title: "חצר", r: [20, 400, 460, 740], door: 240, yard: true },
  };
  // every role has a fixed colour and symbol (the legend shows them)
  const ROLE_STYLE = {
    coordinator: { color: "#b3261e", sym: "◆" }, secretary_requests: { color: "#1d4ed8", sym: "✉" }, secretary_org: { color: "#4338ca", sym: "▣" },
    teacher: { color: "#15803d", sym: "✎" }, rep: { color: "#7e22ce", sym: "★" }, scheduler: { color: "#c2410c", sym: "◷" },
    treasurer: { color: "#a16207", sym: "₪" }, computers: { color: "#0f766e", sym: "⌨" }, none: { color: "#6b7280", sym: "●" },
  };
  const ROLE_ROOM = { coordinator: "coordinator", secretary_requests: "secretariat", secretary_org: "secretariat", teacher: "teachers",
                      rep: "class1", scheduler: "secretariat", treasurer: "secretariat", computers: "computers" };

  let STUDY = ["class2", "class3", "class1"];
  // the rooms come from the server (world_data.json): adding a lab there adds it here, with no change to this file
  function setLayout(layout) {
    if (!layout || !layout.rooms) return;
    for (const k of Object.keys(ROOMS)) delete ROOMS[k];
    for (const k of Object.keys(ROLE_ROOM)) delete ROLE_ROOM[k];
    for (const r of layout.rooms) {
      ROOMS[r.key] = { title: r.map_title || r.title, r: r.map, door: r.door, yard: r.kind === "yard" };
      for (const role of r.roles || []) if (!ROLE_ROOM[role]) ROLE_ROOM[role] = r.key;
    }
    const study = layout.rooms.filter((r) => r.kind === "study").map((r) => r.key);
    if (study.length) STUDY = study.slice(1).concat(study.slice(0, 1));
    if (layout.corridor) { CORR.y1 = layout.corridor.y1; CORR.y2 = layout.corridor.y2; CORR.mid = (CORR.y1 + CORR.y2) / 2; }
  }
  const el = (tag, attrs, parent) => { const e = document.createElementNS(NS, tag); for (const k in attrs || {}) e.setAttribute(k, attrs[k]); if (parent) parent.appendChild(e); return e; };
  const inside = (room) => (ROOMS[room].r[3] <= CORR.y1 ? ROOMS[room].r[3] - 40 : ROOMS[room].r[1] + 40);
  const styleOf = (keys) => ROLE_STYLE[(keys || []).find((k) => ROLE_STYLE[k]) || "none"];

  class SeminarMap {
    constructor(svg) {
      this.svg = svg; this.agents = {}; this.order = []; this.calm = false; this.links = [];
      this.vb = { x: 0, y: 0, w: 1200, h: 760 }; this.cam = null; this.onAgentClick = null; this.labels = {}; this.floors = {}; this.k = 1;
      this.drawPlan();
      this.linkLayer = el("g", {}, svg); this.agentLayer = el("g", {}, svg);
      this.last = performance.now();
      new ResizeObserver(() => this.fit()).observe(svg);
      requestAnimationFrame((t) => this.frame(t));
    }

    // ---------------------------------------------------------------- plan
    drawPlan() {
      const s = this.svg;
      el("rect", { x: 20, y: CORR.y1, width: 1160, height: CORR.y2 - CORR.y1, class: "corridor" }, s);
      for (const [key, R] of Object.entries(ROOMS)) {
        const [x1, y1, x2, y2] = R.r, top = y2 <= CORR.y1, w = R.yard ? 130 : 70;
        this.floors[key] = el("rect", { x: x1, y: y1, width: x2 - x1, height: y2 - y1, rx: 6, class: "room-floor" + (R.yard ? " yard" : "") }, s);
        el("line", { x1: R.door - w / 2, y1: top ? y2 : y1, x2: R.door + w / 2, y2: top ? y2 : y1, class: "door" + (R.yard ? " yard-door" : "") }, s);
        if (R.yard) for (const [x, y, r] of [[60, 440, 24], [425, 705, 26], [60, 705, 20]]) el("circle", { cx: x, cy: y, r, class: "tree" }, s);
      }
      this.labelLayer = el("g", {}, s);
      for (const [key, R] of Object.entries(ROOMS)) {
        const [x1, y1, x2, y2] = R.r, top = y2 <= CORR.y1;
        const t = el("text", { x: (x1 + x2) / 2, y: top ? y1 + 40 : y2 - 16, class: "room-label" }, this.labelLayer);
        t.textContent = R.title; this.labels[key] = t;
      }
    }

    // ---------------------------------------------------------------- slots: fixed homes, nobody on top of anybody
    /** spots in a room; with need > the usual spots, a denser even grid, so two agents never share a spot */
    slotsOf(room, need = 0) {
      const [x1, y1, x2, y2] = ROOMS[room].r, out = [], top = y2 <= CORR.y1;
      const sx = room === "yard" ? 84 : 92, sy = room === "yard" ? 66 : 78;
      const ya = top ? y1 + 100 : y1 + 60, yb = top ? y2 - 50 : y2 - 60;
      for (let y = ya; y <= yb; y += sy)
        for (let x = x2 - 55; x >= x1 + 45; x -= sx) out.push([x, y]);
      if (need <= out.length) return out;
      const xa = x1 + 40, xb = x2 - 40, W = xb - xa, H = Math.max(1, yb - ya);
      let cols = Math.max(1, Math.ceil(Math.sqrt(need * W / H))), rows = Math.ceil(need / cols);
      while (cols * rows < need) cols++;
      const grid = [];
      for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++)
        grid.push([cols === 1 ? (xa + xb) / 2 : xb - c * W / (cols - 1), rows === 1 ? (ya + yb) / 2 : ya + r * H / (rows - 1)]);
      return grid;
    }
    roleRoom(keys) { for (const k of keys || []) if (ROLE_ROOM[k]) return ROLE_ROOM[k]; return null; }
    layoutHomes() {
      // 1. who goes where: a role room if the role has one; everyone else to the study room that is least full
      const roomOf = {}, count = {};
      const cap = (r) => this.slotsOf(r).length;
      for (const aid of this.order) { const r = this.roleRoom(this.agents[aid].data.role_keys); if (r) { roomOf[aid] = r; count[r] = (count[r] || 0) + 1; } }
      for (const aid of this.order) {
        if (roomOf[aid]) continue;
        const r = STUDY.slice().sort((p, q) => ((count[p] || 0) / cap(p)) - ((count[q] || 0) / cap(q)))[0];
        roomOf[aid] = r; count[r] = (count[r] || 0) + 1;
      }
      // 2. one spot each, in a grid big enough for everyone in that room
      const next = {};
      for (const aid of this.order) {
        const r = roomOf[aid], list = this.slotsOf(r, count[r]); next[r] = next[r] || 0;
        const [x, y] = list[next[r]++];
        this.agents[aid].home = { room: r, x, y };
      }
    }

    // ---------------------------------------------------------------- figures
    setAgents(map) {
      let added = false;
      Object.values(map).forEach((d) => {
        if (this.agents[d.id]) { this.agents[d.id].data = d; return; }
        added = true;
        const g = el("g", { class: "agent", tabindex: 0, role: "button" }, this.agentLayer);
        const fig = el("g", {}, g);
        el("circle", { r: 27, class: "ring" }, fig);
        const body = el("circle", { r: 20, class: "body" }, fig);
        const sym = el("text", { class: "sym" }, fig);
        const pill = el("g", { class: "pill" }, g); const pr = el("rect", { rx: 8, height: 32, y: -16 }, pill); const pt = el("text", {}, pill);
        const vote = el("g", { class: "vote" }, g); const vr = el("rect", { x: -15, y: -15, width: 30, height: 30, rx: 15 }, vote); const vt = el("text", {}, vote);
        const a = { id: d.id, data: d, g, fig, body, sym, pill, pr, pt, vote, vr, vt, x: 600, y: 340, path: [], m: 1, mt: 1, room: null };
        g.addEventListener("click", () => this.onAgentClick && this.onAgentClick(d.id));
        g.addEventListener("keydown", (e) => { if (e.key === "Enter" && this.onAgentClick) this.onAgentClick(d.id); });
        this.agents[d.id] = a; this.order.push(d.id);
      });
      for (const a of Object.values(this.agents)) {
        const st = styleOf(a.data.role_keys);
        a.body.setAttribute("fill", st.color); a.sym.textContent = st.sym; a.color = st.color;
        a.pt.textContent = a.data.short || a.data.name;
        a.g.classList.toggle("offline", a.data.status === "offline");
        a.g.setAttribute("aria-label", a.data.full || a.data.name);
      }
      if (added) { this.layoutHomes(); for (const a of Object.values(this.agents)) if (!a.room) { a.x = a.home.x; a.y = a.home.y; a.room = a.home.room; } }
      this.sizePills();
    }
    sizePills() {
      for (const a of Object.values(this.agents)) {
        const n = (a.pt.textContent || "").length, w = n * 12 + 22;        // a safe width that does not need layout
        a.pr.setAttribute("x", -w / 2); a.pr.setAttribute("width", w);
      }
    }
    color(aid) { return this.agents[aid] ? this.agents[aid].color : "#6b7280"; }
    symbol(aid) { return this.agents[aid] ? this.agents[aid].sym.textContent : "●"; }

    /** actors big, ringed and named; everyone else small and faded */
    focus(actors, named) {
      const A = new Set(actors || []), N = new Set(named || actors || []), any = A.size > 0, crowd = A.size > 6;
      for (const a of Object.values(this.agents)) {
        const act = A.has(a.id);
        a.mt = act ? (crowd ? 1.1 : 1.5) : any ? 0.8 : 1;
        a.g.classList.toggle("actor", act && !crowd);
        a.g.classList.toggle("dim", any && !act);
        a.g.classList.toggle("named", N.has(a.id));
      }
      for (const id of A) if (this.agents[id]) this.agentLayer.appendChild(this.agents[id].g);     // actors on top
    }
    setVotes(v) {
      const yes = new Set((v && v.yes) || []), no = new Set((v && v.no) || []);
      for (const a of Object.values(this.agents)) {
        const on = yes.has(a.id) || no.has(a.id);
        a.g.classList.toggle("voted", on);
        if (on) { a.vr.setAttribute("fill", yes.has(a.id) ? "#157a3c" : "#b3261e"); a.vt.textContent = yes.has(a.id) ? "✓" : "✗"; }
      }
    }
    link(a, b) {
      if (!this.agents[a] || !this.agents[b] || this.links.some((l) => (l.a === a && l.b === b) || (l.a === b && l.b === a))) return;
      this.links.push({ a, b, line: el("line", { class: "alliance" }, this.linkLayer) });
    }
    clearLinks() { for (const l of this.links) l.line.remove(); this.links = []; }
    alliesOf(aid) { return this.links.filter((l) => l.a === aid || l.b === aid).map((l) => (l.a === aid ? l.b : l.a)); }

    // ---------------------------------------------------------------- moving (through doors, never through walls)
    /** targets: {aid: {room, x, y} | "home"}; everyone else stays where she is */
    moveAll(targets) {
      for (const [aid, t] of Object.entries(targets)) {
        const a = this.agents[aid]; if (!a) continue;
        const dest = t === "home" ? a.home : t;
        if (a.room === dest.room && !a.path.length && Math.abs(a.x - dest.x) < 1 && Math.abs(a.y - dest.y) < 1) continue;
        this.walk(a, dest);
      }
    }
    walk(a, dest) {
      if (this.calm) { a.x = dest.x; a.y = dest.y; a.room = dest.room; a.path = []; return; }
      const ix = this.order.indexOf(a.id), lane = CORR.mid + ((ix % 9) - 4) * 11, off = (r) => ((ix % 5) - 2) * (ROOMS[r].yard ? 22 : 10);
      const from = a.room, pts = [];
      a.path = [];
      if (from !== dest.room) {
        pts.push({ x: ROOMS[from].door + off(from), y: inside(from) }, { x: ROOMS[from].door + off(from), y: lane });
        pts.push({ x: ROOMS[dest.room].door + off(dest.room), y: lane }, { x: ROOMS[dest.room].door + off(dest.room), y: inside(dest.room) });
      }
      pts.push({ x: dest.x, y: dest.y });
      let len = 0, px = a.x, py = a.y;
      for (const p of pts) { len += Math.hypot(p.x - px, p.y - py); px = p.x; py = p.y; }
      a.v = Math.max(280, len / 1.6);                     // every walk ends within ~1.6 s: the animation never holds the game back
      a.path = pts; a.room = dest.room;
    }
    moving(ids) { return (ids || Object.keys(this.agents)).some((id) => this.agents[id] && this.agents[id].path.length); }
    /** a free spot next to the resident `host`, inside `room`, for visitor number n */
    beside(host, room, n, taken) {
      const R = ROOMS[room].r, h = this.agents[host];
      const base = h && h.home.room === room ? h.home : { x: (R[0] + R[2]) / 2, y: (R[1] + R[3]) / 2 };
      // everyone who sits in this room (their home spot, also while walking back to it) and the visitors placed already
      const others = Object.values(this.agents).filter((o) => o.id !== host && o.home && o.home.room === room).map((o) => o.home);
      const near = (p, x, y, dx, dy) => Math.abs(p.x - x) < dx && Math.abs(p.y - y) < dy;
      const busy = (x, y) => (taken || []).some((p) => near(p, x, y, 110, 60)) || others.some((p) => near(p, x, y, 56, 48)) ||
        (h && near(base, x, y, 110, 60));
      const inside = (x, y) => x >= R[0] + 40 && x <= R[2] - 40 && y >= R[1] + 60 && y <= R[3] - 40;
      for (const dy of [0, 90, -90, 150]) for (const dx of [-160, 160, -260, 260, -80, 80]) {       // the first free spot near the host
        const x = base.x + dx, y = base.y + dy;
        if (inside(x, y) && !busy(x, y)) return { room, x, y };
      }
      // a full room: the free point farthest from everybody, on a fine grid of the whole room
      let best = null, bestD = -1;
      const all = [...others, ...(taken || []), ...(h ? [base] : [])];
      for (let y = R[1] + 60; y <= R[3] - 40; y += 12) for (let x = R[0] + 40; x <= R[2] - 40; x += 12) {
        const d = Math.min(...all.map((p) => Math.hypot((p.x - x) / 1.4, p.y - y)), 1e9);
        if (d > bestD) { bestD = d; best = { room, x, y }; }
      }
      return best || { room, x: (R[0] + R[2]) / 2, y: (R[1] + R[3]) / 2 + 60 * n };
    }
    yardSpot(i) { const s = this.slotsOf("yard", this.order.length); return { room: "yard", x: s[i % s.length][0], y: s[i % s.length][1] }; }   // room for everyone at a gathering
    roomOf(aid) { const a = this.agents[aid]; return a ? a.room : null; }
    homeOf(aid) { const a = this.agents[aid]; return a ? a.home.room : null; }

    // ---------------------------------------------------------------- camera
    look(room, affected) {
      const lit = new Set((affected || []).filter((r) => ROOMS[r]));
      for (const [key, f] of Object.entries(this.floors)) {
        f.classList.toggle("focus", key === room); this.labels[key].classList.toggle("focus", key === room);
        f.classList.toggle("affected", lit.has(key)); this.labels[key].classList.toggle("affected", lit.has(key));
      }
      const show = [room, ...lit].filter((r) => r && ROOMS[r]);       // the camera keeps every affected room in view
      if (show.length) {
        const m = 80, xs = show.flatMap((r) => [ROOMS[r].r[0], ROOMS[r].r[2]]), ys = show.flatMap((r) => [ROOMS[r].r[1], ROOMS[r].r[3]]);
        const x1 = Math.min(...xs), y1 = Math.min(...ys), x2 = Math.max(...xs), y2 = Math.max(...ys);
        this.target = { x: x1 - m, y: y1 - m, w: x2 - x1 + 2 * m, h: y2 - y1 + 2 * m };
      } else this.target = { x: 0, y: 0, w: 1200, h: 760 };
      this.fit();
    }
    fit() {
      if (!this.target) return;
      const box = this.svg.getBoundingClientRect(); if (!box.width) return;
      const A = box.width / box.height, t = { ...this.target };
      if (t.w / t.h < A) { const w = t.h * A; t.x -= (w - t.w) / 2; t.w = w; } else { const h = t.w / A; t.y -= (h - t.h) / 2; t.h = h; }
      this.cam = { from: { ...this.vb }, to: t, t0: performance.now(), dur: this.calm ? 0 : 900 };
    }

    // room names: never wider than their room (long names shrink instead of running into the next room)
    fitLabels() {
      this.labelsFitted = true;
      for (const [key, t] of Object.entries(this.labels)) {
        const [x1, , x2] = ROOMS[key].r, room = (x2 - x1) * 0.88;
        t.style.fontSize = "";
        let L = 0; try { L = t.getComputedTextLength(); } catch (e) { L = 0; }
        if (L > room) t.style.fontSize = (30 * this.k * room / L).toFixed(2) + "px";
      }
    }

    // ---------------------------------------------------------------- frame
    frame(t) {
      const dt = Math.min(0.1, (t - this.last) / 1000); this.last = t;
      if (this.cam) {
        const p = this.cam.dur ? Math.min(1, (t - this.cam.t0) / this.cam.dur) : 1, e = p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2;
        for (const k of ["x", "y", "w", "h"]) this.vb[k] = this.cam.from[k] + (this.cam.to[k] - this.cam.from[k]) * e;
        this.svg.setAttribute("viewBox", `${this.vb.x} ${this.vb.y} ${this.vb.w} ${this.vb.h}`);
        if (p >= 1) this.cam = null;
      }
      // marks and names keep a fixed screen size (readable on a projector). When the whole map is drawn small (a phone, or a
      // wide but short window) they shrink with it, measured by the map's real drawn size, so they never outgrow the rooms.
      const box = this.svg.getBoundingClientRect();
      const P = box.width ? box.width / this.vb.w : 1;                       // screen px per map unit, at the camera's zoom now
      const fit = Math.max(0.3, Math.min(1, P / 0.85)) * 0.72;               // 0.72: a smaller display; marks never outgrow the rooms
      const k = box.width ? (this.vb.w / box.width) * fit : 1;
      if (Math.abs(k - this.k) > 1e-4 || !this.labelsFitted) { this.svg.style.setProperty("--k", k); this.k = k; this.fitLabels(); }
      for (const a of Object.values(this.agents)) {
        if (a.path.length) {
          const p = a.path[0], dx = p.x - a.x, dy = p.y - a.y, d = Math.hypot(dx, dy), v = (a.v || 280) * dt;
          if (d <= v) { a.x = p.x; a.y = p.y; a.path.shift(); } else { a.x += (dx / d) * v; a.y += (dy / d) * v; }
        }
        a.m += (a.mt - a.m) * Math.min(1, dt * 8);
        a.g.setAttribute("transform", `translate(${a.x.toFixed(1)},${a.y.toFixed(1)}) scale(${k.toFixed(4)})`);
        a.fig.setAttribute("transform", `scale(${a.m.toFixed(3)})`);
        a.pill.setAttribute("transform", `translate(0,${(27 * a.m + 22).toFixed(1)})`);
        a.vote.setAttribute("transform", `translate(${(-27 * a.m - 14).toFixed(1)},${(-18 * a.m).toFixed(1)})`);
      }
      for (const l of this.links) {
        const A = this.agents[l.a], B = this.agents[l.b];
        const show = A.room === B.room && !A.path.length && !B.path.length && !A.g.classList.contains("dim") && !B.g.classList.contains("dim");
        l.line.style.display = show ? "" : "none";            // an alliance line only where both stand together, in focus
        l.line.setAttribute("x1", A.x); l.line.setAttribute("y1", A.y); l.line.setAttribute("x2", B.x); l.line.setAttribute("y2", B.y);
      }
      if (this.onFrame) this.onFrame();
      requestAnimationFrame((tt) => this.frame(tt));
    }
    /** an agent's head, in pixels inside the map box */
    headOf(aid) {
      const a = this.agents[aid]; if (!a) return null;
      return { x: (a.x - this.vb.x) / this.k, y: (a.y - this.vb.y) / this.k - 30 * a.m };
    }
  }
  window.SeminarMap = SeminarMap;
  SeminarMap.setLayout = setLayout;
  if (window.SEMINAR_LAYOUT) setLayout(window.SEMINAR_LAYOUT);
  window.SEMINAR = { ROOMS, ROLE_STYLE, ROLE_ROOM };
})();
