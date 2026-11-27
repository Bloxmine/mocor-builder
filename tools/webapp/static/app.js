"use strict";
// Theme Studio front end. Talks to tools/webapp/server.py (same origin).

const S = {
  meta: null, theme: null, themes: [], lang: 0, view: "menu", module: null,
  imgInfo: {}, imgCache: new Map(), fontFamily: "PhoneStock", fontSeq: 0,
  screen: "idle", sel: { menu: 0, list: 0 }, buildTimer: null,
};
const $ = (s, el = document) => el.querySelector(s);
const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null && v !== false) e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat()) if (k !== null && k !== undefined) e.append(k.nodeType ? k : String(k));
  return e;
};

async function api(path, opts = {}) {
  const r = await fetch(path, opts);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.classList.add("show");
  clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove("show"), 2600);
}
function pickFile(accept) {
  return new Promise(res => {
    const inp = $("#file-input"); inp.value = ""; inp.accept = accept;
    inp.onchange = () => res(inp.files[0] || null); inp.click();
  });
}
const IC = (name, size = 16) => el("img", { src: `/static/vendor/fatcow/${size}/${name}.png`, width: size, height: size, alt: "" });
const head = (icon, title) => el("div", { class: "view-head" }, IC(icon, 32), el("h2", {}, title));
const prettyName = n => n ? n.replace(/^IMAGE_/, "").replace(/_/g, " ").toLowerCase() : "";

// ---------- theme ----------
async function loadThemes(select) {
  S.themes = await api("/api/themes");
  if (!S.themes.length) { await api("/api/themes", { method: "POST", body: JSON.stringify({ name: "my-theme" }) }); S.themes = ["my-theme"]; }
  const sel = $("#theme-select"); sel.replaceChildren(...S.themes.map(t => el("option", { value: t }, t)));
  const want = select || localStorage.getItem("theme") || S.themes[0];
  sel.value = S.themes.includes(want) ? want : S.themes[0];
  await setTheme(sel.value);
}
async function setTheme(name) {
  localStorage.setItem("theme", name);
  S.theme = await api(`/api/theme/${encodeURIComponent(name)}`);
  await applyFont(); updateSummary(); render(); draw();
}
function updateTheme(t) { S.theme = t; updateSummary(); }
function updateSummary() {
  const t = S.theme, n = Object.keys(t.images).length;
  $("#theme-summary").textContent = `${n} image${n === 1 ? "" : "s"} · ${t.font ? "custom font" : "stock font"} · ${Object.keys(t.sounds).length} sound(s)`;
}
function imageUrl(key) {
  return (S.theme && S.theme.images[key]) || (S.imgInfo[key] && S.imgInfo[key].stock) || null;
}
async function ensureInfo(keys) {
  const need = keys.filter(k => !(k in S.imgInfo));
  if (need.length) Object.assign(S.imgInfo, await api("/api/images?" + need.join(",")));
}

// ---------- font ----------
async function applyFont() {
  const src = S.theme && S.theme.font ? S.theme.font.preview : S.meta.stock_font;
  const fam = "PhoneFont" + (++S.fontSeq);
  try {
    const ff = new FontFace(fam, `url(${src})`);
    await ff.load(); document.fonts.add(ff); S.fontFamily = fam;
  } catch (e) { console.warn("font load failed", e); }
  document.documentElement.style.setProperty("--phone-font", `"${S.fontFamily}"`);
}

// ---------- uploads ----------
// ---------- resize modes ----------
const FIT_LABELS = { fill: ["Zoomed in", "fills the frame, crops the edges", "zoom"],
  stretch: ["Stretched", "fills the frame, changes proportions", "layout"], fit: ["Fit", "whole image, bars at the sides", "picture"] };
function renderFit(bitmap, w, h, mode, backdrop) {
  const c = document.createElement("canvas"); c.width = w; c.height = h;
  const g = c.getContext("2d"); g.imageSmoothingQuality = "high";
  const iw = bitmap.width, ih = bitmap.height;
  if (mode === "stretch") g.drawImage(bitmap, 0, 0, w, h);
  else if (mode === "fill") { const k = Math.max(w / iw, h / ih), nw = iw * k, nh = ih * k; g.drawImage(bitmap, (w - nw) / 2, (h - nh) / 2, nw, nh); }
  else { if (backdrop) { g.fillStyle = "#000"; g.fillRect(0, 0, w, h); }
    const k = Math.min(w / iw, h / ih), nw = iw * k, nh = ih * k; g.drawImage(bitmap, (w - nw) / 2, (h - nh) / 2, nw, nh); }
  return c;
}
function chooseFit(bitmap, info) {
  // S60-style dialog with a live preview of each mode at the real target size
  return new Promise(resolve => {
    const backdrop = info.w >= 200 && info.h >= 200;
    const scale = Math.min(1, 150 / info.h, 130 / info.w) * (info.h < 80 ? 2 : 1);
    const close = v => { ov.remove(); document.removeEventListener("keydown", onKey, true); resolve(v); };
    const opts = Object.entries(FIT_LABELS).map(([mode, [label, hint, ic]]) => {
      const cv = renderFit(bitmap, info.w, info.h, mode, backdrop);
      cv.style.width = Math.round(info.w * scale) + "px"; cv.style.height = Math.round(info.h * scale) + "px";
      return el("button", { class: "fit-opt", "data-mode": mode, onclick: () => close(mode) }, el("div", { class: "fit-prev" }, cv),
        el("span", { class: "t" }, IC(ic), label), el("span", { class: "s" }, hint));
    });
    const ov = el("div", { class: "modal" }, el("div", { class: "dialog", role: "dialog", "aria-label": "Resize image" },
      el("div", { class: "panel-head" }, IC("picture_edit"), "Resize image"),
      el("p", { class: "dlg-lead" }, `Your image is ${bitmap.width}×${bitmap.height}; this slot is ${info.w}×${info.h}. How should it be resized?`),
      el("div", { class: "fit-opts" }, opts),
      el("div", { class: "dlg-cba" }, el("button", { class: "sk", onclick: () => close(opts[0].dataset.mode) }, "Select"),
        el("button", { class: "sk", onclick: () => close(null) }, "Cancel"))));
    const onKey = e => {
      const i = opts.indexOf(document.activeElement);
      if (e.key === "ArrowRight" || e.key === "ArrowDown") { e.preventDefault(); opts[(i + 1) % opts.length].focus(); }
      if (e.key === "ArrowLeft" || e.key === "ArrowUp") { e.preventDefault(); opts[(i + opts.length - 1) % opts.length].focus(); }
      if (e.key === "Escape") { e.preventDefault(); close(null); }
    };
    ov.querySelector(".dlg-cba .sk").onclick = () => close((document.activeElement.dataset || {}).mode || "fill");
    ov.addEventListener("click", e => { if (e.target === ov) close(null); });
    document.addEventListener("keydown", onKey, true);
    document.body.append(ov); opts[0].focus();
  });
}
async function uploadImage(key, file) {
  if (!file) return;
  const [m, i] = key.split(":");
  const info = S.imgInfo[key];
  let mode = "fit";
  try {
    const bmp = await createImageBitmap(file);
    const same = Math.abs(bmp.width / bmp.height - info.w / info.h) < 0.03;
    if (!same) { mode = await chooseFit(bmp, info); if (!mode) return; }
    else mode = "fill";
  } catch (e) { toast("Not an image: " + e.message); return; }
  try {
    updateTheme(await api(`/api/theme/${S.theme.name}/image/${m}/${i}?fit=${mode}`, { method: "PUT", body: file }));
    toast(`Image replaced (${FIT_LABELS[mode][0].toLowerCase()})`); render(); draw();
  } catch (e) { toast("Upload failed: " + e.message); }
}
async function refit(key, mode) {
  const [m, i] = key.split(":");
  try {
    updateTheme(await api(`/api/theme/${S.theme.name}/image/${m}/${i}/refit`, { method: "POST", body: JSON.stringify({ fit: mode }) }));
    render(); draw();
  } catch (e) { toast(e.message); }
}
async function resetImage(key) {
  const [m, i] = key.split(":");
  updateTheme(await api(`/api/theme/${S.theme.name}/image/${m}/${i}`, { method: "DELETE" }));
  render(); draw();
}

