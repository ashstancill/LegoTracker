/* LegoTracker frontend — plain JS, no build step. */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const STATUS = {
  boxed: { label: "Boxed", hint: "Sealed / new" },
  unboxed: { label: "Unboxed", hint: "Opened, not out" },
  displayed: { label: "Displayed", hint: "Built & on show" },
  storage: { label: "In storage", hint: "Bagged / boxed away" },
};
const ICON = {
  plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
  search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
  refresh: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M21 12a9 9 0 1 1-2.6-6.4M21 4v5h-5"/></svg>',
  gear: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
  x: '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg>',
  grid: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>',
  list: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/></svg>',
  brick: '<svg viewBox="0 0 64 64" fill="currentColor"><rect x="4" y="22" width="56" height="34" rx="5"/><rect x="10" y="10" width="16" height="14" rx="4"/><rect x="38" y="10" width="16" height="14" rx="4"/></svg>',
};

const S = {
  state: null, settings: {}, sets: [], tags: [], stats: null, refresh: null,
  view: JSON.parse(localStorageGet("lt.view") || "null") || {
    q: "", status: "all", theme: "", tag: "", retired: "", sort: "theme", group: "theme", layout: "grid", groupLayout: "compact", size: 210,
  },
};
function localStorageGet(k) { try { return localStorage.getItem(k); } catch { return null; } }
function saveView() { try { localStorage.setItem("lt.view", JSON.stringify(S.view)); } catch {} }

/* ---------------- api ---------------- */
async function api(path, opts = {}) {
  const o = { headers: {}, ...opts };
  if (o.body && !(o.body instanceof FormData)) { o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(o.body); }
  const r = await fetch("/api" + path, o);
  if (r.status === 401 && !path.startsWith("/auth")) { S.state.authed = false; render(); throw new Error("Not logged in"); }
  const ct = r.headers.get("content-type") || "";
  const data = ct.includes("json") ? await r.json() : await r.text();
  if (!r.ok) throw new Error((data && data.detail) || r.statusText);
  return data;
}
function toast(msg) { const t = $("#toast"); t.textContent = msg; t.classList.add("show"); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("show"), 2600); }

