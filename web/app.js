"use strict";  // everything is built with h(), never innerHTML: theme readmes come from anyone on github

const TOKEN = document.querySelector('meta[name="stigot-token"]').content;
const $ = (s, el = document) => el.querySelector(s);
const view = $("#view");
const state = { status: null, shortcuts: [], filter: "all", query: "", themeQuery: "", themeTag: null, gallery: null, community: null, deckThemes: null, deckTag: null, proton: null, sel: new Set(), selectMode: false, libKeys: null };

const LANGS = { en: "English", fr: "Français", ar: "العربية", es: "Español", de: "Deutsch" };
const STEAM_TO_PANEL = { english: "en", french: "fr", arabic: "ar", spanish: "es", latam: "es", german: "de" };
let LANG = "en", DICT = {};
function tr(key, vars) {
  let s = DICT[key] || key;
  if (vars && typeof vars === "object") s = s.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m));
  return s;
}
const trn = (n, one, many, vars = {}) => tr(n === 1 ? one : many, { n, ...vars });
let errPatterns = null;
function trErr(msg) {
  if (!msg || LANG === "en") return msg;
  if (DICT[msg]) return DICT[msg];
  errPatterns = errPatterns || Object.keys(DICT).filter((k) => k.includes("{")).map((k) => {
    const names = [...k.matchAll(/\{(\w+)\}/g)].map((m) => m[1]);
    const rx = new RegExp("^" + k.split(/\{\w+\}/).map((x) => x.replace(/[.*+?^$()|[\]\\]/g, "\\$&")).join("(.+?)") + "$");
    return { k, rx, names };
  });
  for (const { k, rx, names } of errPatterns) {
    const m = rx.exec(msg);
    if (m) return tr(k, Object.fromEntries(names.map((n, i) => [n, m[i + 1]])));
  }
  return msg;
}
function setLanguage(lang) {
  LANG = LANGS[lang] ? lang : "en";
  DICT = (typeof I18N !== "undefined" && I18N[LANG]) || {};
  errPatterns = null;
  document.documentElement.lang = LANG;
  document.documentElement.dir = LANG === "ar" ? "rtl" : "ltr";
  document.querySelectorAll("#tabs a").forEach((a) => { a.textContent = tr({ library: "Library", themes: "Themes", settings: "Settings", activity: "Activity" }[a.dataset.view]); });
  const restart = $("#restart-steam");
  restart.textContent = tr("Restart Steam");
  restart.title = tr("Restart Steam to load new artwork or themes");
  $("#modal-close").setAttribute("aria-label", tr("Close"));
  $("#busy-text").textContent = tr("Working...");
}

function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v == null) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "bg") el.style.backgroundImage = `url("${v}")`;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : String(kid));
  return el;
}
// on windows, decky only runs in big picture, so "game mode" and the ··· button make no sense there
const bp = () => (state.status || {}).platform === "windows";
const gm = (gameMode, bigPicture) => tr(bp() ? bigPicture : gameMode);
const safeUrl = (u) => (typeof u === "string" && /^https:\/\//i.test(u) ? u : null);

async function api(path, body) {
  const opts = { headers: { "X-Token": TOKEN } };
  if (body !== undefined) {
    opts.method = "POST";
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const r = await fetch(path, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || r.statusText);
  return data;
}
const artUrl = (account, file) => `/api/art/${account}/${file}?t=${encodeURIComponent(TOKEN)}&v=${Date.now()}`;

function toast(msg, opts = {}) {
  const t = h("div", { class: "toast" + (opts.error ? " err" : "") }, msg);
  if (opts.action) t.append(h("div", { class: "t-actions" }, h("button", { class: "btn btn-sm", onclick: () => { opts.action.fn(); t.remove(); } }, opts.action.label)));
  $("#toasts").append(t);
  setTimeout(() => t.remove(), opts.ms || 5000);
}
const restartToast = (msg) => toast(msg, { ms: 9000, action: { label: tr("Restart Steam now"), fn: restartSteam } });

async function busy(text, fn) {
  $("#busy-text").textContent = text;
  $("#busy").classList.remove("hidden");
  try { return await fn(); } finally { $("#busy").classList.add("hidden"); }
}

function openModal(content) {
  const body = $("#modal-body");
  body.replaceChildren(content);
  $("#modal").classList.remove("hidden");
}
function closeModal() { $("#modal").classList.add("hidden"); }
$("#modal-close").onclick = closeModal;
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });
document.addEventListener("keydown", (e) => {
  const modalOpen = !$("#modal").classList.contains("hidden");
  if (e.key === "Escape" && modalOpen) { closeModal(); return; }
  if (!modalOpen && state.libKeys) state.libKeys(e);
});

async function refreshStatus() {
  try {
    state.status = await api("/api/status");
    const pill = $("#steam-pill");
    pill.classList.toggle("on", state.status.steam_running);
    pill.lastChild.textContent = state.status.steam_running ? tr("Steam running") : tr("Steam closed");
  } catch {}
}

async function applyThemeColors() {
  const root = document.documentElement.style;
  ["--bg", "--panel", "--text", "--accent"].forEach((v) => root.removeProperty(v));
  if (localStorage.getItem("followTheme") === "0") return;
  try {
    const pal = await api("/api/theme-colors");
    if (!pal) return;
    for (const k of ["bg", "panel", "text", "accent"]) if (pal[k]) root.setProperty("--" + k, pal[k]);
  } catch {}
}

async function restartSteam() {
  try {
    const r = await busy(tr("Restarting Steam..."), () => api("/api/steam/restart", {}));
    toast(r.started ? tr("Steam restarted.") : tr("Steam closed but did not start again. Start it yourself."), { error: !r.started });
  } catch (e) { toast(tr("Could not restart Steam: {error}", { error: trErr(e.message) }), { error: true }); }
  refreshStatus();
}
$("#restart-steam").onclick = restartSteam;

const UPDATE_HOW = {
  aur: "Update the package the way you installed it: yay -Syu, or git pull and makepkg -si.",
  setup: "Download and run the new Stigot-Setup.exe. Your settings are kept.",
  zip: "Download the new stigot.zip and run the installer again. Your settings are kept.",
};
async function checkUpdate(refresh) {
  let u = null;
  try { u = await api("/api/update" + (refresh ? "?refresh=1" : "")); } catch {}
  const pill = $("#update-pill");
  pill.classList.toggle("hidden", !(u && u.newer));
  if (u && u.newer) {
    pill.textContent = tr("Update available: {version}", { version: u.latest });
    pill.href = safeUrl(u.url) || "#";
    pill.title = tr(UPDATE_HOW[u.install] || UPDATE_HOW.zip);
  }
  return u;
}

const views = { library: renderLibrary, add: renderAddGames, themes: renderThemes, settings: renderSettings, activity: renderActivity };
const tabOf = { add: "library" };
function route() {
  const game = /^#game-(\d+)$/.exec(location.hash);
  if (game) {
    document.querySelectorAll("#tabs a").forEach((a) => a.classList.toggle("active", a.dataset.view === "library"));
    renderLibrary().then(() => {
      const s = state.shortcuts.find((x) => String(x.sid) === game[1]);
      if (s) gamePage(s);
    });
    return;
  }
  const name = (location.hash || "#library").slice(1);
  const fn = views[name] || renderLibrary;
  const tab = views[name] ? (tabOf[name] || name) : "library";
  document.querySelectorAll("#tabs a").forEach((a) => a.classList.toggle("active", a.dataset.view === tab));
  closeModal();
  state.libKeys = null;
  fn();
}
window.addEventListener("hashchange", route);

async function renderLibrary() {
  view.replaceChildren(h("div", { class: "empty" }, tr("Loading your non-Steam games...")));
  try { [state.shortcuts, state.proton] = await Promise.all([api("/api/shortcuts"), api("/api/proton").catch(() => null)]); }
  catch (e) { view.replaceChildren(h("div", { class: "empty" }, tr("Could not read your Steam library: {error}", { error: trErr(e.message) }))); return; }

  const grid = h("div", { class: "grid" });
  const missing = state.shortcuts.filter((s) => !s.art.cover && !s.installer).length;
  const seg = h("div", { class: "seg" });
  const gone = state.shortcuts.filter((s) => s.missing);
  const unnamed = state.shortcuts.filter(fileNamed);
  for (const [key, label] of [["all", tr("All")], ["missing", tr("Missing art")], ["skipped", tr("Not matched")], ["gone", tr("Missing files ({n})", { n: gone.length })]]) {
    seg.append(h("button", { class: state.filter === key ? "active" : "", onclick: () => { state.filter = key; renderLibrary(); } }, label));
  }
  const search = h("input", { type: "search", placeholder: tr("Search games"), value: state.query });
  search.addEventListener("input", () => { state.query = search.value; fill(); });

  const key = (s) => `${s.account}:${s.sid}`;
  const sel = state.sel;
  for (const k of [...sel]) if (!state.shortcuts.some((s) => key(s) === k)) sel.delete(k);
  let visible = [], anchor = null;
  const selBtn = h("button", { class: "btn btn-ghost", title: tr("Or hold Ctrl and click games"),
    onclick: () => { state.selectMode = !state.selectMode; if (!state.selectMode) sel.clear(); refreshSel(); } });
  const selBar = h("div", { class: "g-foot sel-bar" });
  const picked = () => state.shortcuts.filter((s) => sel.has(key(s)));
  function click(e, s, i) {
    if (e.shiftKey && anchor !== null) {
      const [a, b] = [Math.min(anchor, i), Math.max(anchor, i)];
      visible.slice(a, b + 1).forEach((x) => sel.add(key(x)));
    } else if (e.ctrlKey || e.metaKey || state.selectMode || sel.size) {
      sel.has(key(s)) ? sel.delete(key(s)) : sel.add(key(s));
      anchor = i;
    } else { gamePage(s); return; }
    e.preventDefault();
    refreshSel();
  }
  function refreshSel() {
    grid.querySelectorAll(".card").forEach((c) => c.classList.toggle("selected", sel.has(c.dataset.key)));
    selBtn.textContent = state.selectMode || sel.size ? tr("Done") : tr("Select");
    const n = sel.size;
    selBar.classList.toggle("hidden", !n && !state.selectMode);
    const pr = state.proton;
    let tool = null;
    if (pr && !pr.windows && n) {
      tool = h("select", {}, h("option", { value: "", disabled: true, selected: true }, tr("Change Proton...")),
        h("option", { value: "-" }, tr("No Proton (Linux app)")), ...pr.tools.map((t) => h("option", { value: t.id }, t.name)));
      tool.addEventListener("change", () => {
        const label = tool.selectedOptions[0].textContent;
        setProtonMany(picked(), tool.value === "-" ? "" : tool.value, label);
      });
    }
    selBar.replaceChildren(
      h("span", { class: "sub sel-count" }, n ? tr("{n} selected", { n }) : tr("Click games to select them (Shift+click for a range, Ctrl+A for all)")),
      h("button", { class: "btn btn-ghost btn-sm", onclick: () => { visible.forEach((x) => sel.add(key(x))); refreshSel(); } }, tr("Select all shown")),
      n ? h("button", { class: "btn btn-ghost btn-sm", onclick: () => { sel.clear(); refreshSel(); } }, tr("Clear")) : "",
      tool || "",
      n ? h("button", { class: "btn btn-ghost btn-sm", onclick: () => renameDialog(picked()) }, tr("Rename...")) : "",
      n ? h("button", { class: "btn btn-danger", onclick: () => removeGames(picked()) }, tr("Remove {n} from Steam", { n })) : "");
  }
  state.libKeys = (e) => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test((document.activeElement || {}).tagName);
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a" && !typing) {
      e.preventDefault(); visible.forEach((x) => sel.add(key(x))); refreshSel();
    } else if (e.key === "Escape" && (sel.size || state.selectMode)) {
      sel.clear(); state.selectMode = false; refreshSel();
    }
  };

  view.replaceChildren(
    h("div", { class: "page-head" },
      h("div", {}, h("h1", {}, tr("Non-Steam games")),
        h("div", { class: "sub" }, tr("{n} shortcuts · {m} without artwork", { n: state.shortcuts.length, m: missing }))),
      h("div", { class: "toolbar" }, search, seg,
        state.filter === "gone" && gone.length > 0 && h("button", { class: "btn btn-danger", onclick: () => removeGames(gone) }, tr("Remove all {n} from Steam", { n: gone.length })),
        selBtn,
        h("button", { class: "btn btn-ghost", onclick: runNow, disabled: missing === 0 }, tr("Fetch missing art")),
        h("button", { class: "btn btn-green", onclick: () => { location.hash = "#add"; } }, "+ " + tr("Add games")))),
    unnamed.length ? h("div", { class: "notice slim" },
      h("p", { class: "grow" }, trn(unnamed.length, "{n} game still has a file name, like {example}.", "{n} games still have file names, like {example}.", { example: unnamed[0].name })),
      h("button", { class: "btn btn-sm", onclick: () => renameDialog(unnamed) }, tr("Fix names"))) : "",
    grid, selBar);
  function fill() {
    const q = state.query.toLowerCase();
    const list = state.shortcuts.filter((s) =>
      (!q || s.name.toLowerCase().includes(q) || s.exe.toLowerCase().includes(q)) &&
      (state.filter === "all" || (state.filter === "missing" && !s.art.cover) || (state.filter === "skipped" && s.skipped) ||
       (state.filter === "gone" && s.missing)));
    visible = list;
    anchor = null;
    grid.replaceChildren(...list.map((s, i) => card(s, (e) => click(e, s, i), key(s))));
    if (!list.length) grid.replaceChildren(h("div", { class: "empty" }, state.shortcuts.length ? tr("Nothing matches this filter.") : tr("No non-Steam games yet. Click Add games to pick some from your game folders.")));
    refreshSel();
  }
  fill();
}