function tile(info) {
  const key = `${info.module}:${info.index}`;
  const custom = !!S.theme.images[key];
  const src = imageUrl(key);
  const art = el("div", { class: "art", title: "Click or drop a PNG to replace" },
    src ? el("img", { src, alt: info.name || `image ${info.index}`, loading: "lazy" }) : el("span", { class: "none" }, info.kind));
  const t = el("div", { class: "tile" + (custom ? " custom" : "") },
    custom ? el("span", { class: "badge" }, "custom") : null, art,
    el("div", { class: "cap" }, info.name ? el("b", {}, prettyName(info.name)) : null, info.name ? el("br") : null,
      `#${info.index} · ${info.w}×${info.h} · ${info.kind}`),
    custom && S.theme.fits && S.theme.fits[key] ? el("label", { class: "fit-sel", title: "How the image is resized to this slot" }, IC("zoom"),
      (() => { const sel = el("select", { "aria-label": "Resize mode", onchange: e => refit(key, e.target.value) },
        Object.entries(FIT_LABELS).map(([k, [l]]) => el("option", { value: k }, l))); sel.value = S.theme.fits[key]; return sel; })()) : null,
    el("div", { class: "row" },
      el("button", { onclick: async () => uploadImage(key, await pickFile("image/*")) }, IC("picture_edit"), "Replace"),
      custom ? el("button", { class: "danger", onclick: () => resetImage(key) }, IC("arrow_undo"), "Reset") : null));
  art.addEventListener("click", async () => uploadImage(key, await pickFile("image/*")));
  t.addEventListener("dragover", e => { e.preventDefault(); t.classList.add("dragover"); });
  t.addEventListener("dragleave", () => t.classList.remove("dragover"));
  t.addEventListener("drop", e => { e.preventDefault(); t.classList.remove("dragover"); uploadImage(key, e.dataTransfer.files[0]); });
  return t;
}

