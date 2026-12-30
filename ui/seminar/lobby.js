/* The start of a real seminar room: entry (no roles), the questionnaire, the waiting screen, and the elections with the
   roles revealed after each round. The server decides everything; this page only shows it. Agent text: textContent only. */
(function () {
  "use strict";
  const code = (location.pathname.match(/\/room\/([A-Za-z0-9]+)/) || [])[1];
  if (!code) return;
  const KEY = (location.hash.match(/key=([^&]+)/) || [])[1] || "";
  const AUTH = KEY ? { Authorization: "Bearer " + decodeURIComponent(KEY) } : {};
  const $ = (s) => document.querySelector(s);
  const h = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };

  const root = h("section", "lobby"); root.id = "lobby";
  document.body.appendChild(root);
  document.body.classList.add("in-lobby");
  window.SEMINAR_LOBBY = { active: true };

  async function api(path, body, admin) {
    const r = await fetch(path, { method: body === undefined ? "GET" : "POST", headers: { "Content-Type": "application/json", ...(admin ? AUTH : {}) },
                                  body: body === undefined ? undefined : JSON.stringify(body) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "הפעולה נכשלה");
    return d;
  }

  // ------------------------------------------------------------------ forms (built once)
  const forms = h("div", "lobby-forms");
  function form(title, fields, button, send) {
    const f = h("form", "box"); f.appendChild(h("h3", "", title));
    const inputs = {};
    for (const [name, label, ph] of fields) {
      const l = h("label", "", label); const i = h("input"); i.name = name; i.placeholder = ph || ""; i.autocomplete = "off"; i.dir = name === "name" ? "rtl" : "ltr";
      if (name === "token") i.type = "password";
      if (name === "name") { i.setAttribute("list", "roster-names"); i.placeholder = "השם המלא שלך, מהרשימה"; }
      l.appendChild(i); f.appendChild(l); inputs[name] = i;
    }
    const b = h("button", "primary", button); b.type = "submit"; f.appendChild(b);
    const msg = h("p", "msg"); f.appendChild(msg);
    f.addEventListener("submit", async (e) => {
      e.preventDefault(); msg.className = "msg"; msg.textContent = "שולחת…";
      const body = Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.value.trim()]));
      try { await send(body); msg.className = "msg ok"; msg.textContent = "התקבל ✓"; if (inputs.token) inputs.token.value = ""; refresh(); loadRoster(); }
      catch (err) { msg.className = "msg bad"; msg.textContent = err.message; }
    });
    return f;
  }
  forms.appendChild(form("חיבור הסוכנת לזירה", [["name", "שם הסוכנת"], ["url", "הקישור של הסוכנת", "https://…vercel.app"],
                                                ["token", "AGENT_TOKEN"], ["questionnaire", "קוד השאלון (אפשר גם אחר כך)", "A…-…"]],
                         "חיבור", (b) => api(`/api/rooms/${code}/agents`, b)));
  forms.appendChild(form("כבר מחוברת? שליחת קוד השאלון", [["name", "שם הסוכנת"], ["token", "AGENT_TOKEN"], ["questionnaire", "קוד השאלון", "A…-…"]],
                         "שליחת הקוד", (b) => api(`/api/rooms/${code}/seminar/questionnaire`, b)));
  // the participants' list (if the lecturer set one): pick your full name; the arena accepts only names from it
  const roster = h("datalist"); roster.id = "roster-names"; forms.appendChild(roster);
  async function loadRoster() {
    try {
      const d = await api(`/api/rooms/${code}/seminar/roster`);
      roster.replaceChildren(...d.names.map((n) => { const o = document.createElement("option"); o.value = n; return o; }));
    } catch (e) { /* no list: any name */ }
  }
  loadRoster();
  const qlink = h("p", "qlink"); qlink.appendChild(document.createTextNode("עוד לא מילאת את השאלון? "));
  const a = h("a", "", "לשאלון האופי (25 שאלות)"); a.href = "/seminar/questionnaire"; a.target = "_blank"; a.rel = "noopener"; qlink.appendChild(a);
  qlink.appendChild(document.createTextNode(" — אפשר לשמור את הדף ולענות בלי אינטרנט. בסוף מופיע קוד שמדביקים כאן."));
  forms.appendChild(qlink);

  // ------------------------------------------------------------------ admin bar
  let adminBar = null;
  if (KEY) {
    adminBar = h("div", "box admin");
    adminBar.appendChild(h("h3", "", "המארגנת"));
    const exp = h("input"); exp.type = "number"; exp.min = 1; exp.max = 24; exp.id = "lobby-expected";
    const lab = h("label", "", "כמה משתתפות צפויות"); lab.appendChild(exp);
    const setb = h("button", "", "עדכון"); setb.type = "button";
    setb.onclick = () => api(`/api/rooms/${code}/seminar/expected`, { expected: Number(exp.value) }, true).then(refresh, (e) => say(e.message));
    const start = h("button", "primary", "פתיחת ההצבעה"); start.type = "button"; start.id = "lobby-start";
    start.onclick = () => api(`/api/rooms/${code}/start`, {}, true).then(() => { say("ההצבעה נפתחה"); refresh(); }, (e) => say(e.message));
    const why = h("p", "msg"); why.id = "lobby-why";
    function say(t) { why.textContent = t; }
    adminBar.append(lab, setb, start, why);
  }

  // ------------------------------------------------------------------ the drive loop (admin page only)
  let driving = false;
  async function drive() {
    if (!KEY || driving) return; driving = true;
    try { while (true) { const s = await api(`/api/rooms/${code}/step`, {}, true); if (s.status !== "running") break;
                         await new Promise((r) => setTimeout(r, 700)); if (document.hidden) continue; } }
    catch (e) { /* the next refresh retries */ } finally { driving = false; }
  }

  // ------------------------------------------------------------------ render
  let last = null;
  function render(v) {
    last = v;
    const q = v.questionnaire, agents = Object.values(v.agents);
    root.replaceChildren();
    const head = h("header", "lobby-head");
    const status = v.status === "lobby" ? (q.ready ? "כולן סיימו את השאלון. ההצבעה תיפתח בקרוב" : "כניסה ושאלון האופי")
                 : v.phase.key === "elections" ? "בחירות לתפקידים" : v.phase.title;
    head.appendChild(h("h1", "", status));
    head.appendChild(h("p", "code", "קוד הזירה: " + v.code));
    root.appendChild(head);

    if (v.status === "lobby") {
      const big = h("div", "progress-big");
      big.appendChild(h("b", "", `${q.done} מתוך ${q.expected}`));
      big.appendChild(h("span", "", "סיימו את שאלון האופי"));
      const bar = h("div", "bar"); const fill = h("i"); fill.style.width = (q.expected ? 100 * q.done / q.expected : 0) + "%"; bar.appendChild(fill); big.appendChild(bar);
      big.appendChild(h("p", q.missing ? "wait" : "ready", q.missing ? `עוד ${q.missing} לא סיימו. ההצבעה נפתחת רק כשכולן מסיימות.` : "כולן סיימו ✓"));
      root.appendChild(big);
    }

    const list = h("ul", "people");
    for (const x of agents) {
      const li = h("li", x.status !== "online" ? "off" : "");
      li.appendChild(h("b", "", x.name));
      const role = x.roles.length ? x.roles.join(", ") : "בלי תפקיד";
      li.appendChild(h("span", x.roles.length ? "role got" : "role", role));
      if (v.status === "lobby") li.appendChild(h("span", x.questionnaire_done ? "q done" : "q", x.questionnaire_done ? "✓ סיימה את השאלון" : "⌛ ממלאת שאלון"));
      list.appendChild(li);
    }
    for (let k = agents.length; k < q.expected && v.status === "lobby"; k++) list.appendChild(h("li", "empty", "ממתינות להצטרפות…"));
    root.appendChild(list);

    if (v.status !== "lobby") {                       // elections: each round's result, revealed as it closes
      const res = (v.log || []).filter((e) => e.kind === "result" || (e.kind === "election" && /^סבב בחירות/.test(e.text)));
      const box = h("ul", "rounds");
      for (const e of res) box.appendChild(h("li", e.kind === "result" ? "won" : "round", e.text));
      if (!res.length) box.appendChild(h("li", "round", "הבחירות מתחילות…"));
      root.appendChild(box);
      root.appendChild(h("p", "note", "התפקידים נחשפים בסוף כל סבב. ציון = 50% התאמה לפי השאלון + 50% מהקולות."));
    } else {
      root.appendChild(forms);
    }
    if (adminBar && v.status === "lobby") {
      root.appendChild(adminBar);
      const exp = $("#lobby-expected"); if (document.activeElement !== exp) exp.value = q.expected;
      const st = $("#lobby-start"); st.disabled = !q.ready;
      if (!q.ready) $("#lobby-why").textContent = q.waiting_for.length ? "עוד לא סיימו: " + q.waiting_for.join(", ") : `ממתינות ל-${q.missing} משתתפות נוספות`;
    }
    if (v.status === "running" || v.status === "paused") drive();
    const toMap = !["lobby", "intro", "announce", "missions", "elections"].includes(v.phase.key) || v.status === "finished";
    if (toMap) { root.remove(); document.body.classList.remove("in-lobby"); window.SEMINAR_LOBBY.active = false;
                 window.dispatchEvent(new CustomEvent("seminar:map", { detail: v })); return false; }
    return true;
  }

  async function refresh() {
    try { const v = await api(`/api/rooms/${code}`, undefined, true); return render(v); } catch (e) { return true; }
  }
  (async function loop() { if (await refresh() !== false) setTimeout(loop, 2000); })();
})();