function card(s, onclick, key) {
  const badges = h("div", { class: "badges" },
    s.installer && h("span", { class: "chip" }, tr("Installer")),
    !s.art.cover && !s.installer && h("span", { class: "chip warn" }, tr("No art")),
    s.skipped && h("span", { class: "chip bad" }, tr("Not matched")),
    s.missing && h("span", { class: "chip bad", title: tr("The game's file is gone: {path}", { path: s.exe }) }, tr("Files missing")));
  const cover = h("div", { class: "cover" },
    s.art.cover ? h("img", { src: artUrl(s.account, s.art.cover), alt: "", loading: "lazy" }) : h("div", { class: "placeholder" }, s.name),
    badges);
  cover.append(h("span", { class: "sel-check" }, "✓"));
  return h("div", { class: "card", "data-key": key, onclick }, cover, h("div", { class: "card-title", title: s.name }, s.name));
}

async function runNow() {
  try {
    const r = await busy(tr("Looking up artwork for games without any..."), () => api("/api/run-now", {}));
    if (r.added.length) restartToast(tr("Artwork added for {names}.", { names: r.added.join(", ") }));
    else toast(tr("No new matches. Open a game to pick its artwork by hand."));
  } catch (e) { toast(e.message, { error: true }); }
  renderLibrary();
}

function gamePage(s) {
  const hero = h("div", { class: "hero" });
  if (s.art.hero) hero.style.backgroundImage = `url("${artUrl(s.account, s.art.hero)}")`;
  hero.append(s.art.logo ? h("img", { class: "logo", src: artUrl(s.account, s.art.logo), alt: s.name }) : h("h2", { class: "logo" }, s.name));

  const kinds = ["cover", "wide", "hero", "logo", "icon"].map((k) => h("span", { class: "chip " + (s.art[k] ? "ok" : "") }, (s.art[k] ? "✓ " : "") + tr(k)));
  const results = h("div", { class: "results" });
  const q = h("input", { type: "search", placeholder: tr("Search the Steam store"), value: s.name.replace(/\.exe$/i, "") });
  const doSearch = async () => {
    results.replaceChildren(h("div", { class: "mono" }, tr("Searching...")));
    try {
      const items = await api("/api/search?q=" + encodeURIComponent(q.value));
      results.replaceChildren(...items.map((it) => h("div", { class: "result", onclick: () => setArt(s, it.id, it.name) },
        safeUrl(it.tiny_image) && h("img", { src: it.tiny_image, alt: "" }), h("span", {}, it.name), h("span", { class: "rid" }, "#" + it.id))));
      if (!items.length) results.replaceChildren(h("div", { class: "mono" }, tr("No results.")));
    } catch (e) { results.replaceChildren(h("div", { class: "mono" }, trErr(e.message))); }
  };
  q.addEventListener("keydown", (e) => { if (e.key === "Enter") doSearch(); });

  openModal(h("div", {},
    hero,
    h("div", { class: "game-body" },
      h("div", { class: "game-bar" },
        h("button", { class: "btn btn-green", onclick: () => setArt(s) }, tr("Find artwork automatically")),
        Object.keys(s.art).length > 0 && h("button", { class: "btn btn-ghost", onclick: () => removeArt(s) }, tr("Remove artwork")),
        h("span", { class: "chips" }, ...kinds)),
      h("div", { class: "mono" }, s.exe, s.missing ? " " + tr("(file not found)") : ""),
      h("div", { class: "section-title" }, tr("Pick a different game")),
      h("div", { class: "toolbar" }, q, h("button", { class: "btn btn-ghost", onclick: doSearch }, tr("Search"))),
      results,
      h("div", { class: "section-title" }, tr("In Steam")),
      renameRow(s),
      protonRow(s),
      h("div", { class: "manage-row" },
        h("div", {}, h("b", {}, tr("Remove from Steam")),
          h("small", {}, tr("Takes it off your Steam library with its artwork. The game's own files stay where they are."))),
        h("button", { class: "btn btn-danger btn-sm", onclick: () => removeGames([s]) }, tr("Remove"))))));
}

const FILE_EXT = /\.(exe|bat|cmd|lnk|sh|x86_64|x86|appimage|bin|jar)$/i;
const fileNamed = (s) => FILE_EXT.test(s.name.trim());

function renameRow(s) {
  const input = h("input", { type: "text", class: "name-input", value: s.name, maxlength: "200", "aria-label": tr("Name in Steam") });
  const save = h("button", { class: "btn btn-sm", disabled: true,
    onclick: () => renameGames([{ account: s.account, sid: s.sid, name: s.name, newName: input.value.trim() }]) }, tr("Rename"));
  const update = () => { save.disabled = !input.value.trim() || input.value.trim() === s.name; };
  input.addEventListener("input", update);
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !save.disabled) save.click(); });
  const storeBtn = h("button", { class: "btn btn-ghost btn-sm", onclick: async () => {
    storeBtn.disabled = true;
    try {
      const [r] = await api("/api/games/suggest-names", { games: [{ account: s.account, sid: s.sid }] });
      if (r && r.suggestion) { input.value = r.suggestion; update(); input.focus(); }
      else toast(tr("The Steam store has no match for this game."), { error: true });
    } catch (e) { toast(trErr(e.message), { error: true }); }
    storeBtn.disabled = false;
  } }, tr("Use store name"));
  return h("div", { class: "manage-row" },
    h("div", {}, h("b", {}, tr("Name in Steam")),
      h("small", {}, tr("The name shown in your Steam library. Renaming restarts Steam."))),
    h("div", { class: "row-actions" }, input, storeBtn, save));
}

async function renameDialog(list) {
  let found;
  try { found = await busy(tr("Looking up store names..."), () => api("/api/games/suggest-names", { games: list.map((x) => ({ account: x.account, sid: x.sid })) })); }
  catch (e) { toast(trErr(e.message), { error: true }); return; }
  const go = h("button", { class: "btn btn-green" });
  const chosen = () => rows.filter((r) => r.box.checked && r.input.value.trim() && r.input.value.trim() !== r.g.name);
  const count = () => { const n = chosen().length; go.textContent = trn(n, "Rename {n} game", "Rename {n} games"); go.disabled = !n; };
  const rows = found.map((g) => {
    const input = h("input", { type: "text", value: g.suggestion || g.name.trim().replace(FILE_EXT, ""), maxlength: "200" });
    const box = h("input", { type: "checkbox", checked: !!g.suggestion && g.suggestion !== g.name });
    input.addEventListener("input", () => { box.checked = !!input.value.trim() && input.value.trim() !== g.name; count(); });
    box.addEventListener("change", count);
    return { g, input, box, el: h("div", { class: "rn-row" }, box,
      h("span", { class: "rn-old", title: g.name }, g.name), h("span", { class: "rn-arrow" }, "→"), input,
      g.suggestion ? h("span") : h("span", { class: "chip warn" }, tr("No store match"))) };
  });
  go.onclick = () => renameGames(chosen().map((r) => ({ account: r.g.account, sid: r.g.sid, name: r.g.name, newName: r.input.value.trim() })));
  count();
  const running = state.status && state.status.steam_running;
  openModal(h("div", { class: "game-body" },
    h("h2", {}, tr("Rename games")),
    h("p", { class: "sub" }, tr("Names from the Steam store. Edit any of them, and untick the ones to keep as they are.") + (running ? " " + tr("Steam will close and reopen.") : "")),
    h("div", { class: "rn-list" }, ...rows.map((r) => r.el)),
    h("div", { class: "game-bar" }, go, h("button", { class: "btn btn-ghost", onclick: closeModal }, tr("Cancel")))));
}

async function renameGames(list) {
  if (!list.length) return;
  const running = state.status && state.status.steam_running;
  if (list.length === 1 && running && !confirm(tr("Rename \"{name}\" to \"{new}\"?", { name: list[0].name, new: list[0].newName }) + " " + tr("Steam will close and reopen."))) return;
  try {
    const r = await busy(trn(list.length, "Renaming {n} game...", "Renaming {n} games..."),
      () => api("/api/games/rename", { games: list.map((x) => ({ account: x.account, sid: x.sid, name: x.newName })) }));
    if (r.was_running && !r.restarted) toast(tr("Renamed, but Steam did not start again. Start it yourself."), { error: true, ms: 9000 });
    else if (!r.renamed.length) toast(tr("Nothing to rename."));
    else toast((r.renamed.length === 1 ? tr("Renamed to {name}.", { name: r.renamed[0].name }) : tr("Renamed {n} games.", { n: r.renamed.length })) + (r.was_running ? " " + tr("Steam is restarting.") : ""));
    state.sel.clear(); state.selectMode = false;
    closeModal();
  } catch (e) { toast(tr("Could not rename: {error}", { error: trErr(e.message) }), { error: true, ms: 9000 }); }
  refreshStatus();
  renderLibrary();
}

function protonRow(s) {
  const pr = state.proton;
  if (!pr || pr.windows) return null;
  const cur = pr.mappings[String(s.sid)] || "";
  const tools = pr.tools.some((t) => t.id === cur) || !cur ? pr.tools : [...pr.tools, { id: cur, name: tr("{name} (not installed)", { name: cur }) }];
  const sel = h("select", {},
    h("option", { value: "", selected: !cur }, tr("No Proton (Linux app)")),
    ...tools.map((t) => h("option", { value: t.id, selected: t.id === cur }, t.name)));
  const save = h("button", { class: "btn btn-sm", disabled: true, onclick: () => setProton(s, sel.value, sel.selectedOptions[0].textContent) }, tr("Save"));
  sel.addEventListener("change", () => { save.disabled = sel.value === cur; });
  return h("div", { class: "manage-row" },
    h("div", {}, h("b", {}, tr("Proton version")),
      h("small", {}, /\.exe$/i.test(s.exe) && !cur ? tr("This is a Windows game with no Proton set, so it will not start. Pick one.") : tr("Which Proton runs this game. Saving restarts Steam."))),
    h("div", { class: "row-actions" }, sel, save));
}