// ---------- views ----------
function setView(v, mod) {
  S.view = v; S.module = mod ?? null;
  document.querySelectorAll(".tab").forEach(b => b.classList.toggle("active", b.dataset.view === v));
  document.querySelectorAll("#module-list .list-item").forEach(b => b.classList.toggle("active", v === "module" && +b.dataset.id === mod));
  if (v === "menu") setScreen("menu"); else if (v === "status") setScreen("idle"); else if (v === "font") setScreen("text");
  render(); $("#content").focus({ preventScroll: true });
}
async function render() {
  const c = $("#content"); const v = S.view;
  if (v === "menu") return renderMenu(c);
  if (v === "status") {
    const named = Object.values(S.meta.namedStatus);
    await renderKeys(c, "Status bar & idle screen",
      "Boot logo, default wallpaper (240×320), status bar background, and the signal and battery icons (one image per level).",
      [S.meta.sim.wallpaper, ...["NO_SIM", "SIM1", "SIM2", "BATTERY", "SK_MENU", "SK_BACK", "SK_BAR", "LOCK_LEFT", "LOCK_RIGHT"].map(n => S.meta.sim.images[n]), ...named], "monitor_wallpaper");
    c.querySelector(".grid").prepend(logoTile());
    return;
  }
  if (v === "font") return renderFont(c);
  if (v === "colors") return renderColors(c);
  if (v === "sounds") return renderSounds(c);
  if (v === "build") return renderBuild(c);
  if (v === "s40") return renderS40(c);
  if (v === "apps") return renderApps(c);
  if (v === "mods") return renderMods(c);
  if (v === "module") return renderModule(c, S.module);
}
// ---------- main menu: layout (MMI app patch) + icons ----------
const appById = id => S.meta.sim.apps.find(a => a.app === id);
const menuSlots = () => (S.theme && S.theme.menu) || S.meta.sim.slots;
const appLabel = a => textFor(a.text_key, S.lang, a.label[S.lang] || a.label[0]);
function menuShown() { return menuSlots().map(appById).filter(a => a && !a.stk); }  // SIM toolkit hides itself without a SIM
async function saveMenu(slots) {
  try { updateTheme(await api(`/api/theme/${encodeURIComponent(S.theme.name)}/menu`, { method: "PUT", body: JSON.stringify({ slots }) })); }
  catch (e) { toast(e.message); }
  render(); draw();
}
async function renderMenu(c) {
  // NV route (NOTES.md "Main menu"): the build writes NV items 0xca0 (the saved list) + 0x2a8 (the count),
  // so any order works: hide, reorder, and add built-in apps that aren't on the stock menu.
  const sim = S.meta.sim, stock = sim.slots;
  const list = menuSlots().filter(id => id !== null && appById(id));
  const items = list.filter(id => !appById(id).stk), stk = list.filter(id => appById(id).stk);
  const changed = JSON.stringify(list) !== JSON.stringify(stock);
  const save = arr => saveMenu([...arr, ...stk]);
  const rows = items.map((id, k) => {
    const a = appById(id);
    const mv = d => { const j = k + d; if (j < 0 || j >= items.length) return; const nx = items.slice(); [nx[k], nx[j]] = [nx[j], nx[k]]; save(nx); };
    return el("tr", {}, el("td", { class: "id" }, k + 1),
      el("td", {}, el("img", { src: imageUrl(a.key), width: 38, height: 38, alt: "" })),
      el("td", {}, appLabel(a), a.cloud ? el("span", { class: "muted small" }, " (cloud service, may not work)") : null),
      el("td", {},
        el("button", { title: "Move up", onclick: () => mv(-1), disabled: k === 0 ? "" : null }, "▲"),
        el("button", { title: "Move down", onclick: () => mv(1), disabled: k === items.length - 1 ? "" : null }, "▼"),
        el("button", { class: "danger", title: "Remove from the menu", onclick: () => { if (items.length > 1) save(items.filter(x => x !== id)); },
          disabled: items.length <= 1 ? "" : null }, "✕")));
  });
  const addable = sim.apps.filter(a => !a.stk && !list.includes(a.app));
  const add = el("select", { "aria-label": "Add an app", onchange: e => { if (e.target.value) save([...items, +e.target.value]); } },
    el("option", { value: "" }, "＋ Add an app…"),
    addable.map(a => el("option", { value: a.app }, appLabel(a) + (a.cloud ? " (cloud service)" : ""))));
  const iconKeys = [...new Set([...menuShown(), ...sim.apps.filter(a => !a.stk && !list.includes(a.app))].flatMap(a => [a.key, a.big]).filter(Boolean)
    .concat([sim.images.RING, sim.images.BIG_BG]))];
  await ensureInfo(iconKeys);
  if (S.view !== "menu") return;   // another view was opened while the icons loaded
  c.replaceChildren(head("application_view_icons", "Main menu"),
    el("p", { class: "lead" }, "The 3×3 menu grid of the 235 4G: which apps it shows and in which order. Remove apps (for example the games), " +
      "reorder them, or add built-in apps that aren't on the stock menu (Music, Calendar, Calculator, Recorder, Torch…)."),
    el("div", { class: "body" },
      el("div", { class: "row" }, add,
        changed ? el("button", { class: "danger", onclick: () => saveMenu(stock) }, IC("arrow_undo"), "Stock menu") : null,
        el("span", { class: "muted small" }, ` ${items.length} items` + (changed ? " (stock: 21)" : " (stock layout)"))),
      el("p", { class: "muted small" }, "How it works: the phone's own menu settings are changed (NV items 0xca0 and 0x2a8, one appended page each; " +
        "nothing is erased and no code is touched; the app code is signed). The SIM-toolkit entry stays at the end and only appears with a SIM. " +
        "Build, then follow the menu lines in flash_commands.txt."),
      el("table", { class: "strings menu-layout" }, el("thead", {}, el("tr", {}, el("th", {}, "#"), el("th", {}, ""), el("th", {}, "App"), el("th", {}, ""))),
        el("tbody", {}, rows)),
      el("h3", {}, "Icons"),
      el("p", { class: "muted small" }, "76×76 grid icons and 160×160 icons for the one-big-icon menu style, plus the selection ring and the big-icon backdrop. Drop a PNG on a tile to replace it."),
      el("div", { class: "grid" }, iconKeys.filter(k => S.imgInfo[k]).map(k => tile(S.imgInfo[k])))));
}
async function renderKeys(c, title, lead, keys, icon) {
  const v = S.view;
  await ensureInfo(keys);
  if (S.view !== v) return;   // another view was opened meanwhile
  c.replaceChildren(head(icon, title), el("p", { class: "lead" }, lead),
    el("div", { class: "body" }, el("div", { class: "grid" }, keys.filter(k => S.imgInfo[k]).map(k => tile(S.imgInfo[k])))));
}
async function renderModule(c, mi) {
  const mod = S.meta.modules.find(m => m.id === mi);
  const data = await api(`/api/module/${mi}`);
  data.images.forEach(i => S.imgInfo[`${i.module}:${i.index}`] = i);
  const tab = c.dataset.tab === "strings" && data.strings.length ? "strings" : (data.images.length ? "images" : "strings");
  const hd = [head(data.images.length ? "folder_image" : "table", `Module ${mi}`), el("p", { class: "lead" }, mod.label || "")];
  const tabs = el("div", { class: "tabs" },
    el("button", { class: tab === "images" ? "active" : "", onclick: () => { c.dataset.tab = "images"; render(); } }, IC("images"), `Images (${data.images.length})`),
    el("button", { class: tab === "strings" ? "active" : "", onclick: () => { c.dataset.tab = "strings"; render(); } }, IC("table"), `Text (${data.strings.length})`));
  let body;
  if (tab === "images") body = el("div", { class: "grid" }, data.images.map(tile));
  else {
    const L = S.lang;
    const edit = s => {
      const key = `${mi}:${s.id}`, cur = textFor(key, L, s.values[L]);
      const inp = el("input", { type: "text", value: cur, placeholder: s.values[L], "aria-label": `Text ${s.id} (${S.meta.langs[L]})`,
        class: cur !== s.values[L] ? "edited" : "" });
      inp.addEventListener("change", async () => { inp.classList.toggle("edited", inp.value !== s.values[L] && inp.value !== ""); await saveText(mi, s.id, L, inp.value); });
      return inp;
    };
    body = el("table", { class: "strings edit" }, el("thead", {}, el("tr", {}, el("th", {}, "id"), el("th", {}, "English (stock)"),
      el("th", {}, `${S.meta.langs[L]}: your text`))),
      el("tbody", {}, data.strings.map(s => el("tr", {}, el("td", { class: "id" }, s.id), el("td", {}, s.values[0]), el("td", {}, edit(s))))));
    body = el("div", {}, el("p", { class: "muted small" }, `Editing ${S.meta.langs[L]} (switch language above the simulator). Clear a field to go back to the original. Keep texts short: the phone doesn't wrap menu labels.`), body);
  }
  c.replaceChildren(...hd, tabs, el("div", { class: "body" }, body));
}
function renderFont(c) {
  const f = S.theme.font;
  const dz = el("div", { class: "dropzone" }, IC("font_add", 32), " Drop a .ttf or .otf here, or ", el("button", { onclick: async () => uploadFont(await pickFile(".ttf,.otf")) }, IC("font_add"), "choose a file…"));
  dz.addEventListener("dragover", e => { e.preventDefault(); dz.classList.add("dragover"); });
  dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
  dz.addEventListener("drop", e => { e.preventDefault(); dz.classList.remove("dragover"); uploadFont(e.dataTransfer.files[0]); });
  const sample = "Send someone a message! ÀÉÖÜ ğışİ ðþæ €@&";
  c.replaceChildren(head("font", "UI font"),
    el("p", { class: "lead" }, "One vector font is used for every UI language. Your font is converted to the phone's format (TrueType outlines, coarse advance widths) and the preview below is rendered from that converted font, so it shows what the phone will draw. Characters your font lacks fall back to the stock Noto Sans."),
    el("div", { class: "body" }, el("div", { class: "card" },
      el("dl", { class: "kv" }, el("dt", {}, "Current"), el("dd", {}, f ? f.original : "Stock (Noto Sans subset)"),
        f ? [el("dt", {}, "Size"), el("dd", {}, `${(f.size / 1024).toFixed(0)} KB (stock ${(f.stock_size / 1024).toFixed(0)} KB)`),
          el("dt", {}, "Characters"), el("dd", {}, `${f.chars} · ${f.missing} from stock font${f.too_big ? ` · ${f.too_big} too complex (stock used)` : ""}`)] : null),
      el("div", { class: "specimen", style: `font-family: var(--phone-font)` }, sample),
      el("div", { class: "specimen small", style: `font-family: var(--phone-font)` }, "ABCDEFGHIJKLMNOPQRSTUVWXYZ abcdefghijklmnopqrstuvwxyz 0123456789"),
      f ? el("button", { class: "danger", onclick: resetFont }, IC("font_delete"), "Back to stock font") : null),
    el("div", { class: "section" }, dz)));
}
async function uploadFont(file) {
  if (!file) return;
  toast("Converting font…");
  try {
    updateTheme(await api(`/api/theme/${S.theme.name}/font?filename=${encodeURIComponent(file.name)}`, { method: "PUT", body: file }));
    await applyFont(); render(); draw(); toast("Font converted");
  } catch (e) { toast("Font failed: " + e.message); }
}
async function resetFont() {
  updateTheme(await api(`/api/theme/${S.theme.name}/font`, { method: "DELETE" }));
  await applyFont(); render(); draw();
}
function renderSounds(c) {
  const kinds = { mid: "MIDI", mp3: "MP3", wav: "WAV", bin: "empty slot" };
  const rows = S.meta.sounds.map(s => {
    const key = `${s.module}:${s.index}`, custom = S.theme.sounds[key];
    const src = custom || s.url, ext = (custom || s.url).split(".").pop();
    return el("div", { class: "sound-row" }, IC(ext === "mid" ? "music" : "sound", 32),
      el("div", { class: "name" }, el("b", {}, `Sound #${s.index}`), el("span", { class: "muted small" }, `${kinds[s.ext] || s.ext} · ${(s.size / 1024).toFixed(0)} KB${custom ? " · custom" : ""}`)),
      ["mp3", "wav"].includes(ext) ? el("audio", { controls: true, preload: "none", src })
        : ext === "mid" ? el("a", { href: src, download: true }, IC("download"), " download MIDI")
        : el("span", { class: "muted small" }, "empty placeholder slot"),
      el("div", { class: "row" },
        el("button", { onclick: async () => uploadSound(key, await pickFile(".mp3,.wav,.mid")) }, IC("sound_add"), "Replace"),
        custom ? el("button", { class: "danger", onclick: () => resetSound(key) }, IC("arrow_undo"), "Reset") : null));
  });
  const tones = (S.theme.tones || []).map(t => {
    const sel = el("select", { "aria-label": "Sound slot" }, S.meta.sounds.filter(x => x.ext !== "bin").map(x =>
      el("option", { value: `${x.module}:${x.index}` }, `Sound #${x.index} (${x.ext.toUpperCase()}, ${(x.size / 1024).toFixed(0)} KB)`)));
    return el("div", { class: "sound-row" }, IC(t.kind === "ringtone" ? "music" : "comment", 32),
      el("div", { class: "name" }, el("b", {}, t.kind === "ringtone" ? "Theme ringtone" : "Theme message tone"), el("span", {}, t.file)),
      t.file.endsWith(".mid") ? el("span", { class: "muted small" }, "MIDI") : el("audio", { controls: true, preload: "none", src: t.url }),
      el("div", { class: "row" }, sel, el("button", { onclick: async () => {
        const [m, i] = sel.value.split(":");
        try { updateTheme(await api(`/api/theme/${S.theme.name}/sound/${m}/${i}/use-tone`, { method: "POST", body: JSON.stringify({ tone: t.kind }) }));
          toast(`Assigned to sound #${i}`); render(); } catch (e) { toast(e.message); } } }, IC("accept_button"), "Assign")));
  });
  c.replaceChildren(head("sound", "Sounds"),
    tones.length ? el("div", { class: "body section" }, el("div", { class: "card" },
      el("h3", {}, IC("skins"), `Tones from the imported S40 theme`),
      el("p", { class: "muted small" }, "Which slot is the default ringtone or message tone isn't mapped yet; pick the slot you use on the phone."), tones)) : null,
    el("p", { class: "lead" }, "Ringtones, alarm and notification sounds stored in the resource partition. Which slot is used for what is not mapped yet; keep the replacement's format and length similar. MIDI can't be played in the browser."),
    el("div", { class: "body" }, rows));
}
async function uploadSound(key, file) {
  if (!file) return;
  const [m, i] = key.split(":"), ext = file.name.split(".").pop().toLowerCase();
  try { updateTheme(await api(`/api/theme/${S.theme.name}/sound/${m}/${i}?ext=${ext}`, { method: "PUT", body: file })); render(); toast("Sound replaced"); }
  catch (e) { toast("Upload failed: " + e.message); }
}
async function resetSound(key) {
  const [m, i] = key.split(":");
  updateTheme(await api(`/api/theme/${S.theme.name}/sound/${m}/${i}`, { method: "DELETE" })); render();
}
async function renderBuild(c) {
  const b = S.theme.build;
  const preview = el("input", { type: "checkbox", id: "pv" });
  const btn = el("button", { class: "primary", disabled: b && b.state === "running", onclick: () => startBuild(preview.checked) }, IC("lightning"), "Build theme");
  const parts = [head("compile", "Build & flash"),
    el("p", { class: "lead" }, "Builds a new MMIRes partition from the stock dump plus this theme, verifies it, and writes raw NAND pages with ECC. Nothing is sent to the phone from here."),
    el("div", { class: "body" }, el("div", { class: "card" }, el("div", { class: "row", style: "display:flex;gap:14px;align-items:center" }, btn,
      el("label", {}, preview, " also build a full preview extract (slower, about a minute)"))))];
  const stIcon = { done: "tick", failed: "cross", running: "hourglass" };
  if (b) {
    parts.push(el("div", { class: "body section" }, el("h3", {}, "Last build: ", el("span", { class: `state ${b.state}` }, IC(stIcon[b.state] || "information"), b.state)),
      b.log ? el("pre", { class: "log" }, b.log) : null,
      b.files ? el("div", { class: "links" }, Object.entries(b.files).map(([k, u]) =>
        el("a", { href: u, target: "_blank", rel: "noopener" }, IC(k.endsWith(".bin") ? "diskette" : k.includes("gallery") ? "images" : "download"), k))) : null));
    if (b.files && b.files["flash_commands.txt"]) {
      const txt = await fetch(b.files["flash_commands.txt"]).then(r => r.text()).catch(() => "");
      parts.push(el("div", { class: "body section" }, el("h3", {}, IC("phone"), "Flashing"),
        el("div", { class: "notice" }, IC("error", 32), "Writing is tested on hardware (NOTES.md: write loader). Keep the battery IN while writing (take it out and back in first), hold * and plug in USB. The scripts in flashtest/ write and verify by read-back; flashtest/step3_restore_original.sh puts the original partition back."),
        el("pre", { class: "log" }, txt)));
    }
  }
  c.replaceChildren(...parts);
}
// ---------- boot logo ----------
function logoTile() {
  const t = S.theme, custom = !!t.logo;
  const info = { w: 240, h: 320 };
  const up = async file => {
    if (!file) return;
    let mode = "fill";
    try { const bmp = await createImageBitmap(file);
      if (Math.abs(bmp.width / bmp.height - 0.75) >= 0.03) { mode = await chooseFit(bmp, info); if (!mode) return; } }
    catch (e) { toast("Not an image"); return; }
    try { updateTheme(await api(`/api/theme/${t.name}/logo?fit=${mode}`, { method: "PUT", body: file })); render(); setScreen("boot"); toast("Boot logo replaced"); }
    catch (e) { toast(e.message); }
  };
  const art = el("div", { class: "art", title: "Click or drop an image to replace" }, el("img", { src: t.logo || S.meta.sim.logo, alt: "Boot logo" }));
  art.addEventListener("click", async () => up(await pickFile("image/*")));
  const tl = el("div", { class: "tile" + (custom ? " custom" : "") }, custom ? el("span", { class: "badge" }, "custom") : null, art,
    el("div", { class: "cap" }, el("b", {}, "boot logo"), el("br"), "240×320 · shown at power-on"),
    custom && t.logo_fit ? el("label", { class: "fit-sel" }, IC("zoom"), (() => { const sel = el("select", { "aria-label": "Resize mode",
      onchange: async e => { updateTheme(await api(`/api/theme/${t.name}/logo/refit`, { method: "POST", body: JSON.stringify({ fit: e.target.value }) })); render(); draw(); } },
      Object.entries(FIT_LABELS).map(([k, [l]]) => el("option", { value: k }, l))); sel.value = t.logo_fit; return sel; })()) : null,
    el("div", { class: "row" }, el("button", { onclick: async () => up(await pickFile("image/*")) }, IC("picture_edit"), "Replace"),
      custom ? el("button", { class: "danger", onclick: async () => { updateTheme(await api(`/api/theme/${t.name}/logo`, { method: "DELETE" })); render(); draw(); } }, IC("arrow_undo"), "Reset") : null));
  tl.addEventListener("dragover", e => { e.preventDefault(); tl.classList.add("dragover"); });
  tl.addEventListener("dragleave", () => tl.classList.remove("dragover"));
  tl.addEventListener("drop", e => { e.preventDefault(); tl.classList.remove("dragover"); up(e.dataTransfer.files[0]); });
  return tl;
}