const sym = () => S.settings.symbol || "£";
function fmt(v, opts = {}) {
  if (v === null || v === undefined || v === "") return "—";
  const n = Number(v);
  const digits = opts.round || Math.abs(n) >= 1000 ? 0 : 2;
  return (n < 0 ? "−" : "") + sym() + Math.abs(n).toLocaleString("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}
const fmtN = (v) => (v === null || v === undefined ? "—" : Number(v).toLocaleString("en-GB"));
function delta(value, spent) {
  if (value === null || value === undefined) return "";
  const d = value - (spent || 0);
  const pct = spent ? Math.round((d / spent) * 100) : null;
  const cls = d >= 0 ? "good" : "bad";
  return `<span class="delta ${cls}">${d >= 0 ? "+" : "−"}${fmt(Math.abs(d), { round: true }).replace(/^−/, "")}${pct !== null ? ` (${pct >= 0 ? "+" : ""}${pct}%)` : ""}</span>`;
}

/* ---------------- boot ---------------- */
function showVersion() {
  const v = S.state || {};
  $("#ver").innerHTML = `<a href="https://github.com/ashstancill/LegoTracker/commits/main" target="_blank" rel="noopener">LegoTracker v${esc(v.version || "?")}${v.build ? ` · ${esc(v.build)}` : ""}</a>`;
}
async function boot() {
  S.state = await api("/state");
  showVersion();
  if (S.state.authed && S.state.setup_done) await loadAll();
  render();
  setInterval(() => S.state?.authed && S.state.setup_done && pollRefresh(true), 60000);
}
async function loadAll() {
  [S.settings, S.sets, S.tags, S.stats, S.refresh] = await Promise.all([
    api("/settings"), api("/sets"), api("/tags"), api("/stats"), api("/refresh-status"),
  ]);
  if (S.refresh.running) pollRefresh();
}
async function reload() {
  [S.sets, S.tags, S.stats] = await Promise.all([api("/sets"), api("/tags"), api("/stats")]);
  renderMain();
}

function render() {
  const app = $("#app");
  if (!S.state.authed) return renderLogin(app);
  if (!S.state.setup_done) return renderWizard(app);
  app.innerHTML = `
    <header class="topbar">
      <div class="brand"><img src="/static/icon.svg" alt=""><span>LegoTracker</span><small id="cname"></small></div>
      <div class="spacer"></div>
      <button class="btn ghost" id="b-refresh" title="Update values">${ICON.refresh}<span class="hide-sm">Update values</span></button>
      <button class="btn ghost" id="b-settings" title="Settings">${ICON.gear}<span class="hide-sm">Settings</span></button>
      <button class="btn primary" id="b-add" title="Add set (N)">${ICON.plus}<span class="hide-sm">Add set</span></button>
    </header>
    <main id="main"></main>`;
  $("#b-add").onclick = () => openAdd();
  $("#b-settings").onclick = () => openSettings();
  $("#b-refresh").onclick = startRefreshAll;
  document.onkeydown = (e) => {
    if (e.key === "Escape") closeModal();
    if ((e.key === "n" || e.key === "a") && !e.ctrlKey && !e.metaKey && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName) && !$("#modal-root").innerHTML) { e.preventDefault(); openAdd(); }
  };
  renderMain();
}

/* ---------------- login ---------------- */
function renderLogin(app) {
  app.innerHTML = `<div class="center"><form class="wiz" style="max-width:380px" id="login">
    <div class="wiz-head"><img src="/static/icon.svg" alt=""><h1>LegoTracker</h1><p>Enter the password to continue.</p></div>
    <div class="wiz-body"><div class="field s6"><input type="password" id="pw" placeholder="Password" autofocus></div><div id="lerr"></div></div>
    <div class="wiz-foot"><div class="spacer"></div><button class="btn primary">Log in</button></div></form></div>`;
  $("#login").onsubmit = async (e) => {
    e.preventDefault();
    try { await api("/auth/login", { method: "POST", body: { password: $("#pw").value } }); S.state = await api("/state"); if (S.state.setup_done) await loadAll(); render(); }
    catch (err) { $("#lerr").innerHTML = `<div class="note err">${esc(err.message)}</div>`; }
  };
}

/* ---------------- wizard ---------------- */
function renderWizard(app) {
  const w = { step: 0, collection_name: "My LEGO", region: "UK", password: "", imported: null };
  const steps = [
    () => `<div class="wiz-head"><img src="/static/icon.svg" alt=""><h1>Welcome to LegoTracker</h1><p>Track your sets, what you paid and what they're worth now. This takes about a minute.</p></div>
      <div class="wiz-body form">
        <div class="field s6"><label>Collection name</label><input id="w-name" value="${esc(w.collection_name)}"></div>
        <div class="field s6"><label>Region (sets the currency and which RRP to use)</label>
          <select id="w-region">${Object.entries({ UK: "United Kingdom (£)", US: "United States ($)", EU: "Europe (€)", CA: "Canada ($)", AU: "Australia ($)" }).map(([k, v]) => `<option value="${k}" ${w.region === k ? "selected" : ""}>${v}</option>`).join("")}</select></div>
      </div>`,
    () => `<div class="wiz-head"><h1>Connect data sources</h1><p>All optional, all free. Add these and typing a set number will fill everything in for you. You can add them later in Settings.</p></div>
      <div class="wiz-body">${providerBlocks(w)}</div>`,
    () => `<div class="wiz-head"><h1>Bring your sets in</h1><p>Import a spreadsheet (CSV) with columns like Set Number, Title, Theme, Pieces, RRP, Value, Released, Retired?, Storage Box, # Bags. Or skip this and add sets one by one.</p></div>
      <div class="wiz-body"><label class="drop" id="w-drop"><input type="file" accept=".csv,text/csv" hidden id="w-file">
        ${w.imported ? `<b class="good">Imported ${w.imported.added} sets</b>${w.imported.skipped ? ` (${w.imported.skipped} already there)` : ""}` : "<b>Choose a CSV file</b> or drop it here"}</label>
        <p class="src" style="margin-top:10px">Sets with a storage box number go to <b>In storage</b> tagged "Box N"; the rest start as <b>Displayed</b>. You can change any of them later.</p></div>`,
    () => `<div class="wiz-head"><h1>Password</h1><p>Optional. Leave blank if it only lives on your home network.</p></div>
      <div class="wiz-body form">${S.state.password_from_env ? '<div class="note s6 field">A password is already set with the APP_PASSWORD environment variable.</div>' :
        `<div class="field s6"><label>Password</label><input type="password" id="w-pw" value="${esc(w.password)}" autocomplete="new-password"></div>`}</div>`,
  ];
  const draw = () => {
    app.innerHTML = `<div class="center"><div class="wiz">${steps[w.step]()}
      <div class="wiz-foot"><div class="dots">${steps.map((_, i) => `<i class="${i === w.step ? "on" : ""}"></i>`).join("")}</div><div class="spacer"></div>
      ${w.step ? '<button class="btn ghost" id="w-back">Back</button>' : ""}
      <button class="btn primary" id="w-next">${w.step === steps.length - 1 ? "Finish" : "Next"}</button></div></div></div>`;
    const collect = () => {
      if ($("#w-name")) w.collection_name = $("#w-name").value;
      if ($("#w-region")) w.region = $("#w-region").value;
      if ($("#k-brickset")) Object.assign(w, readKeys(app));
      if ($("#w-pw")) w.password = $("#w-pw").value;
    };
    wireProviderTests(app, () => ({}));
    $("#w-back") && ($("#w-back").onclick = () => { collect(); w.step--; draw(); });
    $("#w-next").onclick = async () => {
      collect();
      if (w.step === 1) await api("/settings", { method: "PUT", body: { region: w.region, ...pickKeys(w) } });
      if (w.step < steps.length - 1) { w.step++; return draw(); }
      const body = { collection_name: w.collection_name, region: w.region, ...pickKeys(w) };
      if (w.password) body.password = w.password;
      await api("/setup", { method: "POST", body });
      S.state = await api("/state");
      await loadAll(); render();
      if (S.settings.value_source_active && S.sets.length) toast("Fetching current values in the background…"), startRefreshAll();
    };
    const file = $("#w-file");
    if (file) {
      const doImport = async (f) => {
        const fd = new FormData(); fd.append("file", f);
        try { w.imported = await api("/import/csv", { method: "POST", body: fd }); draw(); } catch (e) { toast(e.message); }
      };
      file.onchange = () => file.files[0] && doImport(file.files[0]);
      const drop = $("#w-drop");
      drop.ondragover = (e) => { e.preventDefault(); drop.classList.add("over"); };
      drop.ondragleave = () => drop.classList.remove("over");
      drop.ondrop = (e) => { e.preventDefault(); drop.classList.remove("over"); e.dataTransfer.files[0] && doImport(e.dataTransfer.files[0]); };
    }
  };
  draw();
}

const KEY_FIELDS = ["key_brickeconomy", "key_brickset", "key_rebrickable", "key_bl_consumer_key", "key_bl_consumer_secret", "key_bl_token", "key_bl_token_secret"];
function readKeys(root) { const o = {}; KEY_FIELDS.forEach((k) => { const el = $(`#${k}`, root); if (el) o[k] = el.value.trim(); }); return o; }
function pickKeys(w) { return Object.fromEntries(KEY_FIELDS.filter((k) => k in w).map((k) => [k, w[k]])); }

function providerBlocks(vals, masked = false) {
  const badge = (on) => (masked ? `<span class="badge ${on ? "on" : ""}">${on ? "Connected" : "Not set"}</span>` : "");
  const inp = (k, ph) => `<input id="${k}" placeholder="${ph}" value="${esc(vals[k] || "")}" autocomplete="off" spellcheck="false">`;
  const bl = `<div class="provider">
    <h4>BrickLink ${badge(vals.key_bricklink_set)} <span class="badge">Values</span></h4>
    <p>Market values from BrickLink's price guide: the average sold price over the last 6 months, new and used, in your currency. Free with a BrickLink account.
      <a href="https://www.bricklink.com/v2/api/register_consumer.page" target="_blank" rel="noopener">Register for API access ↗</a><br>
      <span class="src">Under <b>Access Tokens</b>, add a token for your server's <b>public</b> IP address (BrickLink only accepts calls from it), then copy all four values here.</span></p>
    <div class="form">
      <div class="field">${inp("key_bl_consumer_key", "Consumer key")}</div><div class="field">${inp("key_bl_consumer_secret", "Consumer secret")}</div>
      <div class="field">${inp("key_bl_token", "Token value")}</div><div class="field">${inp("key_bl_token_secret", "Token secret")}</div>
    </div>
    <div style="margin-top:8px"><button class="btn small" data-test="bricklink" type="button">Test</button> <span class="src" id="t-bricklink"></span></div></div>`;
  const P = [
    ["brickset", "Brickset", "Names, theme and subtheme, piece counts, regional RRP, retired status and box images. Free key from your Brickset account.", "https://brickset.com/tools/webservices/requestkey"],
    ["rebrickable", "Rebrickable", "A backup for names, pieces, year and images, and good for promos and GWPs. Free.", "https://rebrickable.com/api/"],
    ["brickeconomy", "BrickEconomy", "An alternative value source. Its API needs BrickEconomy <b>Premium</b> (paid) and allows 100 calls a day. Leave it blank if you use BrickLink.", "https://www.brickeconomy.com/api-reference"],
  ];
  return bl + P.map(([id, name, desc, url]) => `<div class="provider">
    <h4>${name} ${badge(vals[`key_${id}_set`])}${id === "brickeconomy" ? ' <span class="badge">Values</span>' : ""}</h4>
    <p>${desc} <a href="${url}" target="_blank" rel="noopener">Get a key ↗</a></p>
    <div class="keyrow field">${inp(`key_${id}`, "API key")}
    <button class="btn small" data-test="${id}" type="button">Test</button></div><div class="src" id="t-${id}"></div></div>`).join("");
}
function wireProviderTests(root) {
  $$("[data-test]", root).forEach((b) => (b.onclick = async () => {
    const id = b.dataset.test, out = $(`#t-${id}`);
    out.textContent = "Testing…";
    const body = id === "bricklink"
      ? { provider: id, keys: Object.fromEntries(["consumer_key", "consumer_secret", "token", "token_secret"].map((x) => [x, $(`#key_bl_${x}`, root).value.trim()])) }
      : { provider: id, key: $(`#key_${id}`, root).value.trim() };
    const r = await api("/settings/test-key", { method: "POST", body });
    out.innerHTML = `<span class="${r.ok ? "good" : "bad"}">${r.ok ? "✓" : "✗"} ${esc(r.message)}</span>`;
  }));
}

/* ---------------- main view ---------------- */
function filtered() {
  const v = S.view, q = v.q.trim().toLowerCase();
  let rows = S.sets.filter((s) => {
    if (v.status !== "all" && s.status !== v.status) return false;
    if (v.theme && s.theme !== v.theme) return false;
    if (v.tag && !s.tags.some((t) => String(t.id) === v.tag)) return false;
    if (v.retired === "yes" && s.retired !== true) return false;
    if (v.retired === "no" && s.retired === true) return false;
    if (q && !`${s.set_number} ${s.title} ${s.theme} ${s.subtheme} ${s.tags.map((t) => t.name).join(" ")} ${s.notes}`.toLowerCase().includes(q)) return false;
    return true;
  });
  const by = {
    theme: (a, b) => (a.theme || "~").localeCompare(b.theme || "~") || (a.subtheme || "").localeCompare(b.subtheme || "") || a.title.localeCompare(b.title),
    title: (a, b) => a.title.localeCompare(b.title),
    number: (a, b) => a.set_number.localeCompare(b.set_number, undefined, { numeric: true }),
    value: (a, b) => (b.value ?? -1) - (a.value ?? -1),
    spent: (a, b) => (b.spent ?? 0) - (a.spent ?? 0),
    gain: (a, b) => ((b.value ?? b.spent) - b.spent) - ((a.value ?? a.spent) - a.spent),
    gainpct: (a, b) => pct(b) - pct(a),
    pieces: (a, b) => (b.pieces ?? 0) - (a.pieces ?? 0),
    year: (a, b) => (b.year ?? 0) - (a.year ?? 0) || a.title.localeCompare(b.title),
    added: (a, b) => (b.added || "").localeCompare(a.added || ""),
  };
  return rows.sort(by[v.sort] || by.theme);
}
const pct = (s) => (s.value == null || !s.spent ? -1e9 : (s.value - s.spent) / s.spent);

function groupKey(s) {
  switch (S.view.group) {
    case "theme": return s.theme || "No theme";
    case "status": return STATUS[s.status]?.label || s.status;
    case "tag": return s.tags.length ? s.tags.map((t) => t.name).join(", ") : "Untagged";
    case "year": return String(s.year || "Unknown");
    case "retired": return s.retired === true ? "Retired" : s.retired === false ? "Available" : "Unknown";
    default: return "";
  }
}

function sparkline(points, color = "var(--accent)") {
  if (!points || points.length < 2) return "";
  const w = 200, h = 40, min = Math.min(...points), max = Math.max(...points), span = max - min || 1;
  const xy = points.map((p, i) => [(i / (points.length - 1)) * w, h - 3 - ((p - min) / span) * (h - 6)]);
  const d = xy.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join("");
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><path d="${d}L${w},${h}L0,${h}Z" fill="${color}" opacity=".1"/><path d="${d}" fill="none" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>`;
}

function renderMain() {
  const main = $("#main");
  if (!main) return;
  $("#cname").textContent = S.settings.collection_name ? `· ${S.settings.collection_name}` : "";
  document.documentElement.style.setProperty("--card-min", S.view.size + "px");
  const st = S.stats, v = S.view;
  const gain = st.value - st.valued_spent;
  const hist = (st.history || []).map((h) => h.total_value);
  const themes = [...new Set(S.sets.map((s) => s.theme).filter(Boolean))].sort();
  const counts = Object.fromEntries(Object.keys(STATUS).map((k) => [k, S.sets.filter((s) => s.status === k).length]));
  const rows = filtered();

  const rf = S.refresh;
  main.innerHTML = `
    ${rf && rf.running ? `<div class="refresh-banner">${ICON.refresh.replace("<svg", '<svg class="spin" width="16"')}<span>Updating values… ${rf.done}/${rf.total}</span><div class="progress"><i style="width:${rf.total ? (rf.done / rf.total) * 100 : 0}%"></i></div></div>` : ""}
    <section class="stats">
      <div class="stat"><div class="label">Sets</div><div class="value num">${fmtN(st.sets)}</div><div class="sub">${counts.boxed} boxed · ${counts.displayed} displayed</div></div>
      <div class="stat"><div class="label">Pieces</div><div class="value num">${fmtN(st.pieces)}</div><div class="sub">${st.sets ? fmtN(Math.round(st.pieces / st.sets)) : 0} per set on average</div></div>
      <div class="stat"><div class="label">Spent</div><div class="value num">${fmt(st.spent, { round: true })}</div><div class="sub">RRP, or what you actually paid</div></div>
      <div class="stat"><div class="label">Worth now</div><div class="value num">${fmt(st.value, { round: true })}</div><div class="sub">${st.valued_sets}/${st.sets} sets valued</div>${sparkline(hist)}</div>
      <div class="stat wide"><div class="label">Gain</div><div class="value num ${gain >= 0 ? "good" : "bad"}">${gain >= 0 ? "+" : "−"}${fmt(Math.abs(gain), { round: true })}</div>
        <div class="sub">${st.valued_spent ? `${gain >= 0 ? "+" : ""}${Math.round((gain / st.valued_spent) * 100)}%` : ""}${st.valued_sets < st.sets ? ` across the ${st.valued_sets} valued sets` : ""}${S.settings.last_refresh ? ` · values updated ${esc(S.settings.last_refresh)}` : ""}</div></div>
    </section>
    <section class="toolbar">
      <div class="search">${ICON.search}<input id="f-q" placeholder="Search sets, numbers, tags…" value="${esc(v.q)}"></div>
      <div class="seg" id="f-status">
        <button data-s="all" class="${v.status === "all" ? "on" : ""}">All<span class="count">${S.sets.length}</span></button>
        ${Object.entries(STATUS).map(([k, o]) => `<button data-s="${k}" class="${v.status === k ? "on" : ""}">${o.label}<span class="count">${counts[k]}</span></button>`).join("")}
      </div>
      <select class="sel" id="f-theme"><option value="">All themes</option>${themes.map((t) => `<option ${v.theme === t ? "selected" : ""}>${esc(t)}</option>`).join("")}</select>
      ${S.tags.length ? `<select class="sel" id="f-tag"><option value="">All storage</option>${S.tags.map((t) => `<option value="${t.id}" ${v.tag === String(t.id) ? "selected" : ""}>${esc(t.name)} (${t.count})</option>`).join("")}</select>` : ""}
      <select class="sel" id="f-retired"><option value="">Retired + available</option><option value="yes" ${v.retired === "yes" ? "selected" : ""}>Retired only</option><option value="no" ${v.retired === "no" ? "selected" : ""}>Available only</option></select>
      <div class="spacer"></div>
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:nowrap"><span class="label">Sort</span>
      <select class="sel" id="f-sort">${Object.entries({ theme: "Theme", title: "Name", number: "Set number", value: "Value", spent: "Spent", gain: "Gain (£)", gainpct: "Gain (%)", pieces: "Pieces", year: "Year", added: "Recently added" }).map(([k, l]) => `<option value="${k}" ${v.sort === k ? "selected" : ""}>${l.replace("£", sym())}</option>`).join("")}</select>
      <span class="label">Group</span>
      <select class="sel" id="f-group">${Object.entries({ none: "None", theme: "Theme", status: "Status", tag: "Storage tag", year: "Year", retired: "Retired" }).map(([k, l]) => `<option value="${k}" ${v.group === k ? "selected" : ""}>${l}</option>`).join("")}</select>
      ${v.group !== "none" && v.layout === "grid" ? `<div class="seg" title="How groups are laid out"><button data-gl="compact" class="${(v.groupLayout || "compact") === "compact" ? "on" : ""}">Compact</button><button data-gl="rows" class="${v.groupLayout === "rows" ? "on" : ""}">Rows</button></div>` : ""}
      <label class="range hide-sm" title="Card size"><input type="range" id="f-size" min="160" max="320" step="10" value="${v.size}"></label>
      </div><div class="seg"><button data-l="grid" class="${v.layout === "grid" ? "on" : ""}" title="Grid">${ICON.grid.replace("<svg", '<svg width="16" height="16"')}</button><button data-l="list" class="${v.layout === "list" ? "on" : ""}" title="List">${ICON.list.replace("<svg", '<svg width="16" height="16"')}</button></div>
    </section>
    <section id="sets">${renderSets(rows)}</section>`;

  const upd = (k, val) => { v[k] = val; saveView(); renderMain(); };
  const q = $("#f-q");
  q.oninput = () => { v.q = q.value; saveView(); $("#sets").innerHTML = renderSets(filtered()); wireCards(); };
  $$("#f-status button").forEach((b) => (b.onclick = () => upd("status", b.dataset.s)));
  $("#f-theme").onchange = (e) => upd("theme", e.target.value);
  $("#f-tag") && ($("#f-tag").onchange = (e) => upd("tag", e.target.value));
  $("#f-retired").onchange = (e) => upd("retired", e.target.value);
  $("#f-sort").onchange = (e) => upd("sort", e.target.value);
  $("#f-group").onchange = (e) => upd("group", e.target.value);
  $("#f-size").oninput = (e) => { v.size = +e.target.value; saveView(); document.documentElement.style.setProperty("--card-min", v.size + "px"); };
  $$("[data-l]").forEach((b) => (b.onclick = () => upd("layout", b.dataset.l)));
  $$("[data-gl]").forEach((b) => (b.onclick = () => upd("groupLayout", b.dataset.gl)));
  wireCards();
}

function themeHue(t) { let h = 0; for (const c of String(t || "")) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h % 360; }
function phHTML(s) {
  const h = themeHue(s.theme);
  return `<div class="ph" style="--h:${h}">${ICON.brick}<span>${esc(s.set_number)}</span></div>`;
}
window.phSwap = (img, id) => { const s = S.sets.find((x) => x.id === id) || { set_number: "", theme: "" }; img.outerHTML = phHTML(s); };
function imgTag(s, cls = "") {
  return `<img class="${cls}" loading="lazy" src="/api/image/${s.id}?v=${encodeURIComponent(s.image_url || "")}" alt="" onerror="phSwap(this, ${s.id})">`;
}

function card(s) {
  const st = STATUS[s.status] || STATUS.displayed;
  const paidLabel = s.paid != null ? "Paid" : "RRP";
  return `<article class="card" data-id="${s.id}">
    <div class="img">${imgTag(s)}<span class="pill ${s.status}">${st.label}</span>${s.retired ? '<span class="ret">RETIRED</span>' : ""}</div>
    <div class="body">
      <div class="top"><span>#${esc(s.set_number)}</span><span>${s.year || ""}</span></div>
      <div class="title">${esc(s.title)}</div>
      <div class="theme">${esc(s.theme)}${s.subtheme ? ` › ${esc(s.subtheme)}` : ""} · ${fmtN(s.pieces)} pcs</div>
      ${s.tags.length ? `<div class="tags">${s.tags.map((t) => `<span class="tag">${esc(t.name)}</span>`).join("")}${s.bags ? `<span class="tag" style="opacity:.7">${s.bags} bag${s.bags == 1 ? "" : "s"}</span>` : ""}</div>` : ""}
      <div class="money num"><div><div class="k">${paidLabel}</div><div class="v">${fmt(s.spent)}</div></div>
        <div class="r"><div class="k">Worth</div><div class="v">${fmt(s.value)}</div>${delta(s.value, s.spent)}</div></div>
    </div></article>`;
}

function renderSets(rows) {
  if (!S.sets.length) return `<div class="empty">${ICON.brick.replace("<svg", '<svg width="60" style="color:var(--accent)"')}<h3>No sets yet</h3><p>Add your first set, or import a spreadsheet in Settings → Data.</p><button class="btn primary" onclick="openAdd()">${ICON.plus}Add set</button></div>`;
  if (!rows.length) return `<div class="empty"><h3>Nothing matches</h3><p>Try clearing a filter.</p></div>`;
  if (S.view.layout === "list") {
    return `<div class="list"><table><thead><tr><th></th><th>Set</th><th>Name</th><th>Theme</th><th class="r">Pieces</th><th class="r">Year</th><th>Status</th><th>Storage</th><th class="r">Spent</th><th class="r">Worth</th><th class="r">Gain</th></tr></thead><tbody>
      ${rows.map((s) => `<tr data-id="${s.id}"><td>${imgTag(s)}</td><td>${esc(s.set_number)}</td><td><b>${esc(s.title)}</b>${s.retired ? ' <span class="badge">Retired</span>' : ""}</td><td>${esc(s.theme)}${s.subtheme ? ` › ${esc(s.subtheme)}` : ""}</td>
      <td class="r num">${fmtN(s.pieces)}</td><td class="r">${s.year || ""}</td><td>${STATUS[s.status]?.label}</td><td>${s.tags.map((t) => `<span class="tag">${esc(t.name)}</span>`).join(" ")}</td>
      <td class="r num">${fmt(s.spent)}${s.paid != null ? "" : ' <span class="src">RRP</span>'}</td><td class="r num">${fmt(s.value)}</td><td class="r num">${delta(s.value, s.spent)}</td></tr>`).join("")}
      </tbody></table></div>`;
  }
  if (S.view.group === "none") return `<div class="grid">${rows.map(card).join("")}</div>`;
  const groups = new Map();
  rows.forEach((s) => { const k = groupKey(s); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(s); });
  let keys = [...groups.keys()];
  if (S.view.group === "year") keys.sort((a, b) => b.localeCompare(a));
  else if (S.view.group === "status") keys.sort((a, b) => Object.values(STATUS).findIndex((x) => x.label === a) - Object.values(STATUS).findIndex((x) => x.label === b));
  else if (S.view.sort === "theme" || S.view.group !== "theme") keys.sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
  const compact = (S.view.groupLayout || "compact") === "compact";
  return `<div class="groups ${compact ? "compact" : "rows"}">` + keys.map((k) => {
    const g = groups.get(k), vg = g.filter((s) => s.value != null), val = vg.reduce((a, s) => a + s.value, 0), sp = vg.reduce((a, s) => a + (s.spent || 0), 0);
    return `<div class="group" style="--cols:${Math.min(g.length, 6)}"><div class="group-head"><h2>${esc(k)}</h2><span class="meta num">${g.length} set${g.length === 1 ? "" : "s"} · ${vg.length ? `${fmt(val, { round: true })} ${delta(val, sp)}` : "no values yet"}${vg.length && vg.length < g.length ? ` <span class="src">(${vg.length} valued)</span>` : ""}</span></div><div class="grid">${g.map(card).join("")}</div></div>`;
  }).join("") + "</div>";
}
function wireCards() { $$("[data-id]", $("#sets")).forEach((el) => (el.onclick = () => openSet(+el.dataset.id))); }

/* ---------------- modals ---------------- */
function modal(html, cls = "") {
  $("#modal-root").innerHTML = `<div class="backdrop"><div class="modal ${cls}" role="dialog">${html}</div></div>`;
  const bd = $(".backdrop");
  bd.onmousedown = (e) => { if (e.target === bd) closeModal(); };
  $$(".x", bd).forEach((b) => (b.onclick = closeModal));
  return $(".modal");
}
function closeModal() { $("#modal-root").innerHTML = ""; }

function setForm(s) {
  const tagNames = (s.tags || []).map((t) => t.name);
  const paidOverride = s.paid != null;
  const valOverride = s.value_override != null;
  return `<div class="form" id="setform">
    <div class="status-pick">${Object.entries(STATUS).map(([k, o]) => `<button type="button" class="${k} ${s.status === k ? "on" : ""}" data-status="${k}">${o.label}<span>${o.hint}</span></button>`).join("")}</div>
    <div class="field s6" id="storage-field"><label>Storage tags <span class="src">Press Enter to add, e.g. "Box 3", "Loft", "Under bed"</span></label>
      <div class="chips" id="chips">${tagNames.map((n) => chip(n)).join("")}<input id="tag-in" placeholder="Add a tag…"></div>
      <div class="suggest" id="tag-suggest"></div></div>
    <div class="field s2"><label># Bags</label><input name="bags" type="number" step="0.5" min="0" value="${s.bags ?? ""}"></div>
    <div class="section-title">Set details</div>
    <div class="field s2"><label>Set number</label><input name="set_number" value="${esc(s.set_number || "")}"></div>
    <div class="field s4"><label>Title</label><input name="title" value="${esc(s.title || "")}" required></div>
    <div class="field"><label>Theme</label><input name="theme" list="dl-themes" value="${esc(s.theme || "")}"></div>
    <div class="field"><label>Subtheme</label><input name="subtheme" value="${esc(s.subtheme || "")}"></div>
    <div class="field s2"><label>Pieces</label><input name="pieces" type="number" value="${s.pieces ?? ""}"></div>
    <div class="field s2"><label>Released</label><input name="year" type="number" value="${s.year ?? ""}"></div>
    <div class="field s2"><label>Retired?</label><select name="retired"><option value="">Unknown</option><option value="1" ${s.retired === true ? "selected" : ""}>Yes</option><option value="0" ${s.retired === false ? "selected" : ""}>No</option></select></div>
    <div class="section-title">Money</div>
    <div class="field s2"><label>RRP (${sym()})</label><input name="rrp" type="number" step="0.01" value="${s.rrp ?? ""}"></div>
    <div class="field s4"><label class="check"><input type="checkbox" id="paid-toggle" ${paidOverride ? "checked" : ""}> I paid a different amount</label>
      <input name="paid" type="number" step="0.01" placeholder="Actually paid" value="${s.paid ?? ""}" ${paidOverride ? "" : "hidden"}>
      <span class="hint">Spent totals use this instead of RRP${paidOverride ? "" : " when ticked"}.</span></div>
    <div class="field s2"><label>Value new (${sym()})</label><input name="value_new" type="number" step="0.01" value="${s.value_new ?? ""}"></div>
    <div class="field s2"><label>Value used (${sym()})</label><input name="value_used" type="number" step="0.01" value="${s.value_used ?? ""}"></div>
    <div class="field s2"><label class="check"><input type="checkbox" id="val-toggle" ${valOverride ? "checked" : ""}> Fixed value</label>
      <input name="value_override" type="number" step="0.01" placeholder="Your value" value="${s.value_override ?? ""}" ${valOverride ? "" : "hidden"}>
      <span class="hint">Ignores API values</span></div>
    <div class="field s6"><label>Notes</label><textarea name="notes">${esc(s.notes || "")}</textarea></div>
    <div class="field s6"><label>Image URL <span class="src">(optional, filled in automatically when found)</span></label><input name="image_url" value="${esc(s.image_url || "")}"></div>
    <datalist id="dl-themes">${[...new Set(S.sets.map((x) => x.theme).filter(Boolean))].sort().map((t) => `<option value="${esc(t)}">`).join("")}</datalist>
  </div>`;
}
const chip = (n) => `<span class="tag" data-tag="${esc(n)}">${esc(n)}<button type="button" aria-label="Remove">×</button></span>`;

function wireForm(root, s) {
  let status = s.status || "displayed";
  const pick = $$("[data-status]", root);
  const storageField = $("#storage-field", root);
  const showStorage = () => (storageField.style.opacity = status === "storage" || $$("#chips .tag", root).length ? "1" : ".55");
  pick.forEach((b) => (b.onclick = () => { status = b.dataset.status; pick.forEach((x) => x.classList.toggle("on", x === b)); showStorage(); if (status === "storage") $("#tag-in", root).focus(); }));
  const chips = $("#chips", root), tin = $("#tag-in", root);
  const current = () => $$(".tag", chips).map((t) => t.dataset.tag);
  const suggest = () => {
    const have = current().map((x) => x.toLowerCase()), q = tin.value.trim().toLowerCase();
    $("#tag-suggest", root).innerHTML = S.tags.filter((t) => !have.includes(t.name.toLowerCase()) && (!q || t.name.toLowerCase().includes(q))).slice(0, 12)
      .map((t) => `<button type="button" data-add="${esc(t.name)}">+ ${esc(t.name)}</button>`).join("");
    $$("[data-add]", root).forEach((b) => (b.onclick = () => addTag(b.dataset.add)));
  };
  const addTag = (n) => {
    n = n.trim(); if (!n || current().some((x) => x.toLowerCase() === n.toLowerCase())) return;
    tin.insertAdjacentHTML("beforebegin", chip(n)); tin.value = ""; wireChips(); suggest(); showStorage();
    if (status !== "storage" && status !== "boxed") { status = "storage"; pick.forEach((x) => x.classList.toggle("on", x.dataset.status === "storage")); }
  };
  const wireChips = () => $$(".tag button", chips).forEach((b) => (b.onclick = () => { b.parentElement.remove(); suggest(); showStorage(); }));
  tin.onkeydown = (e) => {
    if (e.key === "Enter" || e.key === ",") { e.preventDefault(); addTag(tin.value); }
    if (e.key === "Backspace" && !tin.value) { const last = $$(".tag", chips).pop(); last && last.remove(); suggest(); }
  };
  tin.oninput = suggest;
  chips.onclick = (e) => e.target === chips && tin.focus();
  wireChips(); suggest(); showStorage();
  const tog = (id, name) => { const cb = $(id, root), inp = $(`[name=${name}]`, root); cb.onchange = () => { inp.hidden = !cb.checked; if (cb.checked) inp.focus(); }; };
  tog("#paid-toggle", "paid"); tog("#val-toggle", "value_override");

  return () => {
    const f = Object.fromEntries($$("[name]", root).map((el) => [el.name, el.value]));
    if (!$("#paid-toggle", root).checked) f.paid = null;
    if (!$("#val-toggle", root).checked) f.value_override = null;
    if (tin.value.trim()) addTag(tin.value);
    f.tags = current(); f.status = status;
    return f;
  };
}

/* ---------------- set detail ---------------- */
async function openSet(id) {
  const s = S.sets.find((x) => x.id === id);
  if (!s) return;
  const m = modal(`<div class="modal-head"><h2>${esc(s.title)}</h2><button class="x">${ICON.x}</button></div>
    <div class="modal-body"><div class="detail">
      <div><div class="bigimg">${imgTag(s)}</div>
        <div class="kv num">
          <div><div class="k">${s.paid != null ? "Paid" : "RRP"}</div><div class="v">${fmt(s.spent)}</div></div>
          <div><div class="k">Worth now</div><div class="v">${fmt(s.value)}</div></div>
          <div><div class="k">Gain</div><div class="v">${delta(s.value, s.spent) || "—"}</div></div>
          <div><div class="k">Per piece</div><div class="v">${s.pieces && s.spent ? sym() + (s.spent / s.pieces).toFixed(3) : "—"}</div></div>
        </div>
        <div class="chart" id="hist"><div class="k">Value history</div><div class="src">Loading…</div></div>
        <p class="src" style="margin-top:8px">${s.value_updated ? `Value from ${esc(s.value_source || "")} · ${esc(s.value_updated.slice(0, 10))}` : "No value yet"}<br>
        ${s.value_override != null ? "Fixed value is on. " : ""}${s.status === "boxed" ? "Sealed, so valued at the new price." : S.settings.opened_value_basis === "new" ? "Valued at the new price." : "Opened, so valued at the used price."}</p>
      </div>
      <div>${setForm(s)}</div>
    </div></div>
    <div class="modal-foot"><button class="btn danger ghost" id="d-del">Delete</button>
      <button class="btn" id="d-refresh">${ICON.refresh}Update value</button><div class="spacer"></div>
      <button class="btn x">Cancel</button><button class="btn primary" id="d-save">Save</button></div>`);
  const getVals = wireForm(m, s);
  $$(".x", m).forEach((b) => (b.onclick = closeModal));
  $("#d-save").onclick = async () => {
    try { await api(`/sets/${id}`, { method: "PUT", body: getVals() }); closeModal(); toast("Saved"); reload(); } catch (e) { toast(e.message); }
  };
  $("#d-del").onclick = async () => {
    if (!confirm(`Delete ${s.title}? This can't be undone.`)) return;
    await api(`/sets/${id}`, { method: "DELETE" }); closeModal(); toast("Deleted"); reload();
  };
  $("#d-refresh").onclick = async (e) => {
    if (!S.settings.value_source_active) return toast("Set up BrickLink in Settings → Data sources first");
    e.currentTarget.disabled = true;
    const r = await api(`/sets/${id}/refresh`, { method: "POST" });
    toast(r.status.errors?.[0] || r.status.message || "Updated");
    await reload(); openSet(id);
  };
  api(`/sets/${id}/history`).then((h) => {
    const el = $("#hist"); if (!el) return;
    const pts = h.map((x) => (s.status === "boxed" ? x.value_new ?? x.value_used : x.value_used ?? x.value_new)).filter((x) => x != null);
    el.innerHTML = `<div class="k">Value history</div>${pts.length > 1 ? sparkline(pts).replace('class="spark"', "") + `<div class="src">${esc(h[0].date)} → ${esc(h[h.length - 1].date)}</div>` : '<div class="src">Builds up as values update each day.</div>'}`;
  });
}