const setProton = (s, tool, label) => setProtonMany([s], tool, label);

async function setProtonMany(list, tool, label) {
  const what = list.length === 1 ? `"${list[0].name}"` : tr("{n} games", { n: list.length });
  const running = state.status && state.status.steam_running;
  if (!confirm(tr("Use {tool} for {what}?", { tool: label, what }) + (running ? " " + tr("Steam will close and reopen.") : ""))) { renderLibrary(); return; }
  try {
    const r = await busy(tr("Setting {tool} for {what}...", { tool: label, what }), () => api("/api/games/proton", { games: list.map((x) => ({ sid: x.sid, tool })) }));
    if (r.was_running && !r.restarted) toast(tr("Saved, but Steam did not start again. Start it yourself."), { error: true, ms: 9000 });
    else toast((list.length === 1 ? tr("{name} now uses {tool}.", { name: list[0].name, tool: label }) : tr("{n} games now use {tool}.", { n: list.length, tool: label })) + (r.was_running ? " " + tr("Steam is restarting.") : ""));
    state.sel.clear(); state.selectMode = false;
    closeModal();
  } catch (e) { toast(tr("Could not change Proton: {error}", { error: trErr(e.message) }), { error: true, ms: 9000 }); }
  refreshStatus();
  renderLibrary();
}

async function removeGames(list) {
  const what = list.length === 1 ? `"${list[0].name}"` : tr("{n} games", { n: list.length });
  const running = state.status && state.status.steam_running;
  if (!confirm(tr("Remove {what} from Steam?", { what }) + "\n\n" + tr("Their artwork and Proton setting go too. The game files are not deleted.") +
    (running ? "\n\n" + tr("Steam will close and reopen.") : ""))) return;
  try {
    const r = await busy(tr("Removing {what}...", { what }), () => api("/api/games/remove", { games: list.map((x) => ({ account: x.account, sid: x.sid })) }));
    if (r.was_running && !r.restarted) toast(tr("Removed, but Steam did not start again. Start it yourself."), { error: true, ms: 9000 });
    else toast((r.removed.length === 1 ? tr("Removed {name}.", { name: r.removed[0].name }) : tr("Removed {n} games.", { n: r.removed.length })) + (r.was_running ? " " + tr("Steam is restarting.") : ""));
    if (state.filter === "gone") state.filter = "all";
    state.sel.clear(); state.selectMode = false;
    closeModal();
  } catch (e) { toast(tr("Could not remove: {error}", { error: trErr(e.message) }), { error: true, ms: 9000 }); }
  refreshStatus();
  renderLibrary();
}

async function setArt(s, appid, name) {
  try {
    const r = await busy(tr("Downloading artwork..."), () => api("/api/shortcuts/fetch", { account: s.account, sid: s.sid, appid, name }));
    if (!r.ok) { toast(trErr(r.message) || tr("Nothing could be downloaded."), { error: true }); return; }
    restartToast(tr("Artwork from {game} applied ({kinds}).", { game: r.matched, kinds: r.downloaded.map((k) => tr(k)).join(", ") }));
    closeModal();
    renderLibrary();
  } catch (e) { toast(e.message, { error: true }); }
}

async function removeArt(s) {
  if (!confirm(tr("Remove all artwork for \"{name}\"?", { name: s.name }))) return;
  await api("/api/shortcuts/remove-art", { account: s.account, sid: s.sid });
  closeModal();
  renderLibrary();
}

async function renderAddGames() {
  view.replaceChildren(h("div", { class: "empty" }, tr("Looking through your game folders...")));
  let d;
  try { d = await api("/api/games/scan"); }
  catch (e) { view.replaceChildren(h("div", { class: "empty" }, tr("Could not scan your game folders: {error}", { error: trErr(e.message) }))); return; }

  const linux = !d.windows;
  const toolSelect = (value) => h("select", {}, ...d.tools.map((t) => h("option", { value: t.id, selected: t.id === value }, t.name)));
  const isNative = (exe) => !/\.exe$/i.test(exe);
  const fresh = d.games.filter((g) => !g.added);
  const added = d.games.filter((g) => g.added);
  const rows = [];

  const folderBox = h("div", { class: "folders" });
  const showFolders = () => folderBox.replaceChildren(
    h("span", { class: "sub" }, d.folders.length ? tr("Looking in") : tr("No game folder set.")),
    ...d.folders.map((f) => h("code", {}, f)),
    h("button", { class: "btn btn-ghost btn-sm", onclick: editFolders }, d.folders.length ? tr("Change folders") : tr("Choose folders")),
    ...(d.suggested || []).map((f) => h("span", { class: "suggest" }, h("span", { class: "sub" }, tr("Also found:")), h("code", {}, f),
      h("button", { class: "btn btn-ghost btn-sm", title: tr("A Games folder on an SD card or another drive"), onclick: async () => {
        try { await api("/api/settings", { game_folders: [...d.folders, f] }); renderAddGames(); }
        catch (e) { toast(e.message, { error: true }); }
      } }, tr("Add")))));
  function editFolders() {
    const ta = h("textarea", { rows: 3, placeholder: linux ? "/home/you/Games" : "D:\\Games" });
    ta.value = d.folders.join("\n");
    folderBox.replaceChildren(h("div", { class: "folder-edit" },
      h("div", { class: "sub" }, tr("One folder per line. Each folder inside it is treated as one game.")), ta,
      h("div", { class: "row-actions" },
        h("button", { class: "btn btn-sm", onclick: async () => {
          try { await api("/api/settings", { game_folders: ta.value.split("\n").map((x) => x.trim()).filter(Boolean) }); renderAddGames(); }
          catch (e) { toast(e.message, { error: true }); }
        } }, tr("Save and scan")),
        h("button", { class: "btn btn-ghost btn-sm", onclick: showFolders }, tr("Cancel")))));
  }
  showFolders();

  function row(g) {
    const check = h("input", { type: "checkbox", checked: true });
    const name = h("input", { type: "text", value: g.name, class: "g-name" });
    const rel = (p) => p.startsWith(g.folder) ? p.slice(g.folder.length + 1) : p;
    const exe = h("select", { class: "g-exe", title: tr("The file Steam will start") },
      ...g.exes.map((p) => h("option", { value: p, selected: p === g.exe }, rel(p))));
    const tool = linux ? toolSelect(d.default_tool) : null;
    const opts = h("input", { type: "text", class: "g-opts", placeholder: tr("Launch options (optional)") });
    const toolCell = h("div", { class: "g-tool" });
    const syncTool = () => {
      if (!linux) return;
      toolCell.replaceChildren(isNative(exe.value) ? h("span", { class: "chip", title: tr("Runs without Proton") }, tr("Linux app")) : tool);
    };
    exe.addEventListener("change", syncTool);
    syncTool();
    const img = g.match && safeUrl(g.match.image);
    const r = h("div", { class: "g-row" },
      check,
      h("div", { class: "g-thumb" }, img ? h("img", { src: img, alt: "", loading: "lazy", referrerpolicy: "no-referrer", onerror: (e) => e.target.remove() }) : ""),
      h("div", { class: "g-main" },
        name,
        h("div", { class: "g-sub" },
          g.match ? h("span", { class: "chip ok", title: tr("Artwork comes from this Steam store page") }, tr("Artwork: {name}", { name: g.match.name }))
                  : h("span", { class: "chip warn", title: tr("No Steam store page found, so no artwork. You can pick one later from the Library.") }, tr("No artwork found")),
          h("span", { class: "mono", title: g.folder }, g.folder.split(/[\\/]/).pop()))),
      h("div", { class: "g-side" }, exe, toolCell, opts));
    check.addEventListener("change", () => { r.classList.toggle("off", !check.checked); count(); });
    rows.push({ g, check, name, exe, tool, opts });
    return r;
  }

  const addBtn = h("button", { class: "btn btn-green", onclick: submit });
  const count = () => {
    const n = rows.filter((x) => x.check.checked).length;
    addBtn.textContent = n ? trn(n, "Add 1 game to Steam", "Add {n} games to Steam") : tr("Add to Steam");
    addBtn.disabled = !n || (d.game_mode && d.steam_running);
  };

  const allTool = linux && fresh.some((g) => !isNative(g.exe)) ? toolSelect(d.default_tool) : null;
  if (allTool) allTool.addEventListener("change", () => rows.forEach((x) => { if (x.tool) x.tool.value = allTool.value; }));

  const list = h("div", { class: "g-list" }, ...fresh.map(row));
  view.replaceChildren(
    h("div", { class: "page-head" },
      h("div", {}, h("h1", {}, tr("Add games")),
        h("div", { class: "sub" }, tr("Pick games from your folders. Names, artwork and Proton are filled in for you."))),
      h("div", { class: "toolbar" },
        h("button", { class: "btn btn-ghost", onclick: () => renderAddGames() }, tr("Scan again")),
        h("a", { class: "btn btn-ghost", href: "#library" }, tr("Back to library")))),
    folderBox,
    d.game_mode && d.steam_running ? h("div", { class: "notice warn" }, h("div", {},
      h("h3", {}, tr("Switch to Desktop Mode to add games")),
      h("p", {}, tr("Adding games restarts Steam, and in Game Mode that would end your session. Steam button > Power > Switch to Desktop, then open this page again.")))) : "",
    fresh.length
      ? h("div", {},
          h("div", { class: "g-head" },
            h("label", { class: "g-all" }, (() => {
              const all = h("input", { type: "checkbox", checked: true });
              all.addEventListener("change", () => rows.forEach((x) => { x.check.checked = all.checked; x.check.dispatchEvent(new Event("change")); }));
              return all;
            })(), " " + tr("Select all")),
            allTool && h("label", { class: "g-all" }, tr("Proton for all: "), allTool)),
          list,
          h("div", { class: "g-foot" },
            h("span", { class: "sub" }, d.steam_running ? tr("Steam will close and reopen to add them.") : tr("They will show up next time you start Steam.")),
            addBtn))
      : h("div", { class: "empty" }, d.folders.length
          ? tr("No new games found. Everything in these folders is already in Steam.")
          : tr("Choose the folders where your games are, and they will show up here.")),
    added.length ? h("details", { class: "g-added" },
      h("summary", {}, tr("Already in Steam ({n})", { n: added.length })),
      h("div", { class: "chips" }, ...added.map((g) => h("span", { class: "chip", title: g.added_exe || "" }, g.name)))) : "");
  count();

  async function submit() {
    const picks = rows.filter((x) => x.check.checked).map((x) => ({
      exe: x.exe.value, name: x.name.value.trim(), launch_options: x.opts.value.trim(),
      tool: x.tool && !isNative(x.exe.value) ? x.tool.value : "",
      appid: x.g.match ? x.g.match.appid : null,
    }));
    if (picks.some((p) => !p.name)) { toast(tr("Every game needs a name."), { error: true }); return; }
    if (d.steam_running && !confirm(trn(picks.length, "Add 1 game?", "Add {n} games?") + " " + tr("Steam will close and reopen."))) return;
    try {
      const r = await busy(trn(picks.length, "Adding 1 game... (artwork first, then Steam restarts)", "Adding {n} games... (artwork first, then Steam restarts)"),
        () => api("/api/games/add", { games: picks }));
      const ok = r.games.filter((x) => !x.skipped).map((x) => x.name);
      const noArt = r.games.filter((x) => !x.skipped && !(x.art || []).length).map((x) => x.name);
      if (r.was_running && !r.restarted) toast(tr("Games added, but Steam did not start again. Start it yourself."), { error: true, ms: 9000 });
      else toast(ok.length ? tr("Added {names}.", { names: ok.join(", ") }) + (r.was_running ? " " + tr("Steam is restarting.") : "") : tr("Nothing new to add."), { ms: 7000 });
      if (noArt.length) toast(tr("No artwork found for {names}. Open it in the Library to pick a store page.", { names: noArt.join(", ") }), { ms: 9000 });
      location.hash = "#library";
    } catch (e) { toast(tr("Could not add games: {error}", { error: trErr(e.message) }), { error: true, ms: 9000 }); }
  }
}