// ---------- colours ----------
function color(idx) { return (S.theme && S.theme.colors && S.theme.colors[idx]) || (S.meta.colors[idx] || {}).value || "#ffffff"; }
function colorIdx(name) { const c = S.meta.colors.find(x => x.name === name); return c ? c.idx : -1; }
function col(name, fallback) { const i = colorIdx(name); return i < 0 ? fallback : color(i); }
function renderColors(c) {
  const rows = S.meta.colors.map(x => {
    const cur = color(x.idx), custom = S.theme.colors && S.theme.colors[x.idx];
    const inp = el("input", { type: "color", value: cur, "aria-label": x.name, onchange: async e => {
      updateTheme(await api(`/api/theme/${S.theme.name}/color/${x.idx}`, { method: "PUT", body: JSON.stringify({ color: e.target.value }) })); render(); draw(); } });
    return el("div", { class: "color-row" + (custom ? " custom" : "") },
      el("span", { class: "sw", style: `background:${x.value}`, title: "Stock " + x.value }), el("span", { class: "arrow" }, "→"), inp,
      el("div", { class: "cname" }, el("b", {}, x.name.replace(/^COLOR_RES_/, "").replace(/_/g, " ").toLowerCase()), el("span", { class: "muted small" }, `#${x.idx} · stock ${x.value}${custom ? " · now " + cur : ""}`)),
      custom ? el("button", { class: "danger", onclick: async () => { updateTheme(await api(`/api/theme/${S.theme.name}/color/${x.idx}`, { method: "DELETE" })); render(); draw(); } }, IC("arrow_undo"), "Reset") : el("span"));
  });
  c.replaceChildren(head("color_wheel", "UI colours"),
    el("p", { class: "lead" }, "The phone's 55 named UI colours (text, softkeys, idle clock, highlight, popups…). The phone stores them as RGB565, so colours are rounded to 32/64 steps per channel. The simulator uses the title, menu, softkey, idle, list and text colours."),
    el("div", { class: "body" }, el("div", { class: "color-grid" }, rows)));
}