/* ---------------- add ---------------- */
function openAdd() {
  const m = modal(`<div class="modal-head"><h2>Add a set</h2><button class="x">${ICON.x}</button></div>
    <div class="modal-body">
      <form class="lookup" id="lk"><input id="lk-num" placeholder="Set number, e.g. 10497" inputmode="numeric" autocomplete="off" autofocus><button class="btn primary">Look up</button></form>
      <div id="lk-out">${!S.settings.key_brickset_set && !S.settings.key_brickeconomy_set && !S.settings.key_rebrickable_set && !S.settings.key_bricklink_set ? '<div class="note">No data sources are connected, so you\'ll fill the details in by hand. Add free keys in Settings → Data sources and the details fill in automatically.</div>' : '<p class="src">Type the number off the box and press Enter.</p>'}</div>
      <div id="lk-form"></div>
    </div>
    <div class="modal-foot" id="lk-foot" hidden><div class="spacer"></div><button class="btn x">Cancel</button><button class="btn primary" id="lk-save">Add to collection</button></div>`);
  $$(".x", m).forEach((b) => (b.onclick = closeModal));
  setTimeout(() => $("#lk-num").focus(), 30);
  let getVals = null;
  const showForm = (data) => {
    $("#lk-form").innerHTML = setForm({ status: "boxed", tags: [], ...data });
    getVals = wireForm($("#lk-form"), { status: "boxed", ...data });
    $("#lk-foot").hidden = false;
  };
  $("#lk").onsubmit = async (e) => {
    e.preventDefault();
    const num = $("#lk-num").value.trim();
    if (!num) return;
    const out = $("#lk-out");
    out.innerHTML = `<p class="src">Looking up ${esc(num)}…</p>`;
    let r;
    try { r = await api(`/lookup/${encodeURIComponent(num)}`); } catch (err) { out.innerHTML = `<div class="note err">${esc(err.message)}</div>`; return; }
    const errs = Object.entries(r.errors || {}).map(([k, v]) => `<div class="note ${k === "setup" ? "" : "err"}">${k === "setup" ? "" : `<b>${esc(k)}:</b> `}${esc(v)}</div>`).join("");
    const dup = r.existing?.length ? `<div class="note">You already have this set${r.existing.length > 1 ? ` ×${r.existing.length}` : ""}. Adding it again makes another copy.</div>` : "";
    if (r.found) {
      const shown = r.value_new;
      out.innerHTML = `${dup}<div class="found"><div class="thumb">${r.image_url ? `<img src="${esc(r.image_url)}" alt="">` : `<div class="ph">${ICON.brick}</div>`}</div>
        <div><h3>${esc(r.title)}</h3><div class="src">#${esc(r.set_number)} · ${esc(r.theme || "")}${r.subtheme ? " › " + esc(r.subtheme) : ""} · ${fmtN(r.pieces)} pcs · ${r.year || ""}${r.retired ? " · Retired" : ""}</div>
        <div class="num" style="margin-top:4px">RRP <b>${fmt(r.rrp)}</b> · Worth <b>${fmt(shown)}</b> new / <b>${fmt(r.value_used)}</b> used</div>
        <div class="src">From ${r.sources.join(", ")}</div></div></div>${errs}`;
    } else {
      out.innerHTML = `${dup}${errs}${r.errors?.setup ? "" : `<div class="note">Couldn't find ${esc(num)} automatically, so fill in the details below.</div>`}`;
    }
    const { found, sources, errors, existing, ...data } = r;
    showForm(data);
  };
  $("#lk-save").onclick = async () => {
    const v = getVals();
    if (!v.title) return toast("A title is needed");
    try { await api("/sets", { method: "POST", body: v }); closeModal(); toast(`Added ${v.title}`); await reload(); } catch (e) { toast(e.message); }
  };
}