async function renderThemes() {
  view.replaceChildren(h("div", { class: "empty" }, tr("Loading themes...")));
  await refreshStatus();
  const m = state.status.millennium;
  let installed = { active: "default", themes: [] };
  try { installed = await api("/api/themes/installed"); } catch {}

  const dk = state.status.deck || {};
  const onDeck = dk.steamos || dk.steam_deck || dk.decky;
  const engine = state.status.theme_engine || "auto";
  const showDeck = engine === "decky" || engine === "both" || (engine === "auto" && onDeck);
  const showMill = engine !== "decky";
  const setupInfo = await api("/api/setup").catch(() => ({}));
  const ms = setupInfo.millennium || {};
  const head = h("div", { class: "page-head" },
    h("div", {}, h("h1", {}, tr("Steam themes")),
      h("div", { class: "sub" }, !showDeck ? tr("Powered by Millennium. Applying a theme restarts Steam.")
        : !showMill ? gm("Game Mode themes use CSS Loader.", "Big Picture themes use CSS Loader.")
        : gm("Game Mode themes use CSS Loader. Desktop Mode themes use Millennium.", "Big Picture themes use CSS Loader. Desktop themes use Millennium."))));

  const notice = m.installed
    ? null
    : h("div", { class: "notice warn" }, h("div", {},
        h("h3", {}, tr("Millennium is not installed")),
        h("p", {}, tr("Themes are loaded into Steam by Millennium, a free open-source mod loader. Install it once, start Steam, then come back here.")),
        ms.possible ? h("div", { class: "setup-row" },
          h("button", { class: "btn btn-green", onclick: () => runSetup("millennium") }, tr("Install Millennium")),
          h("small", {}, ms.how === "window"
            ? tr("Downloads Millennium's official installer and opens it: click Install in it.")
            : tr("Opens a terminal with Millennium's official installer: type your password there when it asks.")))
        : ms.reason === "steamos" ? h("p", {}, tr("Millennium does not support SteamOS. Use the Game Mode themes instead."))
        : ms.reason === "terminal" ? h("p", {}, tr("Run this in a terminal:") + " ", h("code", {}, ms.command)) : "",
        h("p", { class: "sub" }, tr("Or install it yourself:") + " "),
        state.status.platform === "windows"
          ? h("p", {}, tr("Windows: run the "), h("a", { href: "https://github.com/SteamClientHomebrew/Installer/releases/latest", target: "_blank", rel: "noopener" }, tr("Millennium installer")), ".")
          : h("p", {}, tr("Arch Linux: "), h("code", {}, "yay -S millennium"), "  ·  " + tr("other distros: see") + " ",
              h("a", { href: "https://docs.steambrew.app/users/getting-started/installation", target: "_blank", rel: "noopener" }, tr("the install guide")), "."),
        h("p", {}, h("small", {}, tr("Flatpak and Snap versions of Steam are not supported by Millennium.")))));

  const instGrid = h("div", { class: "theme-grid" });
  const defaultCard = themeCard({ name: tr("Default Steam"), author: "Valve", description: tr("Steam's normal look, no theme applied."), folder: "default" },
    { active: installed.active === "default", installedMode: true });
  instGrid.append(defaultCard, ...installed.themes.map((t) => themeCard(t, { active: installed.active === t.folder, installedMode: true })));

  const galGrid = h("div", { class: "theme-grid" }, h("div", { class: "empty" }, tr("Loading the theme library...")));
  const tagRow = h("div", { class: "tag-row" });
  const installedByRepo = new Set(installed.themes.map((t) => t.folder.toLowerCase()));

  const comGrid = h("div", { class: "theme-grid" });
  const comBar = h("div", { class: "toolbar" });
  const linkInput = h("input", { type: "text", class: "link-input", placeholder: "https://github.com/owner/repo" });
  const linkBtn = h("button", { class: "btn btn-sm", disabled: !m.installed, onclick: () => installFromLink(linkInput.value) }, tr("Install from link"));
  linkInput.addEventListener("keydown", (e) => { if (e.key === "Enter" && m.installed) installFromLink(linkInput.value); });

  const search = h("input", { type: "search", placeholder: tr("Search themes"), value: state.themeQuery });
  const deck = showDeck ? deckSection(dk, setupInfo) : null;
  const desktopOnly = showDeck ? h("div", { class: "notice" }, h("div", {},
    h("h3", {}, tr("Desktop only")),
    h("p", {}, gm("The themes below change Steam in Desktop Mode. They do nothing in Game Mode: for that, use the Game Mode themes above.",
      "The themes below change the normal Steam window. They do nothing in Big Picture: for that, use the Big Picture themes above.")))) : null;

  // people on a normal pc would never find the decky option otherwise
  const deckyHint = engine === "auto" && !showDeck ? h("div", { class: "notice slim" },
    h("p", { class: "grow" }, tr("Want themes for Big Picture too? They come from CSS Loader, which you can turn on in Settings.")),
    h("button", { class: "btn btn-sm", onclick: () => { location.hash = "#settings"; } }, tr("Settings"))) : "";
  view.replaceChildren(head,
    h("div", { class: "toolbar search-bar" }, search), deckyHint,
    ...(deck ? deck.parts : []));
  if (!showMill) {
    search.addEventListener("input", () => { state.themeQuery = search.value; deck.fill(); });
    return;
  }
  view.append(
    showDeck ? h("h2", { class: "group-title" }, gm("Desktop Mode themes (Millennium)", "Desktop themes (Millennium)")) : "",
    desktopOnly || "", notice || "",
    h("div", { class: "section-title" }, tr("Installed")), instGrid,
    h("div", { class: "section-title" }, tr("Browse themes")),
    h("div", { class: "toolbar" }, h("button", { class: "btn btn-ghost btn-sm", onclick: () => loadGallery(true) }, tr("Refresh list"))),
    tagRow, galGrid,
    h("div", { class: "section-title" }, tr("Community themes")),
    h("div", { class: "notice warn" }, h("div", {},
      h("h3", {}, tr("Not reviewed by Millennium")),
      h("p", {}, tr("These themes come straight from GitHub. Nobody has checked them. A theme that runs scripts can do anything you can do in Steam while you are logged in, so prefer popular, recently updated themes from authors you trust.")))),
    h("div", { class: "link-row" }, linkInput, linkBtn),
    comBar, comGrid);

  function fillCommunity() {
    const q = state.themeQuery.toLowerCase();
    const list = (state.community || []).filter((t) => !q || `${t.name} ${t.author} ${t.description} ${t.owner}`.toLowerCase().includes(q));
    comGrid.replaceChildren(...list.map((t) => themeCard(t, { community: true, installed: installedByRepo.has(t.repo.toLowerCase()), canInstall: m.installed })));
    if (!list.length) comGrid.replaceChildren(h("div", { class: "empty" }, tr("No community themes match.")));
  }
  async function loadCommunity(refresh) {
    comBar.replaceChildren(h("span", { class: "sub" }, tr("Searching GitHub...")));
    comGrid.replaceChildren(h("div", { class: "empty" }, tr("Searching GitHub for Millennium themes. The first time takes up to a minute.")));
    try { state.community = await api("/api/themes/community" + (refresh ? "?refresh=1" : "")); }
    catch (e) {
      comGrid.replaceChildren(h("div", { class: "empty" }, tr("Could not load community themes: {error}", { error: trErr(e.message) })));
      comBar.replaceChildren(h("button", { class: "btn btn-ghost btn-sm", onclick: () => loadCommunity(false) }, tr("Try again")));
      return;
    }
    comBar.replaceChildren(h("span", { class: "sub" }, tr("{n} themes, most popular first", { n: state.community.length })),
      h("button", { class: "btn btn-ghost btn-sm", onclick: () => loadCommunity(true) }, tr("Refresh list")));
    fillCommunity();
  }
  if (state.community) { loadCommunity(false); }
  else comGrid.replaceChildren(h("div", { class: "empty" },
    h("button", { class: "btn", onclick: () => loadCommunity(false) }, tr("Show community themes"))));

  function fillGallery() {
    const q = state.themeQuery.toLowerCase();
    const list = (state.gallery || []).filter((t) =>
      (!q || `${t.name} ${t.author} ${t.description}`.toLowerCase().includes(q)) &&
      (!state.themeTag || (t.tags || []).includes(state.themeTag)));
    galGrid.replaceChildren(...list.map((t) => themeCard(t, { installed: installedByRepo.has(t.repo.toLowerCase()), canInstall: m.installed })));
    if (!list.length) galGrid.replaceChildren(h("div", { class: "empty" }, tr("No themes match.")));
  }
  async function loadGallery(refresh) {
    galGrid.replaceChildren(h("div", { class: "empty" }, tr("Loading the theme library...")));
    try { state.gallery = await api("/api/themes/gallery" + (refresh ? "?refresh=1" : "")); }
    catch (e) { galGrid.replaceChildren(h("div", { class: "empty" }, tr("Could not load themes: {error}", { error: trErr(e.message) }))); return; }
    const tags = [...new Set(state.gallery.flatMap((t) => t.tags || []))].sort().slice(0, 30);
    tagRow.replaceChildren(...tags.map((tag) => h("span", {
      class: "chip clickable" + (state.themeTag === tag ? " on" : ""),
      onclick: () => { state.themeTag = state.themeTag === tag ? null : tag; loadGallery(false); },
    }, tag)));
    fillGallery();
  }
  search.addEventListener("input", () => { state.themeQuery = search.value; fillGallery(); if (state.community) fillCommunity(); if (deck) deck.fill(); });
  state.gallery ? (await loadGallery(false)) : loadGallery(false);
}