// ---------- text overrides ----------
function textFor(key, lang, stock) {
  const o = S.theme && S.theme.texts && S.theme.texts[key];
  return (o && o[lang] !== undefined) ? o[lang] : stock;
}
async function saveText(mi, id, lang, text) {
  try { updateTheme(await api(`/api/theme/${S.theme.name}/text`, { method: "PUT", body: JSON.stringify({ module: mi, id, lang, text }) })); draw(); }
  catch (e) { toast(e.message); }
}

// ---------- S40 theme import ----------
const GENERIC = /^(new theme|theme ?\d*|ownskin|theme descriptor template.*|новая тема|untitled|default)$/i;
async function renderS40(c, refresh) {
  const data = await api("/api/nth" + (refresh ? "?refresh=1" : ""));
  const items = data.items.filter(t => !t.error);
  const filter = el("input", { type: "search", placeholder: "Filter themes…", "aria-label": "Filter S40 themes", value: S.s40q || "" });
  const only = el("select", { "aria-label": "Show" }, el("option", { value: "" }, "All themes"),
    el("option", { value: "icons" }, "With menu icons"), el("option", { value: "tones" }, "With tones"));
  only.value = S.s40only || "";
  const grid = el("div", { class: "s40-grid" });
  const fill = () => {
    S.s40q = filter.value; S.s40only = only.value;
    const q = filter.value.trim().toLowerCase();
    grid.replaceChildren(...items.filter(t => (!q || (t.name + t.file + t.pack).toLowerCase().includes(q)) &&
      (!only.value || (only.value === "icons" ? t.contains.icons > 0 : t.contains.tones.length > 0))).map(s40Card));
  };
  filter.addEventListener("input", fill); only.addEventListener("change", fill);
  c.replaceChildren(head("skins", "Import S40 themes"),
    el("p", { class: "lead" }, `Series 40 themes (.nth) found in the ${data.dir}/ folder. Importing converts their main-menu icons, wallpaper, menu highlight and status bar to the 235's sizes and formats, and keeps their ringtone and message tone for you to assign. You can fine-tune everything afterwards like any other theme.`),
    el("div", { class: "body" }, el("div", { class: "s40-tools" }, IC("find"), filter, only,
      el("span", { class: "muted small" }, `${items.length} themes`),
      el("button", { onclick: () => renderS40(c, true) }, IC("arrow_refresh"), "Rescan")), grid));
  fill();
}
function s40Title(t) { return t.name && !GENERIC.test(t.name.trim()) ? t.name : t.file.replace(/\.nth$/i, "").replace(/[_+]/g, " "); }
function s40Card(t) {
  const k = t.contains, title = s40Title(t);
  const chip = (ok, ic, label) => ok ? el("span", { class: "chip" }, IC(ic), label) : null;
  return el("article", { class: "s40-card" },
    el("div", { class: "s40-thumb" }, el("img", { src: `/api/nth/thumb/${t.id}`, loading: "lazy", alt: "", onerror: e => e.target.replaceWith(IC("skins", 32)) })),
    el("div", { class: "s40-info" },
      el("h3", { title: t.path }, title),
      el("span", { class: "muted small" }, t.pack.replace(/^Nokia Series 40 /, "")),
      el("div", { class: "chips" }, chip(k.icons, "application_view_icons", `${k.icons} icons`), chip(k.wallpaper, "monitor_wallpaper", "wallpaper"),
        chip(k.highlight, "zoom", "highlight"), chip(k.statusbar, "layout", "status bar"), chip(k.tones.length, "music", k.tones.length > 1 ? "2 tones" : "tone")),
      el("div", { class: "row" },
        el("button", { class: "primary", onclick: () => importS40(t, true) }, IC("style_add"), "Import as new theme"),
        el("button", { onclick: () => importS40(t, false), title: `Overwrite matching images in '${S.theme.name}'` }, IC("skins"), `Apply to ${S.theme.name}`))));
}
async function importS40(t, create) {
  // mapping dialog: S40 icon -> 235 menu entry (editable), parts, theme name
  let plan;
  try { plan = await api(`/api/nth/plan/${t.id}`); } catch (e) { toast(e.message); return; }
  await ensureInfo(plan.targets.map(x => x.key));
  const slug = ("s40-" + s40Title(t)).toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 40) || "s40-theme";
  const nameInp = create ? el("input", { type: "text", value: slug, "aria-label": "New theme name", class: "dlg-name" }) : null;
  const rows = plan.icons.map(ic => {
    const sel = el("select", { "aria-label": `Target for ${ic.item_id}`, disabled: !ic.usable },
      el("option", { value: "" }, ic.usable ? "Don't import" : "No usable image"),
      plan.targets.map(x => el("option", { value: x.name }, x.label)));
    sel.value = ic.target || "";
    const stock = el("span", { class: "map-stock" });
    const upd = () => { const x = plan.targets.find(y => y.name === sel.value); const u = x && imageUrl(x.key);
      stock.replaceChildren(u ? el("img", { src: u, alt: "", width: 36, height: 36 }) : el("span", { class: "muted small" }, "—")); };
    sel.addEventListener("change", upd); upd();
    return { ic, sel, row: el("div", { class: "map-row" + (ic.usable ? "" : " off") },
      el("span", { class: "map-s40" }, ic.thumb ? el("img", { src: ic.thumb, alt: "", width: 40, height: 40 }) : IC("cross", 32)),
      el("span", { class: "map-id" }, ic.item_id.replace(/_/g, " ")), el("span", { class: "map-arrow" }, "→"), sel, stock) };
  });
  const k = t.contains;
  const parts = [["icons", "Menu icons", true], ["wallpaper", "Wallpaper", k.wallpaper], ["highlight", "Menu highlight", k.highlight],
    ["statusbar", "Status bar", k.statusbar], ["tones", "Tones", k.tones.length > 0]].map(([key, label, avail]) => {
      const cb = el("input", { type: "checkbox", checked: avail, disabled: !avail });
      return { key, cb, el: el("label", { class: "part" + (avail ? "" : " off") }, cb, label) };
    });
  const result = await new Promise(resolve => {
    const done = v => { ov.remove(); resolve(v); };
    const ov = el("div", { class: "modal" }, el("div", { class: "dialog wide", role: "dialog", "aria-label": "Import S40 theme" },
      el("div", { class: "panel-head" }, IC("skins"), `Import '${s40Title(t)}'`),
      el("div", { class: "dlg-body" },
        create ? el("label", { class: "dlg-field" }, "New theme name ", nameInp) : el("p", { class: "dlg-lead" }, `Applies to the theme '${S.theme.name}' (matching images are replaced).`),
        el("h4", {}, "Menu icons: S40 → Nokia 235"),
        el("p", { class: "muted small" }, "S40 groups its menu differently (Media = camera hub, Applications = toolbox). Change any target, or choose Don't import."),
        el("div", { class: "map-list" }, rows.map(r => r.row)),
        el("h4", {}, "Also import"), el("div", { class: "parts" }, parts.map(p => p.el))),
      el("div", { class: "dlg-cba" }, el("button", { class: "sk", onclick: () => done(true) }, "Import"), el("button", { class: "sk", onclick: () => done(false) }, "Cancel"))));
    ov.addEventListener("click", e => { if (e.target === ov) done(false); });
    ov.addEventListener("keydown", e => { if (e.key === "Escape") done(false); });
    document.body.append(ov); (nameInp || ov.querySelector("select")).focus();
  });
  if (!result) return;
  const mapping = Object.fromEntries(rows.filter(r => r.ic.usable).map(r => [r.ic.item_id, r.sel.value]));
  const dup = Object.values(mapping).filter(Boolean).filter((v, i, a) => a.indexOf(v) !== i);
  if (dup.length) { toast("Two S40 icons point to the same menu entry; only the first is used"); }
  const name = create ? nameInp.value.trim() : S.theme.name;
  toast("Converting S40 theme…");
  try {
    const r = await api("/api/nth/import", { method: "POST", body: JSON.stringify({ id: t.id, theme: name, create, mapping,
      parts: parts.filter(p => p.cb.checked).map(p => p.key) }) });
    if (create) await loadThemes(name); else updateTheme(r.theme);
    await applyFont(); S.sel.menu = 0; setView("menu"); setScreen("menu");
    showReport(`Imported '${s40Title(t)}'`, r.report);
  } catch (e) { toast("Import failed: " + e.message); }
}
function showReport(title, lines) {
  const ov = el("div", { class: "modal" }, el("div", { class: "dialog", role: "dialog", "aria-label": title },
    el("div", { class: "panel-head" }, IC("tick"), title),
    el("pre", { class: "log", style: "margin:12px 16px;max-height:50vh" }, lines.join("\n")),
    el("div", { class: "dlg-cba" }, el("span"), el("button", { class: "sk", onclick: () => ov.remove() }, "OK"))));
  ov.addEventListener("click", e => { if (e.target === ov) ov.remove(); });
  document.body.append(ov); ov.querySelector(".sk").focus();
}