/* ---------------- refresh ---------------- */
async function startRefreshAll() {
  if (!S.settings.value_source_active) { toast("Set up BrickLink in Settings to fetch values"); return openSettings("sources"); }
  try { S.refresh = await api("/refresh-all", { method: "POST" }); renderMain(); pollRefresh(); } catch (e) { toast(e.message); }
}
let polling = false;
async function pollRefresh(once = false) {
  if (polling && !once) return;
  if (!once) polling = true;
  try {
    do {
      const was = S.refresh?.running;
      S.refresh = await api("/refresh-status");
      if (S.refresh.running) { const b = $(".refresh-banner"); b ? (b.querySelector("span").textContent = `Updating values… ${S.refresh.done}/${S.refresh.total}`, b.querySelector("i").style.width = `${(S.refresh.done / S.refresh.total) * 100}%`) : renderMain(); }
      else if (was) { S.settings = await api("/settings"); await reload(); toast(S.refresh.message || "Values updated"); }
      if (once || !S.refresh.running) break;
      await new Promise((r) => setTimeout(r, 2500));
    } while (true);
  } finally { if (!once) polling = false; }
}

/* ---------------- settings ---------------- */
async function openSettings(tab = "general") {
  S.settings = await api("/settings");
  S.tags = await api("/tags");
  const st = S.settings;
  const tabs = { general: "General", sources: "Data sources", tags: "Storage tags", data: "Import & backup", password: "Password" };
  const body = {
    general: `<div class="form">
      <div class="field s6"><label>Collection name</label><input id="s-name" value="${esc(st.collection_name)}"></div>
      <div class="field"><label>Region</label><select id="s-region">${Object.entries({ UK: "United Kingdom (£)", US: "United States ($)", EU: "Europe (€)", CA: "Canada ($)", AU: "Australia ($)" }).map(([k, v]) => `<option value="${k}" ${st.region === k ? "selected" : ""}>${v}</option>`).join("")}</select></div>
      <div class="field"><label>Value opened sets at</label><select id="s-basis"><option value="used" ${st.opened_value_basis === "used" ? "selected" : ""}>Used price (more realistic)</option><option value="new" ${st.opened_value_basis === "new" ? "selected" : ""}>New price</option></select><span class="hint">Boxed sets always use the new price.</span></div>
      <div class="section-title">Automatic value updates</div>
      <div class="field"><label class="check"><input type="checkbox" id="s-auto" ${st.refresh_enabled === "1" ? "checked" : ""}> Update values once a day</label><span class="hint">${st.value_source_active === "brickeconomy" ? "Uses one BrickEconomy call per set (100 a day)." : st.value_source_active === "bricklink" ? "Uses 3–9 BrickLink calls per set." : "Needs a value source in Data sources."}</span></div>
      <div class="field"><label>From (hour, 24h)</label><input id="s-hour" type="number" min="0" max="23" value="${esc(st.refresh_hour)}"></div>
      <div class="field s6"><span class="hint">Last full update: ${esc(st.last_refresh || "never")}</span></div></div>`,
    sources: `<p class="src" style="margin-top:0">When you add a set, every connected source is asked and the answers are combined. Values come from BrickLink or BrickEconomy.</p>
      ${st.key_bricklink_set && st.key_brickeconomy_set ? `<div class="field" style="margin-bottom:12px"><label>Use for values</label><select id="s-vprov"><option value="bricklink" ${st.value_provider !== "brickeconomy" ? "selected" : ""}>BrickLink</option><option value="brickeconomy" ${st.value_provider === "brickeconomy" ? "selected" : ""}>BrickEconomy</option></select></div>` : ""}
      ${providerBlocks(st, true)}`,
    tags: `<p class="src" style="margin-top:0">Tags say where a set lives, for example "Box 3", "Loft" or "Shelf A". You can also create them while editing a set.</p>
      <div class="taglist">${S.tags.map((t) => `<div class="row" data-tid="${t.id}"><input value="${esc(t.name)}"><span class="src">${t.count} set${t.count === 1 ? "" : "s"}</span><button class="btn small danger ghost" data-del>Delete</button></div>`).join("") || '<p class="src">No tags yet.</p>'}</div>
      <form class="keyrow field" id="newtag" style="margin-top:12px"><input placeholder="New tag name"><button class="btn small">Add</button></form>`,
    data: `<div class="provider"><h4>Import CSV</h4><p>Adds sets from a spreadsheet. Columns are matched by name, so a <b>Set Number, Title, Theme, Subtheme, Pieces, RRP, Value…, Released, Retired?, Storage Box, # Bags</b> sheet imports as-is. <a href="/static/example.csv" download>Example file</a></p>
        <label class="check" style="margin-bottom:8px"><input type="checkbox" id="s-csv-update"> Update sets I already have <span class="src">(otherwise they're skipped; values fetched from BrickLink or BrickEconomy, and your own changes to status are kept unless the sheet has a Status column)</span></label>
        <input type="file" id="s-csv" accept=".csv,text/csv"></div>
      <div class="provider"><h4>Export</h4><p>Download everything as a spreadsheet, or a full backup (sets, tags and value history) as JSON.</p>
        <a class="btn small" href="/api/export/csv">Download CSV</a> <a class="btn small" href="/api/backup">Download backup</a></div>
      <div class="provider"><h4>Restore backup</h4><p>Replaces the whole collection with a backup file.</p><input type="file" id="s-restore" accept=".json"></div>
      <div class="provider"><h4 class="bad">Remove all sets</h4><p>Deletes every set, tag and value history entry. Settings, API keys and password stay.</p><button class="btn small danger" id="s-wipe">Remove all sets</button></div>
      <div class="provider" style="border-color:color-mix(in srgb, var(--bad) 45%, var(--line))"><h4 class="bad">☢ Reset everything</h4>
        <p>Wipes <b>all</b> data: sets, tags, value history, settings, API keys, password and cached images. LegoTracker goes back to the setup wizard. This can't be undone, so download a backup first.</p>
        <div class="keyrow field"><input id="s-nuke-confirm" placeholder="Type RESET to confirm" autocomplete="off"><button class="btn small primary" id="s-nuke" disabled>Reset everything</button></div></div>`,
    password: S.state.password_from_env ? `<div class="note">The password comes from the APP_PASSWORD environment variable. Change it in your stack.</div>` :
      `<div class="form"><div class="field s6"><label>${st.has_password ? "New password" : "Set a password"}</label><input type="password" id="s-pw" autocomplete="new-password"><span class="hint">${st.has_password ? "Leave blank and save to remove the password." : "Leave blank for no password."}</span></div></div>
      ${st.has_password ? '<button class="btn small" id="s-logout" style="margin-top:12px">Log out</button>' : ""}`,
  };
  const m = modal(`<div class="modal-head"><h2>Settings</h2><button class="x">${ICON.x}</button></div>
    <div class="tabs">${Object.entries(tabs).map(([k, l]) => `<button data-tab="${k}" class="${k === tab ? "on" : ""}">${l}</button>`).join("")}</div>
    <div class="modal-body">${body[tab]}</div>
    ${["general", "sources", "password"].includes(tab) ? `<div class="modal-foot"><div class="spacer"></div><button class="btn x">Close</button><button class="btn primary" id="s-save">Save</button></div>` : ""}`);
  $$(".x", m).forEach((b) => (b.onclick = closeModal));
  $$("[data-tab]", m).forEach((b) => (b.onclick = () => openSettings(b.dataset.tab)));
  wireProviderTests(m);
  const save = $("#s-save");
  if (save) save.onclick = async () => {
    let body = {};
    if (tab === "general") body = { collection_name: $("#s-name").value, region: $("#s-region").value, opened_value_basis: $("#s-basis").value, refresh_enabled: $("#s-auto").checked ? "1" : "0", refresh_hour: $("#s-hour").value };
    if (tab === "sources") { body = readKeys(m); if ($("#s-vprov")) body.value_provider = $("#s-vprov").value; }
    if (tab === "password") body = { password: $("#s-pw").value };
    S.settings = await api("/settings", { method: "PUT", body });
    S.state = await api("/state");
    toast("Settings saved"); closeModal(); render();
  };
  if (tab === "tags") {
    $$("[data-tid]", m).forEach((row) => {
      const id = row.dataset.tid, inp = $("input", row);
      inp.onchange = async () => { await api(`/tags/${id}`, { method: "PUT", body: { name: inp.value } }); toast("Renamed"); reload(); };
      $("[data-del]", row).onclick = async () => { if (!confirm(`Delete tag "${inp.value}"? Sets keep everything else.`)) return; await api(`/tags/${id}`, { method: "DELETE" }); await reload(); openSettings("tags"); };
    });
    $("#newtag").onsubmit = async (e) => { e.preventDefault(); const n = $("input", e.target).value.trim(); if (!n) return; await api("/tags", { method: "POST", body: { name: n } }); await reload(); openSettings("tags"); };
  }
  if (tab === "data") {
    $("#s-csv").onchange = async (e) => { const fd = new FormData(); fd.append("file", e.target.files[0]); try { const r = await api(`/import/csv?update=${$("#s-csv-update").checked ? 1 : 0}`, { method: "POST", body: fd }); toast([`Added ${r.added}`, r.updated && `updated ${r.updated}`, r.skipped && `skipped ${r.skipped} already in the collection`].filter(Boolean).join(", ")); closeModal(); reload(); } catch (err) { toast(err.message); } };
    $("#s-restore").onchange = async (e) => { if (!confirm("Replace the whole collection with this backup?")) return; const fd = new FormData(); fd.append("file", e.target.files[0]); try { const r = await api("/restore", { method: "POST", body: fd }); toast(`Restored ${r.sets} sets`); closeModal(); S.settings = await api("/settings"); reload(); } catch (err) { toast(err.message); } };
    const nc = $("#s-nuke-confirm"), nb = $("#s-nuke");
    nc.oninput = () => (nb.disabled = nc.value.trim() !== "RESET");
    nb.onclick = async () => {
      try { await api("/factory-reset", { method: "POST", body: { confirm: nc.value.trim() } }); }
      catch (err) { return toast(err.message); }
      try { localStorage.removeItem("lt.view"); } catch {}
      location.reload();
    };
    $("#s-wipe").onclick = async () => { if (!confirm("Remove every set, tag and value history entry? Settings and keys stay. This can't be undone.")) return; await api("/remove-all", { method: "POST" }); closeModal(); toast("All sets removed"); reload(); };
  }
  if ($("#s-logout")) $("#s-logout").onclick = async () => { await api("/auth/logout", { method: "POST" }); location.reload(); };
}

boot().catch((e) => { $("#app").innerHTML = `<div class="center"><div class="note err">Couldn't start: ${esc(e.message)}</div></div>`; });