function deckSection(dk, setupInfo) {
  const ds = (setupInfo || {}).decky || {};
  const instGrid = h("div", { class: "theme-grid" }, h("div", { class: "empty" }, tr("Loading...")));
  const galGrid = h("div", { class: "theme-grid" }, h("div", { class: "empty" }, tr("Loading Deck themes...")));
  const tagRow = h("div", { class: "tag-row" });
  const bar = h("div", { class: "toolbar" });
  let have = [];
  let shown = 24;
  const link = (href, text) => h("a", { href, target: "_blank", rel: "noopener" }, text);
  const win = dk.windows || {};
  const deckyMissing = bp()
    ? h("div", {}, h("p", {}, tr("Big Picture themes are loaded by CSS Loader, a plugin for Decky Loader. Decky's Windows version is new, so expect a rough edge or two.")),
        ds.possible ? h("div", { class: "setup-row" },
          h("button", { class: "btn btn-green", onclick: () => runSetup("decky") }, tr("Install Decky Loader")),
          h("small", {}, tr("Downloads Decky's official Windows build, starts it now and at every login, and turns on the Steam setting it needs.")))
        : ds.reason === "steam" ? h("p", {}, tr("Steam was not found on this PC.")) : "")
    : h("div", {}, h("p", {}, tr("Game Mode themes are loaded by CSS Loader, a plugin for Decky Loader. Install Decky from "),
          link("https://decky.xyz", "decky.xyz"), " " + tr("in Desktop Mode, then install CSS Loader from Decky's store in Game Mode.")),
        ds.possible ? h("div", { class: "setup-row" },
          h("button", { class: "btn btn-green", onclick: () => runSetup("decky") }, tr("Install Decky Loader")),
          h("small", {}, tr("Opens Decky's official installer. It asks for your password in its own window, and helps if you never set one.")))
        : ds.reason === "missing" ? h("p", {}, tr("Decky's installer needs these programs: {names}", { names: ds.missing.join(", ") })) : "");
  const notice = dk.css_loader
    ? h("div", { class: "notice" }, h("div", {},
        h("h3", {}, tr("How to turn a theme on")),
        h("p", {}, gm("Install themes here, then in Game Mode press the ··· button, open CSS Loader and switch the theme on. Its options are there too.",
          "Install themes here, then in Big Picture press Ctrl+2 (or the Steam button + A), open CSS Loader and switch the theme on. Its options are there too."))))
    : h("div", { class: "notice warn" }, h("div", {},
        h("h3", {}, dk.decky ? tr("CSS Loader is not installed") : tr("Decky Loader is not installed")),
        dk.decky
          ? h("p", {}, gm("In Game Mode, press the ··· button, open Decky, open its store and install CSS Loader. Then come back here.",
              "Restart Steam and open Big Picture, press Ctrl+2 (or the Steam button + A), open Decky, open its store and install CSS Loader. Then come back here."))
          : deckyMissing));
  const fixes = [];
  if (bp() && dk.decky && win.cef_flag === false) fixes.push(h("div", { class: "notice warn" }, h("div", {},
    h("h3", {}, tr("Decky cannot reach Steam")),
    h("p", {}, tr("Decky needs Steam's debugging switch: an empty file named .cef-enable-remote-debugging in the Steam folder.")),
    h("div", { class: "setup-row" }, h("button", { class: "btn", onclick: () => setupFix("cef-flag", tr("Done. Restart Steam so Decky can load.")) }, tr("Add it"))))));
  if (bp() && dk.css_loader && !win.developer_mode && !win.themes_linked) fixes.push(h("div", { class: "notice warn" }, h("div", {},
    h("h3", {}, tr("Turn on Developer Mode")),
    h("p", {}, tr("CSS Loader needs it on Windows to link its themes into Steam. Without it, themes with their own pictures or fonts look broken. Turn it on, then restart your PC.")),
    h("div", { class: "setup-row" }, h("button", { class: "btn", onclick: () => setupFix("developer-mode", tr("Windows Settings is open: switch Developer Mode on.")) }, tr("Open the setting"))))));

  const fillInstalled = () => {
    const pic = (t) => (state.deckThemes || []).find((g) => [g.name, g.theme_name].some((n) => n && n.toLowerCase() === t.name.toLowerCase()));
    instGrid.replaceChildren(...have.map((t) => deckCard({ ...t, header_image: (pic(t) || {}).header_image, id: t.id || (pic(t) || {}).id,
      url: (pic(t) || {}).url }, { installedMode: true })));
    if (!have.length) instGrid.replaceChildren(h("div", { class: "empty" }, gm("No Game Mode themes installed yet.", "No Big Picture themes installed yet.")));
  };
  const installedAs = (t) => have.find((x) => x.id === t.id || [t.name, t.theme_name].some((n) => n && n.toLowerCase() === x.name.toLowerCase()));
  const isInstalled = (t) => !!installedAs(t);
  function fill() {
    const q = state.themeQuery.toLowerCase();
    const list = (state.deckThemes || []).filter((t) =>
      (!q || `${t.name} ${t.author} ${t.tags.join(" ")}`.toLowerCase().includes(q)) &&
      (!state.deckTag || t.tags.includes(state.deckTag)));
    galGrid.replaceChildren(...list.slice(0, shown).map((t) => deckCard(t, { installed: isInstalled(t), folder: (installedAs(t) || {}).folder, can: dk.css_loader })));
    if (list.length > shown) galGrid.append(h("div", { class: "more" },
      h("button", { class: "btn btn-ghost", onclick: () => { shown += 48; fill(); } }, tr("Show more ({n} left)", { n: list.length - shown }))));
    if (!list.length) galGrid.replaceChildren(h("div", { class: "empty" }, tr("No Deck themes match.")));
    bar.replaceChildren(h("span", { class: "sub" }, tr("{n} themes, most downloaded first", { n: list.length })),
      h("button", { class: "btn btn-ghost btn-sm", onclick: () => load(true) }, tr("Refresh list")));
  }
  async function load(refresh) {
    try { have = await api("/api/deck/installed"); } catch { have = []; }
    fillInstalled();
    if (!state.deckThemes || refresh) {
      galGrid.replaceChildren(h("div", { class: "empty" }, tr("Loading Deck themes...")));
      try { state.deckThemes = await api("/api/deck/themes" + (refresh ? "?refresh=1" : "")); }
      catch (e) { galGrid.replaceChildren(h("div", { class: "empty" }, tr("Could not load Deck themes: {error}", { error: trErr(e.message) }))); return; }
    }
    fillInstalled();
    const tags = [...new Set(state.deckThemes.flatMap((t) => t.tags))].sort();
    tagRow.replaceChildren(...tags.map((tag) => h("span", {
      class: "chip clickable" + (state.deckTag === tag ? " on" : ""),
      onclick: () => { state.deckTag = state.deckTag === tag ? null : tag; load(false); },
    }, tag)));
    fill();
  }
  load(false);
  return {
    fill,
    parts: [h("h2", { class: "group-title" }, gm("Game Mode themes (CSS Loader)", "Big Picture themes (CSS Loader)")), notice, ...fixes,
      h("div", { class: "section-title" }, tr("Installed")), instGrid,
      h("div", { class: "section-title" }, tr("Browse Deck themes")), bar, tagRow, galGrid],
  };
}

const compact = (n) => n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "k" : String(n);
function deckCard(t, o) {
  const img = safeUrl(t.header_image);
  const chips = h("div", { class: "chips" },
    o.installedMode ? (t.target && h("span", { class: "chip" }, t.target)) : (t.tags || []).slice(0, 3).map((x) => h("span", { class: "chip" }, x)),
    t.version && h("span", { class: "chip" }, "v" + t.version),
    o.installedMode && (t.enabled
      ? h("span", { class: "chip ok", title: tr("Switched on in CSS Loader") }, tr("On"))
      : h("span", { class: "chip", title: gm("Switch it on in Game Mode: ··· button > CSS Loader", "Switch it on in Big Picture: Ctrl+2 > CSS Loader") }, tr("Off"))),
    !o.installedMode && t.stars > 0 && h("span", { class: "chip", title: tr("Stars on deckthemes.com") }, "★ " + t.stars),
    !o.installedMode && t.downloads > 0 && h("span", { class: "chip" }, tr("{n} downloads", { n: compact(t.downloads) })),
    !o.installedMode && t.updated && updatedChip(t.updated, true),
    !o.installedMode && !t.supported && h("span", { class: "chip warn" }, tr("Needs a newer CSS Loader")));
  const actions = h("div", { class: "actions" }, ...deckActions(t, o));
  const hasDetails = !!(t.id || t.folder);
  return h("div", { class: "theme" + (t.enabled ? " active" : "") + (hasDetails ? " clickable" : ""),
    title: hasDetails ? tr("Click for details") : null,
    onclick: (e) => { if (hasDetails && !e.target.closest(".actions")) deckDetails(t, o); } },
    h("div", { class: "shot" }, img ? h("img", { src: img, alt: "", loading: "lazy", referrerpolicy: "no-referrer", onerror: (e) => e.target.remove() }) : ""),
    h("div", { class: "info" }, h("h3", {}, t.name), t.author && h("div", { class: "by" }, tr("by {author}", { author: t.author })), chips),
    actions);
}

function deckActions(t, o, inPage) {
  const act = (fn) => () => { if (inPage) closeModal(); fn(); };
  const out = [];
  if (o.installedMode) {
    out.push(h("button", { class: "btn btn-ghost btn-sm", onclick: act(() => removeDeckTheme(t)) }, tr("Remove")));
  } else {
    out.push(h("button", { class: "btn btn-sm" + (o.installed ? " btn-ghost" : ""), disabled: !o.can || t.supported === false,
      onclick: act(() => installDeckTheme(t, o.installed)) }, o.installed ? tr("Update") : tr("Install")));
  }
  const url = safeUrl(t.url) || (t.id ? "https://deckthemes.com/themes/view?themeId=" + t.id : null);
  if (url) out.push(h("a", { href: url, target: "_blank", rel: "noopener" }, "deckthemes ↗"));
  return out;
}

function deckDetails(t, o) {
  const mine = {};
  state.themePage = mine;
  const img0 = safeUrl(t.header_image);
  const hero = h("div", { class: "hero theme-hero" }, h("h2", { class: "logo" }, t.name));
  if (img0) hero.style.backgroundImage = `url("${img0}")`;
  const bar = h("div", { class: "game-bar" }, ...deckActions(t, o, true),
    h("span", { class: "chips" },
      t.version && h("span", { class: "chip" }, "v" + t.version),
      o.installedMode && (t.enabled
        ? h("span", { class: "chip ok", title: tr("Switched on in CSS Loader") }, tr("On"))
        : h("span", { class: "chip", title: gm("Switch it on in Game Mode: ··· button > CSS Loader", "Switch it on in Big Picture: Ctrl+2 > CSS Loader") }, tr("Off")))));
  const live = h("div", { class: "chips t-live" }, h("span", { class: "chip" }, tr("Loading details from deckthemes.com...")));
  const desc = h("div");
  const sections = h("div");
  openModal(h("div", {}, hero, h("div", { class: "game-body" }, bar,
    t.author && h("div", { class: "by" }, tr("by {author}", { author: t.author })), live, desc, sections)));

  const q = new URLSearchParams();
  if (t.id) q.set("id", t.id);
  if (o.folder || t.folder) q.set("folder", o.folder || t.folder);
  api("/api/deck/details?" + q).then((d) => {
    // they already opened another theme, drop this answer
    if (state.themePage !== mine) return;
    live.replaceChildren(...[
      d.live && h("span", { class: "chip" }, "★ " + trn(d.stars, "{n} star", "{n} stars")),
      d.live && d.downloads > 0 && h("span", { class: "chip" }, tr("{n} downloads", { n: compact(d.downloads) })),
      d.updated && updatedChip(d.updated, true),
      ...(d.tags || []).map((x) => h("span", { class: "chip" }, x)),
      d.live && d.supported === false && h("span", { class: "chip warn" }, tr("Needs a newer CSS Loader")),
      d.dependencies && d.dependencies.length > 0 && h("span", { class: "chip", title: tr("Installed with it, because it needs them") },
        tr("Also installs: {names}", { names: d.dependencies.join(", ") })),
      safeUrl(d.source) && h("a", { href: d.source, target: "_blank", rel: "noopener noreferrer", class: "chip" }, tr("Source code") + " ↗"),
      !d.live && h("span", { class: "chip" }, t.id ? tr("Could not reach deckthemes.com.") : tr("Not found on deckthemes.com.")),
    ].filter(Boolean));
    if (o.installedMode && d.live && d.installed_version && newerVersion(d.version, d.installed_version)) {
      bar.insertBefore(h("button", { class: "btn btn-green btn-sm", onclick: () => { closeModal(); installDeckTheme({ ...t, id: d.id }, true); } },
        tr("Update to {version}", { version: "v" + d.version })), bar.firstChild);
    }
    if (d.description) desc.replaceChildren(h("p", { class: "t-desc pre" }, d.description));
    const shots = [...new Set([...(d.images || []), img0].filter((u) => safeUrl(u)))];
    sections.replaceChildren(...[
      shots.length > 0 && screenshotGallery(shots),
      d.options.length > 0 && themeOptions(d.options, gm("Change them in Game Mode: ··· button > CSS Loader > this theme. The highlighted value is the default.",
        "Change them in Big Picture: Ctrl+2 > CSS Loader > this theme. The highlighted value is the default.")),
      !o.installedMode && !o.folder && h("p", { class: "sub" }, tr("Its options show here once it is installed.")),
    ].filter(Boolean));
  }).catch((e) => {
    if (state.themePage !== mine) return;
    live.replaceChildren(h("span", { class: "chip warn" }, trErr(e.message)));
  });
}