async function startBuild(preview) {
  try {
    await api(`/api/theme/${S.theme.name}/build`, { method: "POST", body: JSON.stringify({ preview }) });
    S.theme.build = { state: "running", log: "" }; render(); pollBuild();
  } catch (e) { toast(e.message); }
}
function pollBuild() {
  clearTimeout(S.buildTimer);
  S.buildTimer = setTimeout(async () => {
    updateTheme(await api(`/api/theme/${S.theme.name}`));
    if (S.view === "build") render();
    if (S.theme.build && S.theme.build.state === "running") pollBuild();
    else toast(S.theme.build && S.theme.build.state === "done" ? "Build finished" : "Build failed");
  }, 1500);
}

// ---------- simulator ----------
const W = 240, H = 320;
function img(key) {
  const u = imageUrl(key);
  if (!u) return null;
  let i = S.imgCache.get(u);
  if (!i) { i = new Image(); i.onload = () => draw(); i.src = u; S.imgCache.set(u, i); }
  return i.complete && i.naturalWidth ? i : null;
}
function str(name) {
  const v = S.meta.sim.strings[name], k = S.meta.sim.string_keys[name];
  const stock = v ? (v[S.lang] || v[0]) : name;
  return k ? textFor(k, S.lang, stock) : stock;
}
function font(px, weight = "") { return `${weight} ${px}px "${S.fontFamily}", sans-serif`; }
function drawFit(ctx, im, x, y, w, h) {
  if (!im) return;
  const s = Math.min(w / im.naturalWidth, h / im.naturalHeight, 1.5);
  const iw = im.naturalWidth * s, ih = im.naturalHeight * s;
  ctx.drawImage(im, Math.round(x + (w - iw) / 2), Math.round(y + (h - ih) / 2), Math.round(iw), Math.round(ih));
}
function statusBar(ctx, overlay) {
  const k = S.meta.sim.images;
  if (!overlay) { ctx.fillStyle = "#000"; ctx.fillRect(0, 0, W, 24); }
  const ns = img(k.NO_SIM), bat = img(k.BATTERY);
  if (ns) { ctx.drawImage(ns, 5, 4); ctx.drawImage(ns, 25, 4); }
  ctx.fillStyle = "#fff"; ctx.font = font(15, "700"); ctx.textAlign = "right"; ctx.textBaseline = "middle";
  ctx.fillText(clock(), W - 4, 12);
  const tw = ctx.measureText(clock()).width;
  if (bat) ctx.drawImage(bat, W - 8 - tw - bat.naturalWidth, 4);
}
function clock() { return "00:00"; }
function softkeys(ctx, l, c, r, bar = true) {
  const k = S.meta.sim.images, sb = img(k.SK_BAR);
  if (bar) { if (sb) ctx.drawImage(sb, 0, H - 38); else { ctx.fillStyle = "rgba(0,0,0,.7)"; ctx.fillRect(0, H - 38, W, 38); } }
  ctx.fillStyle = S.screen === "idle" ? col("COLOR_RES_IDLE_SOFTKEY", "#fff") : col("COLOR_RES_SOFTKEY_FONT", "#fff");
  ctx.font = font(18); ctx.textBaseline = "middle"; const y = H - 19;
  const side = (v, x, align) => {
    if (!v) return;
    if (v.startsWith("img:")) { const i = img(k[v.slice(4)]); if (i) ctx.drawImage(i, align === "left" ? x : x - i.naturalWidth, y - i.naturalHeight / 2); }
    else { ctx.textAlign = align; ctx.fillText(v, x, y); }
  };
  side(l, 6, "left"); ctx.textAlign = "center"; if (c) ctx.fillText(c, W / 2, y); side(r, W - 6, "right");
}
function draw() {
  if (!S.meta) return;
  const ctx = $("#screen").getContext("2d");
  ctx.imageSmoothingEnabled = true;
  ctx.clearRect(0, 0, W, H);
  ({ boot: drawBoot, idle: drawIdle, menu: drawMenu, list: drawList, text: drawText })[S.screen](ctx);
}
function drawBoot(ctx) {
  const u = (S.theme && S.theme.logo) || S.meta.sim.logo;
  let i = S.imgCache.get(u);
  if (!i) { i = new Image(); i.onload = () => draw(); i.src = u; S.imgCache.set(u, i); }
  ctx.fillStyle = "#000"; ctx.fillRect(0, 0, W, H);
  if (i.complete && i.naturalWidth) ctx.drawImage(i, 0, 0, W, H);
}
function drawIdle(ctx) {
  // lock screen as on a stock phone: big clock, date, one line per SIM
  const wp = img(S.meta.sim.wallpaper), k = S.meta.sim.images;
  if (wp) ctx.drawImage(wp, 0, 0, W, H); else { ctx.fillStyle = "#123"; ctx.fillRect(0, 0, W, H); }
  statusBar(ctx, true);
  ctx.shadowColor = "rgba(0,0,0,.6)"; ctx.shadowBlur = 4;
  ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillStyle = col("COLOR_RES_IDLE_TIME", "#fff");
  ctx.font = font(50); ctx.fillText(clock(), W / 2, 62);
  ctx.fillStyle = col("COLOR_RES_IDLE_DATE", "#fff"); ctx.font = font(17); ctx.fillText(`${str("Monday")},  01.01.2024`, W / 2, 102);
  ctx.textAlign = "left"; ctx.font = font(17);
  [["SIM1", 134], ["SIM2", 157]].forEach(([n, y]) => {
    const i = img(k[n]); if (i) ctx.drawImage(i, 14, y - i.naturalHeight / 2);
    ctx.fillText(str("No SIM card"), 34, y);
  });
  ctx.shadowBlur = 0;
  softkeys(ctx, "img:LOCK_LEFT", str("Unlock"), "img:LOCK_RIGHT", false);
}
// The selection ring (image 222) is a white alpha mask that the firmware tints. Colour taken from photos of a
// stock phone; which colour entry the firmware uses is not known yet.
const RING_COLOR = "#5fb4e0";
function tinted(im, colour) {
  if (!im) return null;
  const k = im.src + colour; let c = S.imgCache.get(k);
  if (!c) {
    c = document.createElement("canvas"); c.width = im.naturalWidth; c.height = im.naturalHeight;
    const x = c.getContext("2d"); x.drawImage(im, 0, 0); x.globalCompositeOperation = "source-in";
    x.fillStyle = colour; x.fillRect(0, 0, c.width, c.height); S.imgCache.set(k, c);
  }
  return c;
}
function drawMenu(ctx) {
  ctx.fillStyle = "#0b090a"; ctx.fillRect(0, 0, W, H);
  const items = menuShown(), n = items.length;
  if (!n) { statusBar(ctx, true); softkeys(ctx, "img:SK_MENU", "", "img:SK_BACK"); return; }
  const sel = ((S.sel.menu % n) + n) % n, row = Math.floor(sel / 3);
  S.menuTop = Math.min(Math.max(S.menuTop || 0, row - 2), row);
  const ring = tinted(img(S.meta.sim.images.RING), RING_COLOR);
  for (let r = 0; r < 4; r++) for (let cc = 0; cc < 3; cc++) {
    const kk = (S.menuTop + r) * 3 + cc; if (kk >= n) break;
    const cx = 40 + cc * 80, cy = 85 + r * 77.5;
    const ic = img(items[kk].key); if (ic) ctx.drawImage(ic, Math.round(cx - ic.naturalWidth / 2), Math.round(cy - ic.naturalHeight / 2));
    if (kk === sel && ring) ctx.drawImage(ring, Math.round(cx - ring.width / 2), Math.round(cy - ring.height / 2));
  }
  statusBar(ctx, true);
  ctx.fillStyle = col("COLOR_RES_TITLE", "#fff"); ctx.font = font(18); ctx.textAlign = "center"; ctx.textBaseline = "middle";
  ctx.fillText(appLabel(items[sel]), W / 2, 37);
  softkeys(ctx, "img:SK_MENU", str("Select"), "img:SK_BACK");
}
const LIST = ["Display", "Sounds", "Language", "Phone settings", "Date and time", "Call settings", "Security"];
function drawList(ctx) {
  ctx.fillStyle = "#101114"; ctx.fillRect(0, 0, W, H);
  statusBar(ctx, false);
  ctx.fillStyle = col("COLOR_RES_TITLE", "#fff"); ctx.font = font(18, "600"); ctx.textAlign = "left"; ctx.textBaseline = "middle";
  ctx.fillText(str("Settings"), 10, 38);
  const sel = ((S.sel.list % LIST.length) + LIST.length) % LIST.length;
  LIST.forEach((t, i) => {
    const y = 56 + i * 32;
    if (i === sel) { ctx.fillStyle = col("COLOR_RES_SELECT", "#2f6fe0"); ctx.fillRect(0, y, W, 32); }
    ctx.fillStyle = col("COLOR_RES_LIST_ITEM0", "#fff"); ctx.font = font(16); ctx.fillText(str(t), 12, y + 16);
  });
  softkeys(ctx, "img:SK_MENU", str("Select"), "img:SK_BACK");
}
function drawText(ctx) {
  ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, W, H);
  statusBar(ctx, false);
  ctx.fillStyle = "#111"; ctx.textAlign = "left"; ctx.textBaseline = "alphabetic";
  ctx.font = font(18, "600"); ctx.fillText(str("Messages"), 10, 44);
  const sk = S.meta.sim.string_keys["Send someone a message and say Hi!"];
  const msg = textFor(sk, S.lang, (S.meta.sim.sample && S.meta.sim.sample[S.lang]) || "Send someone a message and say Hi!");
  ctx.font = font(15); wrap(ctx, msg, 10, 72, W - 20, 20);
  ctx.font = font(22); ctx.fillText("Aa Bb 123", 10, 150);
  ctx.font = font(13); wrap(ctx, "ÀÁÄÅÇÉÑÖÜ àáäåçéñöüß ğışĞİŞ ðþæø €@&%", 10, 176, W - 20, 18);
  ctx.font = font(11); ctx.fillStyle = "#555"; wrap(ctx, "The quick brown fox jumps over the lazy dog.", 10, 222, W - 20, 15);
  softkeys(ctx, "img:SK_MENU", str("Options"), "img:SK_BACK");
}
function wrap(ctx, text, x, y, maxw, lh) {
  let line = "";
  for (const w of text.split(" ")) {
    const t = line ? line + " " + w : w;
    if (ctx.measureText(t).width > maxw && line) { ctx.fillText(line, x, y); y += lh; line = w; } else line = t;
  }
  if (line) ctx.fillText(line, x, y);
}
function setScreen(s) {
  S.screen = s;
  document.querySelectorAll(".sim-tabs button").forEach(b => b.classList.toggle("active", b.dataset.screen === s));
  draw();
}
function key(k) {
  if (S.screen === "menu") {
    if (k === "left") S.sel.menu--; if (k === "right") S.sel.menu++;
    if (k === "up") S.sel.menu -= 3; if (k === "down") S.sel.menu += 3;
    if (k === "soft-right") setScreen("idle");
  } else if (S.screen === "list") {
    if (k === "up") S.sel.list--; if (k === "down") S.sel.list++;
    if (k === "soft-right") setScreen("menu");
  } else if (S.screen === "idle" && (k === "ok" || k === "soft-left")) setScreen(k === "ok" ? "menu" : "list");
  draw();
}