async function runSetup(what) {
  const name = what === "decky" ? "Decky Loader" : "Millennium";
  try {
    const r = await busy(tr("Getting the {name} installer...", { name }), () => api("/api/setup/" + what, {}));
    if (r.how === "windows") {
      // nothing to wait for here, the windows install is done when the request returns
      toast(tr("Decky Loader is installed and running. Restart Steam, open Big Picture, press Ctrl+2 and get CSS Loader from Decky's store."), { ms: 15000 });
      renderThemes();
      return;
    }
    toast(what === "decky" ? tr("Decky's installer is open. Follow its windows: it asks for your password.")
      : r.how === "window" ? tr("Millennium's installer is open. Click Install in it, then restart Steam.")
      : tr("A terminal is open with Millennium's installer. Type your password there, then restart Steam when it is done."), { ms: 12000 });
    waitForSetup(what);
  } catch (e) { toast(tr("Could not start the installer: {error}", { error: trErr(e.message) }), { error: true, ms: 9000 }); }
}

async function setupFix(what, done) {
  try {
    await api("/api/setup/" + what, {});
    toast(done, { ms: 9000 });
  } catch (e) { toast(trErr(e.message), { error: true, ms: 9000 }); }
  renderThemes();
}

function waitForSetup(what) {
  clearInterval(state.setupPoll);
  const until = Date.now() + 20 * 60 * 1000;
  state.setupPoll = setInterval(async () => {
    await refreshStatus();
    const st = state.status || {};
    const done = what === "decky" ? (st.deck || {}).decky : (st.millennium || {}).installed;
    if (!done && Date.now() < until) return;
    clearInterval(state.setupPoll);
    if (!done) return;
    toast(what === "decky" ? tr("Decky Loader is installed. Next, CSS Loader: in Game Mode, ··· button > Decky > store.")
      : tr("Millennium is installed. Restart Steam to load it."), { ms: 12000 });
    if ((location.hash || "#library") === "#themes") renderThemes();
  }, 5000);
}

async function installDeckTheme(t, update) {
  try {
    const r = await busy(update ? tr("Updating {name}...", { name: t.name }) : tr("Installing {name}...", { name: t.name }), () => api("/api/deck/install", { id: t.id }));
    const extra = r.installed.length > 1 ? " " + tr("(also needed: {names})", { names: r.installed.slice(1).join(", ") }) : "";
    toast(update ? tr("{name} updated{extra}. Your CSS Loader settings were kept.", { name: t.name, extra })
                 : tr(bp() ? "{name} installed{extra}. Turn it on in Big Picture: Ctrl+2 > CSS Loader." : "{name} installed{extra}. Turn it on in Game Mode: ··· button > CSS Loader.", { name: t.name, extra }), { ms: 9000 });
  } catch (e) { toast(tr("Install failed: {error}", { error: trErr(e.message) }), { error: true }); }
  renderThemes();
}

async function removeDeckTheme(t) {
  if (!confirm(tr("Remove \"{name}\"?", { name: t.name }))) return;
  try {
    await api("/api/deck/uninstall", { folder: t.folder });
    toast(t.enabled ? tr("{name} removed. It stays visible until Steam restarts.", { name: t.name }) : tr("{name} removed.", { name: t.name }), { ms: 7000 });
  } catch (e) { toast(e.message, { error: true }); }
  renderThemes();
}

function themeCard(t, o) {
  const img = safeUrl(t.header_image);
  const chips = h("div", { class: "chips" },
    ...(t.tags || []).slice(0, 4).map((x) => h("span", { class: "chip" }, x)),
    t.has_scripts && h("span", { class: "chip warn", title: tr("This theme runs JavaScript inside Steam. Only install themes you trust.") }, tr("Runs scripts")),
    t.has_options && h("span", { class: "chip accent", title: tr("Configure it in Steam: Settings > Millennium > Themes") }, tr("Has options")),
    t.version && h("span", { class: "chip" }, "v" + t.version),
    o.community && h("span", { class: "chip warn", title: tr("Not in the official Millennium store. Nobody has reviewed it.") }, tr("Not reviewed")),
    o.community && t.stars > 0 && h("span", { class: "chip", title: tr("GitHub stars") }, "★ " + t.stars),
    o.community && t.updated && updatedChip(t.updated));
  const actions = h("div", { class: "actions" }, ...themeActions(t, o));
  const hasDetails = !!(t.owner && t.repo);
  return h("div", { class: "theme" + (o.active ? " active" : "") + (hasDetails ? " clickable" : ""),
    title: hasDetails ? tr("Click for details") : null,
    onclick: (e) => { if (hasDetails && !e.target.closest(".actions")) themeDetails(t, o); } },
    h("div", { class: "shot" }, img ? h("img", { src: img, alt: "", loading: "lazy", referrerpolicy: "no-referrer", onerror: (e) => e.target.remove() }) : "",
      o.active && h("span", { class: "chip ok badge-active" }, tr("ACTIVE"))),
    h("div", { class: "info" }, h("h3", {}, t.name), t.author && h("div", { class: "by" }, tr("by {author}", { author: t.author })),
      t.description && h("div", { class: "desc" }, t.description), chips),
    actions);
}

function themeActions(t, o, inPage) {
  const act = (fn) => () => { if (inPage) closeModal(); fn(); };
  const out = [];
  if (o.installedMode) {
    if (!o.active) out.push(h("button", { class: "btn btn-sm", onclick: act(() => applyTheme(t)) }, tr("Apply")));
    if (t.folder !== "default" && !o.active) out.push(h("button", { class: "btn btn-ghost btn-sm", onclick: act(() => removeTheme(t)) }, tr("Remove")));
    if (o.active) out.push(h("span", { class: "chip ok" }, "✓ " + tr("In use")));
  } else {
    out.push(h("button", { class: "btn btn-sm" + (o.installed ? " btn-ghost" : ""), disabled: !o.canInstall,
      onclick: act(() => installTheme(o.community ? { ...t, community: true } : t, o.installed)) }, o.installed ? tr("Update") : tr("Install")));
  }
  const repoUrl = t.url || (t.owner && t.repo ? `https://github.com/${t.owner}/${t.repo}` : null);
  if (repoUrl) out.push(h("a", { href: repoUrl, target: "_blank", rel: "noopener" }, "GitHub ↗"));
  return out;
}

const newerVersion = (a, b) => {
  const x = String(a || "").split(/[.\-+]/).map(Number), y = String(b || "").split(/[.\-+]/).map(Number);
  for (let i = 0; i < Math.max(x.length, y.length); i++) {
    const p = x[i] || 0, q = y[i] || 0;
    if (isNaN(p) || isNaN(q)) return String(a) !== String(b) && !!a;
    if (p !== q) return p > q;
  }
  return false;
};

function themeDetails(t, o) {
  const mine = {};
  state.themePage = mine;
  const img0 = safeUrl(t.splash_image) || safeUrl(t.header_image);
  const hero = h("div", { class: "hero theme-hero" }, h("h2", { class: "logo" }, t.name));
  if (img0) hero.style.backgroundImage = `url("${img0}")`;
  const chips = h("span", { class: "chips" },
    t.has_scripts && h("span", { class: "chip warn", title: tr("This theme runs JavaScript inside Steam. Only install themes you trust.") }, tr("Runs scripts")),
    t.has_options && h("span", { class: "chip accent" }, tr("Has options")),
    t.version && h("span", { class: "chip" }, "v" + t.version),
    o.community && h("span", { class: "chip warn", title: tr("Not in the official Millennium store. Nobody has reviewed it.") }, tr("Not reviewed")));
  const bar = h("div", { class: "game-bar" }, ...themeActions(t, o, true), chips);
  const live = h("div", { class: "chips t-live" }, h("span", { class: "chip" }, tr("Loading details from GitHub...")));
  const sections = h("div");
  openModal(h("div", {}, hero, h("div", { class: "game-body" }, bar,
    t.author && h("div", { class: "by" }, tr("by {author}", { author: t.author })),
    t.description && h("p", { class: "t-desc" }, t.description),
    live, sections)));

  api(`/api/themes/details?owner=${encodeURIComponent(t.owner)}&repo=${encodeURIComponent(t.repo)}`).then((d) => {
    if (state.themePage !== mine) return;
    const fresh = d.theme || {};
    live.replaceChildren(...[
      d.live && d.stars != null && h("span", { class: "chip" }, "★ " + trn(d.stars, "{n} star", "{n} stars")),
      d.live && d.forks > 0 && h("span", { class: "chip" }, trn(d.forks, "{n} fork", "{n} forks")),
      d.updated && updatedChip(d.updated),
      d.license && h("span", { class: "chip" }, tr("License: {license}", { license: d.license })),
      d.archived && h("span", { class: "chip warn", title: tr("The author no longer updates this theme.") }, tr("Archived")),
      ...(d.topics || []).filter((x) => !/^(steam|millennium|theme|steam-?theme|millennium-?theme|css)$/i.test(x)).slice(0, 6)
        .map((x) => h("span", { class: "chip" }, x)),
      d.homepage && h("a", { href: d.homepage, target: "_blank", rel: "noopener noreferrer", class: "chip" }, tr("Website") + " ↗"),
      !d.live && h("span", { class: "chip", title: tr("GitHub's limit is reached for now, so stars and dates are missing. They come back within an hour.") }, tr("Stars and dates unavailable")),
    ].filter(Boolean));
    if (o.installedMode && fresh.version && t.version && newerVersion(fresh.version, t.version)) {
      bar.insertBefore(h("button", { class: "btn btn-green btn-sm", onclick: () => { closeModal(); installTheme(t, true); } },
        tr("Update to {version}", { version: "v" + fresh.version })), bar.firstChild);
    }
    const base = { img: d.raw_base, link: d.url + "/blob/HEAD/" };
    const shots = themeScreenshots(d.readme, base, [fresh.splash_image, fresh.header_image, t.splash_image, t.header_image]);
    sections.replaceChildren(...[
      shots.length > 0 && screenshotGallery(shots),
      d.options.length > 0 && themeOptions(d.options),
      d.readme && readmeSection(d.readme, base),
    ].filter(Boolean));
  }).catch(() => {
    if (state.themePage !== mine) return;
    live.replaceChildren(h("span", { class: "chip warn" }, tr("Could not load the details from GitHub.")));
  });
}

const BADGE = /shields\.io|badgen\.net|badge|komarev|visitor|star-history|contrib\.rocks|avatars\.githubusercontent|\.svg(\?|#|$)/i;
function themeScreenshots(readme, base, extra) {
  const urls = [];
  for (const u of extra) { const x = mdUrl(u, base.img); if (x) urls.push(x); }
  const text = (readme || "").replace(/<!--[\s\S]*?-->/g, "");
  for (const m of text.matchAll(/!\[[^\]]*\]\(\s*<?([^)\s>]+)|<img\b[^>]*?\bsrc\s*=\s*["']([^"']+)["']/gi)) {
    const x = mdUrl(m[1] || m[2], base.img);
    if (x) urls.push(x);
  }
  return [...new Set(urls)].filter((u) => !BADGE.test(u)).slice(0, 14);
}

function screenshotGallery(urls) {
  const big = h("img", { src: urls[0], alt: "", referrerpolicy: "no-referrer" });
  const link = h("a", { href: urls[0], target: "_blank", rel: "noopener noreferrer", title: tr("Open full size") }, big);
  const thumbs = h("div", { class: "t-thumbs" });
  const pick = (u, el) => { big.src = u; link.href = u; thumbs.querySelectorAll("img").forEach((x) => x.classList.toggle("on", x === el)); };
  for (const u of urls) {
    const im = h("img", { src: u, alt: "", loading: "lazy", referrerpolicy: "no-referrer",
      onerror: (e) => e.target.remove() });
    im.addEventListener("click", () => pick(u, im));
    thumbs.append(im);
  }
  thumbs.firstChild && thumbs.firstChild.classList.add("on");
  return h("div", {}, h("div", { class: "section-title" }, tr("Screenshots")),
    h("div", { class: "t-gallery" }, link, urls.length > 1 ? thumbs : ""));
}

function themeOptions(options, note) {
  const rows = options.map((op) => h("div", { class: "t-opt" },
    h("div", {}, h("b", {}, op.name), op.tab && h("span", { class: "sub" }, "  ·  " + op.tab), op.description && h("small", {}, op.description)),
    h("div", { class: "chips" }, ...(op.values.length ? op.values : [op.default]).map((v) =>
      h("span", { class: "chip" + (v === op.default ? " accent" : ""), title: v === op.default ? tr("Default") : null }, v)))));
  const list = h("div", { class: "t-opts" }, ...rows.slice(0, 6));
  const more = rows.length > 6 && h("button", { class: "btn btn-ghost btn-sm", onclick: () => { list.replaceChildren(...rows); more.remove(); } },
    tr("Show all {n}", { n: rows.length }));
  return h("div", {}, h("div", { class: "section-title" }, tr("Theme options ({n})", { n: options.length })),
    h("p", { class: "sub" }, note || tr("Change them in Steam after applying the theme: Settings > Millennium > Themes. The highlighted value is the default.")),
    list, more || "");
}

function readmeSection(text, base) {
  const body = h("div", { class: "md collapsed" }, ...mdRender(text, base));
  const toggle = h("button", { class: "btn btn-ghost btn-sm", onclick: () => {
    const open = body.classList.toggle("collapsed");
    toggle.textContent = open ? tr("Show more") : tr("Show less");
  } }, tr("Show more"));
  return h("div", {}, h("div", { class: "section-title" }, tr("About this theme")), body, toggle);
}