// ---------- S60 softkeys & options menu ----------
async function newTheme() {
  const n = prompt("Name for the new theme (letters, digits, - and _):", "theme-" + (S.themes.length + 1));
  if (!n) return;
  try { await api("/api/themes", { method: "POST", body: JSON.stringify({ name: n }) }); await loadThemes(n); }
  catch (e) { toast(e.message); }
}
function setupSoftkeys() {
  const menu = $("#options-menu");
  const close = () => { menu.hidden = true; $("#sk-left").textContent = "Options"; $("#sk-right").textContent = "Back"; };
  const items = [
    ["style_add", "New theme…", newTheme],
    ["application_view_icons", "Main menu icons", () => setView("menu")],
    ["monitor_wallpaper", "Status bar & idle", () => setView("status")],
    ["font", "Font", () => setView("font")],
    ["color_wheel", "Colours", () => setView("colors")],
    ["sound", "Sounds", () => setView("sounds")],
    ["compile", "Build & flash", () => setView("build")],
    ["skins", "Import S40 theme", () => setView("s40")],
    ["magnifier", "What's inside the firmware", () => window.open("/extracted/discoveries.html", "_blank", "noopener")],
    ["images", "Resource gallery", () => window.open("/extracted/gallery.html", "_blank", "noopener")],
  ];
  menu.replaceChildren(...items.map(([ic, label, fn]) =>
    el("button", { class: "list-item", role: "menuitem", onclick: () => { close(); fn(); } }, IC(ic), el("span", { class: "t" }, label))),
    el("div", { class: "credit" }, "Icons: FatCow Farm-Fresh, ", el("a", { href: "https://www.fatcow.com/free-icons", target: "_blank", rel: "noopener" }, "fatcow.com"), " (CC BY 3.0)"));
  $("#sk-left").addEventListener("click", () => {
    if (!menu.hidden) { const f = menu.querySelector(".list-item:focus"); return f ? f.click() : close(); }
    menu.hidden = false; $("#sk-left").textContent = "Select"; $("#sk-right").textContent = "Cancel";
    menu.querySelector(".list-item").focus();
  });
  $("#sk-right").addEventListener("click", () => { if (!menu.hidden) close(); else setView("menu"); });
  menu.addEventListener("keydown", e => {
    const its = [...menu.querySelectorAll(".list-item")], i = its.indexOf(document.activeElement);
    if (e.key === "ArrowDown") { e.preventDefault(); its[(i + 1) % its.length].focus(); }
    if (e.key === "ArrowUp") { e.preventDefault(); its[(i - 1 + its.length) % its.length].focus(); }
    if (e.key === "Escape") close();
  });
  document.addEventListener("click", e => { if (!menu.hidden && !e.target.closest("#options-menu, #sk-left")) close(); });
}