// only https links and pictures make it through, relative ones point at the repo
function mdUrl(u, base) {
  if (!u) return null;
  u = String(u).trim();
  if (/^\/\//.test(u)) u = "https:" + u;
  else if (/^http:\/\//i.test(u)) u = "https://" + u.slice(7);
  else if (!/^https:\/\//i.test(u)) {
    if (/^[a-z][a-z0-9+.-]*:/i.test(u) || u.startsWith("#")) return null;
    try { u = new URL(u.replace(/^(\.\/|\/)+/, ""), base).href; } catch { return null; }
  }
  u = u.replace(/^https:\/\/github\.com\/([^/]+)\/([^/]+)\/blob\/(.+\.(png|jpe?g|gif|webp|avif))(\?.*)?$/i, "https://github.com/$1/$2/raw/$3");
  return safeUrl(u);
}

const ENTITIES = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " ", "#39": "'", mdash: "-", ndash: "-", hellip: "..." };
const unescapeHtml = (s) => s.replace(/&(#?\w+);/g, (m, e) => ENTITIES[e] ?? (/^#\d+$/.test(e) ? String.fromCodePoint(+e.slice(1)) : m));

function mdInline(s, base) {
  const re = /(!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\))|(\[((?:!\[[^\]]*\]\([^)]*\)|[^\]])+)\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\))|(`([^`]+)`)|(\*\*([^*]+)\*\*|__([^_]+)__)|(\*([^*\s][^*]*?)\*|(?<![\w])_([^_]+)_(?![\w]))|(<img\b[^>]*>)|(<br\s*\/?>)|(<a\b[^>]*?href\s*=\s*["']([^"']+)["'][^>]*>([\s\S]*?)<\/a>)|(<\/?[a-zA-Z][^>]*>)|(https:\/\/[^\s<>()]+[^\s<>().,!?:;'"])/g;
  const out = [];
  let last = 0, m;
  const text = (x) => { if (x) out.push(unescapeHtml(x)); };
  const img = (src, alt) => { const u = mdUrl(src, base.img); return u ? h("img", { src: u, alt: alt || "", loading: "lazy", referrerpolicy: "no-referrer" }) : null; };
  const link = (href, kids) => {
    const u = /^#/.test(href || "") ? null : mdUrl(href, base.link);
    return u ? h("a", { href: u, target: "_blank", rel: "noopener noreferrer" }, ...kids) : h("span", {}, ...kids);
  };
  while ((m = re.exec(s))) {
    text(s.slice(last, m.index));
    if (m[1]) out.push(img(m[3], m[2]));
    else if (m[4]) out.push(link(m[6], mdInline(m[5], base)));
    else if (m[7]) out.push(h("code", {}, unescapeHtml(m[8])));
    else if (m[9]) out.push(h("b", {}, ...mdInline(m[10] || m[11], base)));
    else if (m[12]) out.push(h("i", {}, ...mdInline(m[13] || m[14], base)));
    else if (m[15]) {
      const src = /\bsrc\s*=\s*["']([^"']+)["']/i.exec(m[15]), alt = /\balt\s*=\s*["']([^"']*)["']/i.exec(m[15]);
      if (src) out.push(img(src[1], alt && alt[1]));
    } else if (m[16]) out.push(h("br"));
    else if (m[17]) out.push(link(m[18], mdInline(m[19], base)));
    else if (m[21]) out.push(link(m[21], [m[21]]));
    last = re.lastIndex;
  }
  text(s.slice(last));
  return out.filter(Boolean);
}

function mdRender(src, base) {
  const lines = src.replace(/\r/g, "").replace(/<!--[\s\S]*?-->/g, "").split("\n");
  const out = [];
  let para = [], list = null, quote = null;
  const flush = () => {
    if (para.length) { const kids = mdInline(para.join(" "), base); if (kids.length) out.push(h("p", {}, ...kids)); para = []; }
    if (list) { out.push(list); list = null; }
    if (quote) { out.push(quote); quote = null; }
  };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    let m;
    if (/^\s*(```|~~~)/.test(line)) {
      flush();
      const code = [];
      for (i++; i < lines.length && !/^\s*(```|~~~)/.test(lines[i]); i++) code.push(lines[i]);
      out.push(h("pre", {}, code.join("\n")));
    } else if ((m = /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/.exec(line))) {
      flush();
      out.push(h("h" + Math.min(6, m[1].length + 2), {}, ...mdInline(m[2], base)));
    } else if (/^\s{0,3}([-*_])(\s*\1){2,}\s*$/.test(line)) {
      flush(); out.push(h("hr"));
    } else if (/^\s*\|.*\|\s*$/.test(line)) {
      flush();
      const table = h("table");
      for (; i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i]); i++) {
        if (/^\s*\|[\s:|-]+\|\s*$/.test(lines[i])) continue;
        const cells = lines[i].trim().slice(1, -1).split("|");
        table.append(h("tr", {}, ...cells.map((c) => h("td", {}, ...mdInline(c.trim(), base)))));
      }
      i--;
      out.push(table);
    } else if ((m = /^\s*(?:[-*+]|\d+[.)])\s+(.*)$/.exec(line))) {
      const ordered = /^\s*\d/.test(line);
      if (para.length || quote) { const l = list; list = null; flush(); list = l; }
      if (!list || list.tagName !== (ordered ? "OL" : "UL")) { if (list) out.push(list); list = h(ordered ? "ol" : "ul"); }
      list.append(h("li", {}, ...mdInline(m[1], base)));
    } else if ((m = /^\s*>\s?(.*)$/.exec(line))) {
      if (para.length || list) flush();
      if (!quote) quote = h("blockquote");
      quote.append(...mdInline(m[1], base), " ");
    } else if (!line.trim()) {
      flush();
    } else {
      if (list || quote) flush();
      para.push(line.trim());
    }
  }
  flush();
  return out;
}

function updatedChip(iso, calm) {
  const d = new Date(iso + "T00:00:00Z");
  if (isNaN(d)) return null;
  const old = Date.now() - d.getTime() > 365 * 864e5;
  const year = d.getUTCFullYear();
  if (calm && old) return h("span", { class: "chip" }, tr("Updated {date}", { date: year }));
  const monthYear = new Intl.DateTimeFormat(LANG, { month: "short", year: "numeric", timeZone: "UTC" }).format(d);
  return old
    ? h("span", { class: "chip bad", title: tr("May not work with the current Steam") }, tr("Not updated since {year}", { year }))
    : h("span", { class: "chip" }, tr("Updated {date}", { date: monthYear }));
}

function confirmInstall(t) {
  const lines = [];
  if (t.community || t.official === false)
    lines.push(tr("\"{name}\" is a community theme from GitHub ({repo}). It is not in the official Millennium store and nobody has reviewed it.", { name: t.name, repo: `${t.owner}/${t.repo}` }));
  if (t.has_scripts)
    lines.push(lines.length ? tr("It runs JavaScript inside Steam, where you are logged in. Only install it if you trust its author.")
      : tr("\"{name}\" runs JavaScript inside Steam, where you are logged in. Only install it if you trust its author.", { name: t.name }));
  if (!lines.length) return true;
  return confirm(lines.join("\n\n") + "\n\n" + tr("Install it?"));
}

async function installFromLink(text) {
  if (!text.trim()) { toast(tr("Paste a GitHub link first."), { error: true }); return; }
  let t;
  try { t = await busy(tr("Checking the theme..."), () => api("/api/themes/inspect?repo=" + encodeURIComponent(text.trim()))); }
  catch (e) { toast(e.message, { error: true, ms: 8000 }); return; }
  installTheme(t, false);
}

async function installTheme(t, update) {
  if (!update && !confirmInstall(t)) return;
  try {
    await busy(update ? tr("Updating {name}...", { name: t.name }) : tr("Installing {name}...", { name: t.name }), () => api("/api/themes/install", { owner: t.owner, repo: t.repo }));
    toast(update ? tr("{name} updated. Apply it from the Installed section.", { name: t.name }) : tr("{name} installed. Apply it from the Installed section.", { name: t.name }));
  } catch (e) { toast(tr("Install failed: {error}", { error: trErr(e.message) }), { error: true }); }
  renderThemes();
}

async function applyTheme(t) {
  if (state.status.steam_running && !confirm(tr("Apply \"{name}\"?", { name: t.name }) + " " + tr("Steam will close and reopen."))) return;
  try {
    const r = await busy(tr("Applying {name}... Steam will restart.", { name: t.name }), () => api("/api/themes/apply", { folder: t.folder }));
    if (r.was_running && !r.restarted) toast(tr("Theme set, but Steam did not start again. Start it yourself."), { error: true, ms: 9000 });
    else toast(r.was_running ? tr("{name} applied. Steam is restarting.", { name: t.name }) : tr("{name} will be used next time you start Steam.", { name: t.name }));
  } catch (e) { toast(tr("Could not apply: {error}", { error: trErr(e.message) }), { error: true }); }
  await applyThemeColors();
  renderThemes();
}

async function removeTheme(t) {
  if (!confirm(tr("Remove \"{name}\"?", { name: t.name }))) return;
  try { await api("/api/themes/uninstall", { folder: t.folder }); toast(tr("{name} removed.", { name: t.name })); }
  catch (e) { toast(e.message, { error: true }); }
  renderThemes();
}

async function renderSettings() {
  const [s, pr, sp, sl, upd] = await Promise.all([api("/api/settings"), api("/api/proton").catch(() => null),
    api("/api/steam/start-page").catch(() => null), api("/api/steam/language").catch(() => null), checkUpdate(), refreshStatus()]);
  const st = state.status;
  let timer;
  const save = () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      try { await api("/api/settings", s); toast(tr("Settings saved."), { ms: 1800 }); }
      catch (e) { toast(e.message, { error: true }); }
    }, 400);
  };
  const sw = (checked, onchange) => {
    const input = h("input", { type: "checkbox" });
    input.checked = checked;
    input.addEventListener("change", () => onchange(input.checked));
    return h("label", { class: "switch" }, input, h("span"));
  };
  const row = (title, desc, control) => h("div", { class: "row" }, h("div", { class: "label" }, h("b", {}, title), desc && h("small", {}, desc)), control);

  const watcherSw = sw(st.watcher.enabled, async (on) => {
    try {
      const w = await api("/api/watcher", { enabled: on });
      toast(w.enabled ? tr("Automatic artwork is on.") : tr("Automatic artwork is off."));
    } catch (e) { toast(e.message, { error: true }); }
    renderSettings();
  });

  const updText = h("span", { class: "upd-text" });
  const showUpdate = (u) => {
    if (u && !u.enabled) updText.replaceChildren(tr("Update checks are off."));
    else if (!u || !u.latest) updText.replaceChildren(tr("Could not get the latest version from GitHub."));
    else if (u.newer) updText.replaceChildren(h("a", { href: safeUrl(u.url), target: "_blank", rel: "noopener" },
      tr("Version {version} is available.", { version: u.latest })), " " + tr(UPDATE_HOW[u.install] || UPDATE_HOW.zip));
    else updText.replaceChildren(tr("You have the latest version."));
  };
  showUpdate(upd);
  const checkNow = h("button", { class: "btn btn-ghost btn-sm", onclick: async () => {
    checkNow.disabled = true; updText.replaceChildren(tr("Checking..."));
    showUpdate(await checkUpdate(true)); checkNow.disabled = false;
  } }, tr("Check now"));

  const thrLabel = h("span", { class: "chip" }, Math.round(s.match_threshold * 100) + "%");
  const thr = h("input", { type: "range", min: "0.3", max: "0.95", step: "0.05", value: String(s.match_threshold) });
  thr.addEventListener("input", () => { s.match_threshold = parseFloat(thr.value); thrLabel.textContent = Math.round(s.match_threshold * 100) + "%"; save(); });

  const ignore = h("textarea", { placeholder: tr("One folder name per line, e.g. Repacks") });
  ignore.value = (s.ignore_folders || []).join("\n");
  ignore.addEventListener("input", () => { s.ignore_folders = ignore.value.split("\n"); save(); });

  const artNames = { cover: [tr("Cover"), tr("Portrait box art in the library grid")], wide: [tr("Wide banner"), tr("Shown in recent games and lists")],
    hero: [tr("Hero"), tr("Big banner at the top of the game page")], logo: [tr("Logo"), tr("Drawn over the hero banner")], icon: [tr("Icon"), tr("Small icon in the game list")] };

  view.replaceChildren(
    h("div", { class: "page-head" }, h("div", {}, h("h1", {}, tr("Settings")))),
    h("div", { class: "settings" },
      h("div", { class: "set-card" }, h("h2", {}, tr("Automation")),
        row(tr("Fetch artwork automatically"), tr("When you add a non-Steam game ({mode}, currently {state}).", { mode: tr(st.watcher.mode), state: st.watcher.active ? tr("active") : tr("inactive") }), watcherSw),
        row(tr("Fetch missing artwork now"), tr("Check every shortcut that has no artwork yet."), h("button", { class: "btn btn-ghost", onclick: runNow }, tr("Run now"))),
        row(tr("Desktop notifications"), tr("Show a notification when artwork is added."), sw(s.notifications, (v) => { s.notifications = v; save(); }))),
      h("div", { class: "set-card" }, h("h2", {}, tr("Artwork to download")),
        ...Object.entries(artNames).map(([k, [t, d]]) => row(t, d, sw(s.art[k], (v) => { s.art[k] = v; save(); })))),
      h("div", { class: "set-card" }, h("h2", {}, tr("Matching")),
        row(tr("Match strictness"), tr("Higher means fewer wrong matches but more games left without art."), h("div", { class: "toolbar" }, thr, thrLabel)),
        row(tr("Ignore installers"), tr("Skip setup.exe, unins000.exe and similar."), sw(s.skip_installers, (v) => { s.skip_installers = v; save(); })),
        h("div", { class: "row col" }, h("div", { class: "label" }, h("b", {}, tr("Folders to ignore")),
          h("small", {}, tr("Folder names that are never used as a game name (common ones like bin or x64 are already ignored)."))), ignore)),
      sp && h("div", { class: "set-card" }, h("h2", {}, tr("Steam")),
        row(tr("Steam opens on"), tr("The page Steam shows when it starts. Changing it restarts Steam."), startPageSelect(sp)),
        sl && row(tr("Steam language"), tr("The language of Steam itself. Changing it restarts Steam."), steamLanguageSelect(sl, s))),
      pr && !pr.windows && h("div", { class: "set-card" }, h("h2", {}, tr("Proton")),
        row(tr("Default Proton for new games"), tr("Preselected when you add games from this panel. You can still change it per game."), (() => {
          const autoName = (pr.tools.find((t) => t.id === pr.auto) || { name: pr.auto }).name;
          const sel = h("select", {},
            h("option", { value: "", selected: !pr.setting }, tr("Automatic ({name}, the one most of your games use)", { name: autoName })),
            ...pr.tools.map((t) => h("option", { value: t.id, selected: t.id === pr.setting }, t.name)));
          sel.addEventListener("change", () => { s.default_proton = sel.value; save(); });
          return sel;
        })()),
        h("div", { class: "row" }, h("div", { class: "label" }, h("small", {},
          tr("Games you add through Steam's own \"Add a Non-Steam Game\" use Steam's setting instead: Steam > Settings > Compatibility. To change one game, open it in the Library."))))),
      h("div", { class: "set-card" }, h("h2", {}, tr("Themes")),
        row(tr("Theme engines"), tr("Millennium themes the normal Steam window. CSS Loader, a Decky Loader plugin, themes Big Picture and the Steam Deck's Game Mode."), (() => {
          const sel = h("select", {}, ...[["auto", "Automatic (Decky when it is installed or on a Steam Deck)"], ["millennium", "Millennium only"],
            ["decky", "Decky Loader (CSS Loader) only"], ["both", "Both"]].map(([v, label]) => h("option", { value: v, selected: (s.theme_engine || "auto") === v }, tr(label))));
          sel.addEventListener("change", () => { s.theme_engine = sel.value; save(); });
          return sel;
        })())),
      h("div", { class: "set-card" }, h("h2", {}, tr("Appearance")),
        row(tr("Panel language"), tr("The language of this window."), panelLanguageSelect(s)),
        row(tr("Follow the Steam theme"), tr("Use the colours of the active Millennium theme in this window."),
          sw(localStorage.getItem("followTheme") !== "0", (v) => { localStorage.setItem("followTheme", v ? "1" : "0"); applyThemeColors(); }))),
      h("div", { class: "set-card" }, h("h2", {}, "Stigot"),
        row(tr("Version"), null, h("span", { class: "mono" }, (upd && upd.current) || "")),
        row(tr("Check for updates"), tr("Once a day, asks GitHub for the number of the latest version."),
          sw(s.check_updates !== false, (v) => { s.check_updates = v; save(); setTimeout(async () => showUpdate(await checkUpdate()), 700); })),
        row(tr("Latest version"), updText, checkNow)),
      h("div", { class: "set-card" }, h("h2", {}, tr("About this PC")),
        row(tr("Steam folder"), null, h("span", { class: "mono" }, st.steam_root || tr("not found"))),
        row(tr("Steam accounts"), null, h("span", { class: "mono" }, st.accounts.join(", ") || tr("none with non-Steam games"))),
        row(tr("Millennium"), null, h("span", { class: "mono" }, st.millennium.installed ? tr("installed") : tr("not installed"))),
        row(tr("Decky Loader"), null, h("span", { class: "mono" }, (st.deck || {}).decky ? tr("installed") : tr("not installed"))),
        row(tr("App data and log"), null, h("span", { class: "mono" }, st.data_dir)))));
}

const START_PAGES = { store: "Store", library: "Library", news: "News", friendactivity: "Friend activity", community: "Community" };
function startPageSelect(sp) {
  const known = sp.options.includes(sp.page);
  const sel = h("select", {},
    !known && h("option", { value: "", selected: true, disabled: true }, sp.page ? tr("Other ({page})", { page: sp.page }) : tr("Unknown")),
    ...sp.options.map((k) => h("option", { value: k, selected: k === sp.page }, tr(START_PAGES[k] || k))));
  sel.addEventListener("change", async () => {
    const label = tr(START_PAGES[sel.value] || sel.value);
    if (state.status.steam_running && !confirm(tr("Make Steam open on {page}?", { page: label }) + " " + tr("Steam will close and reopen."))) { sel.value = known ? sp.page : ""; return; }
    try {
      const r = await busy(tr("Setting Steam to open on {page}...", { page: label }), () => api("/api/steam/start-page", { page: sel.value }));
      if (r.was_running && !r.restarted) toast(tr("Saved, but Steam did not start again. Start it yourself."), { error: true, ms: 9000 });
      else toast(tr("Steam now opens on {page}.", { page: label }) + (r.was_running ? " " + tr("Steam is restarting.") : ""));
      sp.page = sel.value;
    } catch (e) { toast(tr("Could not change it: {error}", { error: trErr(e.message) }), { error: true, ms: 9000 }); sel.value = known ? sp.page : ""; }
    refreshStatus();
  });
  return sel;
}

function panelLanguageSelect(s) {
  const steamName = (state.status && state.status.steam_language) || "english";
  const fromSteam = STEAM_TO_PANEL[steamName] || "en";
  const sel = h("select", {},
    h("option", { value: "", selected: !s.ui_language }, tr("Same as Steam ({language})", { language: LANGS[fromSteam] })),
    ...Object.entries(LANGS).map(([k, name]) => h("option", { value: k, selected: k === s.ui_language }, name)));
  sel.addEventListener("change", async () => {
    try { await api("/api/settings", { ui_language: sel.value }); location.reload(); }
    catch (e) { toast(trErr(e.message), { error: true }); }
  });
  return sel;
}

function steamLanguageSelect(sl, s) {
  const sel = h("select", {}, ...sl.options.map((o) => h("option", { value: o.id, selected: o.id === sl.language }, o.name)));
  if (!sl.options.some((o) => o.id === sl.language)) sel.prepend(h("option", { value: sl.language, selected: true }, sl.language));
  sel.addEventListener("change", async () => {
    const name = sel.selectedOptions[0].textContent;
    if (state.status.steam_running && !confirm(tr("Switch Steam to {language}?", { language: name }) + " " + tr("Steam will close and reopen."))) { sel.value = sl.language; return; }
    try {
      const r = await busy(tr("Switching Steam to {language}...", { language: name }), () => api("/api/steam/language", { language: sel.value }));
      sl.language = sel.value;
      if (r.was_running && !r.restarted) toast(tr("Saved, but Steam did not start again. Start it yourself."), { error: true, ms: 9000 });
      else toast(tr("Steam is now in {language}.", { language: name }) + (r.was_running ? " " + tr("Steam is restarting.") : ""));
      if (!s.ui_language && (STEAM_TO_PANEL[sel.value] || "en") !== LANG) setTimeout(() => location.reload(), 1500);
    } catch (e) { toast(tr("Could not change it: {error}", { error: trErr(e.message) }), { error: true, ms: 9000 }); sel.value = sl.language; }
    refreshStatus();
  });
  return sel;
}

async function renderActivity() {
  const box = h("div", { class: "log" }, tr("Loading..."));
  view.replaceChildren(
    h("div", { class: "page-head" }, h("div", {}, h("h1", {}, tr("Activity")), h("div", { class: "sub" }, tr("What the tool has done recently"))),
      h("div", { class: "toolbar" }, h("button", { class: "btn btn-ghost", onclick: renderActivity }, tr("Refresh")))),
    box);
  const { lines } = await api("/api/log");
  box.replaceChildren(...(lines.length ? lines.slice().reverse() : [tr("Nothing yet.")]).map((l) =>
    h("div", { class: /no match/.test(l) ? "miss" : /->/.test(l) ? "ok" : "" }, l.trimEnd())));
}

(async () => {
  try {
    const [s] = await Promise.all([api("/api/settings"), refreshStatus()]);
    const steamLang = STEAM_TO_PANEL[(state.status || {}).steam_language] || "en";
    setLanguage(s.ui_language || steamLang);
  } catch { setLanguage("en"); }
  refreshStatus();
  applyThemeColors();
  route();
  checkUpdate();
})();
setInterval(refreshStatus, 30000);  // also tells the server the tab is still open, it quits when nobody is