// ---------- boot ----------
async function init() {
  S.meta = await api("/api/meta");
  // named status images for the status view
  const want = ["IMAGE_STATUS_BAR", ...Array.from({ length: 11 }, (_, i) => `IMAGE_IDLE_TITLE_ICON_BATTERY${i}`),
    "IMAGE_IDLE_TITLE_ICON_BATTERY_CHARGING", "IMAGE_IDLE_TITLE_ICON_BATTERY_CHARGED",
    ...Array.from({ length: 6 }, (_, i) => `IMAGE_IDLE_TITLE_ICON_SIGNAL${i + 1}_AND_T`)];
  S.meta.namedStatus = Object.fromEntries(want.filter(n => S.meta.named[n]).map(n => [n, S.meta.named[n]]));
  const sim = S.meta.sim;
  await ensureInfo([...sim.apps.map(m => m.key), ...Object.values(sim.images), sim.wallpaper, ...Object.values(S.meta.namedStatus)]);
  $("#sim-lang").replaceChildren(...S.meta.langs.map((l, i) => el("option", { value: i }, l)));
  $("#sim-lang").addEventListener("change", e => { S.lang = +e.target.value; draw(); if (S.view === "module") render(); });
  const list = $("#module-list");
  const fill = () => {
    const q = $("#module-filter").value.trim().toLowerCase();
    list.replaceChildren(...S.meta.modules.filter(m => !q || m.label.toLowerCase().includes(q) || String(m.id) === q).map(m =>
      el("button", { class: "list-item", "data-id": m.id, onclick: () => setView("module", m.id) },
        IC(m.id === 0 ? "folder_image" : m.images ? "images" : "table", 32),
        el("span", { class: "t" }, `Module ${String(m.id).padStart(2, "0")} · ${m.images} img · ${m.strings} txt`),
        el("span", { class: "s" }, m.label))));
  };
  $("#module-filter").addEventListener("input", fill); fill();
  $("#module-count").textContent = `(${S.meta.modules.length})`;
  document.querySelectorAll(".tab").forEach(b => b.addEventListener("click", () => setView(b.dataset.view)));
  document.querySelectorAll(".sim-tabs button").forEach(b => b.addEventListener("click", () => setScreen(b.dataset.screen)));
  document.querySelectorAll(".keys [data-key]").forEach(b => b.addEventListener("click", () => key(b.dataset.key)));
  document.addEventListener("keydown", e => {
    if (e.target.closest("input, select, textarea, #options-menu")) return;
    const m = { ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right", Enter: "ok", Escape: "soft-right" }[e.key];
    if (m) { e.preventDefault(); key(m); }
  });
  $("#theme-select").addEventListener("change", e => setTheme(e.target.value));
  setupSoftkeys();
  const tick = () => { const d = new Date(); $("#sp-clock").textContent = d.toTimeString().slice(0, 5); };
  tick(); setInterval(tick, 15000);
  const h = Object.fromEntries(new URLSearchParams(location.hash.slice(1)));
  await loadThemes(h.theme);
  if (h.lang) { S.lang = +h.lang; $("#sim-lang").value = h.lang; }
  setView(h.view || "menu", h.module !== undefined ? +h.module : undefined);
  if (h.screen) setScreen(h.screen);
  if (h.options) $("#sk-left").click();
}
init().catch(e => { $("#content").textContent = "Failed to start: " + e.message; console.error(e); });
