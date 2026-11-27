// Theme Studio - Apps tab: build SDK apps (sdk/apps) and run them in a browser simulator.
//
// tools/build_app.py builds each app twice: NAME.APP for the phone and NAME.wasm for this page. The wasm
// contains the app's own C code plus sdk/sim/host.c, which provides the API table and calls the imports
// below. The simulator mirrors the App manager (sdk/loader/loader.c) on the phone:
//   v0 apps: title + a text control (wrapped text), Back.
//   v1 apps: canvas window - before every paint the client area {0, 28, 239, 281} is cleared to black;
//            redraw() and close() take effect after the event returns; one timer, re-armed on each tick;
//            Back always closes (stops the timer, sends SDK_EV_CLOSE).
// Keys: press = raw 0xfa00|code (kind 0), release = 0xfb00|code (kind 1, confirmed on the phone),
// auto-repeat = 0xfd00|code (kind 3, not yet confirmed on the phone), left softkey = 0xe001 -> code 0x16.
// Uses el, $, IC, head, api, toast from app.js.
"use strict";

const SDK_EV = { PAINT: 1, KEY: 2, TIMER: 3, CLOSE: 4, NET: 5 };
const SIM = { W: 240, H: 320, CLIENT: [0, 28, 239, 281] };
// digits in keypad order 1..9, *, 0, # = 0x08..0x13 (sdk.h)
const KEYMAP = { ArrowUp: 0x01, ArrowDown: 0x02, ArrowLeft: 0x03, ArrowRight: 0x04, "*": 0x11, "0": 0x12, "#": 0x13,
  Enter: 0x1b, " ": 0x1b, q: 0x16, Q: 0x16 };
for (let d = 1; d <= 9; d++) KEYMAP[String(d)] = 0x07 + d;
let SIM_FONT = null;

function rgb565(c) {
  const r = (c >> 11) & 31, g = (c >> 5) & 63, b = c & 31;
  return `rgb(${(r << 3) | (r >> 2)},${(g << 2) | (g >> 4)},${(b << 3) | (b >> 2)})`;
}

// The app's folder E:\APPS\<NAME>\ in the browser: files live in localStorage (base64), per app.
class SimFiles {
  constructor(app, log) { this.app = app; this.log = log; this.open_ = new Map(); }
  key(name) { return `sdkfs:${this.app}:${name}`; }
  valid(name) { return /^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,30}$/.test(name); }
  load(name) { const v = localStorage.getItem(this.key(name)); return v === null ? null : Uint8Array.from(atob(v), c => c.charCodeAt(0)); }
  save(f) { let s = ""; for (const b of f.data.subarray(0, f.len)) s += String.fromCharCode(b); localStorage.setItem(this.key(f.name), btoa(s)); }
  open(name, mode) {
    if (!this.valid(name) || mode < 1 || mode > 3 || this.open_.size >= 4) return 0;
    let data = this.load(name);
    if (mode === 1 && !data) return 0;
    if (mode === 2 || !data) data = new Uint8Array(0);
    const f = { name, data: new Uint8Array(Math.max(64, data.length * 2)), len: data.length, pos: mode === 3 ? data.length : 0, write: mode !== 1 };
    f.data.set(data);
    let h = 1; while (this.open_.has(h)) h++;
    this.open_.set(h, f);
    if (f.write) this.save(f);
    this.log(`file_open("${name}", ${["", "READ", "WRITE", "APPEND"][mode]}) -> ${h}`);
    return h;
  }
  read(h, out) { const f = this.open_.get(h); if (!f) return -1; const n = Math.min(out.length, f.len - f.pos); out.set(f.data.subarray(f.pos, f.pos + n)); f.pos += n; return n; }
  write(h, src) {
    const f = this.open_.get(h); if (!f || !f.write) return -1;
    if (f.pos + src.length > f.data.length) { const d = new Uint8Array((f.pos + src.length) * 2); d.set(f.data.subarray(0, f.len)); f.data = d; }
    f.data.set(src, f.pos); f.pos += src.length; f.len = Math.max(f.len, f.pos); this.save(f); return src.length;
  }
  seek(h, off, origin) { const f = this.open_.get(h); if (!f || origin > 2) return -1; const p = [0, f.pos, f.len][origin] + off; if (p < 0) return -1; f.pos = p; return 0; }
  size(h) { const f = this.open_.get(h); return f ? f.len : -1; }
  close(h) { this.open_.delete(h); }
  closeAll() { this.open_.clear(); }
  remove(name) { if (!this.valid(name) || this.load(name) === null) return -1; localStorage.removeItem(this.key(name)); return 0; }
}

class SdkSim {
  constructor(canvas, log) {
    this.cv = canvas; this.g = canvas.getContext("2d"); this.log = log;
    this.timer = null; this.timerMs = 0; this.running = false;
  }
  str(p, n) { return String.fromCharCode(...new Uint16Array(this.mem.buffer, p, n)); }
  cstr(p) { const b = new Uint8Array(this.mem.buffer, p); let n = 0; while (n < 64 && b[n]) n++; return String.fromCharCode(...b.slice(0, n)); }

  async start(app) {
    this.stop(true);
    this.app = app; this.title = app.title; this.text = ""; this.keys = 0;
    this.files = new SimFiles(app.name.toUpperCase(), this.log);
    this.wantPaint = false; this.wantClose = false; this.inEvent = false;
    const bytes = await fetch(`/sdk-build/${app.name.toUpperCase()}.wasm?${Date.now()}`).then(r => {
      if (!r.ok) throw new Error("not built yet"); return r.arrayBuffer(); });
    const S = this;
    const imports = { sdk: {
      fill(l, t, r, b, c) { S.g.fillStyle = rgb565(c); S.g.fillRect(l, t, r - l + 1, b - t + 1); },
      text(l, t, r, b, p, n, c, size) {
        const g = S.g; g.save(); g.beginPath(); g.rect(l, t, r - l + 1, b - t + 1); g.clip();
        g.fillStyle = rgb565(c); g.font = `${size}px PhoneUI, sans-serif`; g.textBaseline = "top";
        g.fillText(S.str(p, n), l, t); g.restore();
      },
      redraw() { S.wantPaint = true; if (!S.inEvent) S.after(); },
      timer(ms) { S.setTimer(ms); return 0; },
      close() { S.wantClose = true; if (!S.inEvent) S.after(); },
      set_title(p, n) { S.title = S.str(p, n); },
      set_text(p, n) { S.text = S.str(p, n); },
      alloc_failed(n) { S.log(`alloc(${n}) failed: out of memory`, "bad"); },
      // v2
      ticks() { return Math.floor(performance.now()) >>> 0; },
      text_width(p, n, size) { S.g.font = `${size}px PhoneUI, sans-serif`; return Math.round(S.g.measureText(S.str(p, n)).width); },
      blit(x, y, w, h, p, key) {
        const src = new Uint16Array(S.mem.buffer, p, w * h), img = S.g.getImageData(x, y, w, h), d = img.data;
        for (let i = 0; i < w * h; i++) {
          const c = src[i];
          if (c === key) continue;
          d[i * 4] = ((c >> 11) & 31) << 3; d[i * 4 + 1] = ((c >> 5) & 63) << 2; d[i * 4 + 2] = (c & 31) << 3; d[i * 4 + 3] = 255;
        }
        S.g.putImageData(img, x, y);
      },
      file_open(p, mode) { return S.files.open(S.cstr(p), mode); },
      file_read(h, p, n) { return S.files.read(h, new Uint8Array(S.mem.buffer, p, n)); },
      file_write(h, p, n) { return S.files.write(h, new Uint8Array(S.mem.buffer, p, n)); },
      file_seek(h, off, origin) { return S.files.seek(h, off, origin); },
      file_size(h) { return S.files.size(h); },
      file_close(h) { S.files.close(h); },
      file_delete(p) { return S.files.remove(S.cstr(p)); },
      // v3: no raw sockets in a browser - data "fails" so apps show their error path
      net_start() { S.log("net_start: the simulator has no network (test networking on the phone)", "bad");
        setTimeout(() => { if (S.running) S.event(SDK_EV.NET, 3); }, 300); return 0; },
      net_state() { return 0; }, net_stop() {},
      sock_open() { return -1; }, sock_connect() { return -1; }, sock_status() { return -1; },
      sock_send() { return -1; }, sock_recv() { return -1; }, sock_sendto() { return -1; },
      sock_recvfrom() { return -1; }, sock_close() {},
      tls_open() { return -1; }, tls_handshake() { return -1; }, tls_send() { return -1; }, tls_recv() { return -1; }, tls_close() {},
    } };
    const { instance } = await WebAssembly.instantiate(bytes, imports);
    this.ex = instance.exports; this.mem = instance.exports.memory; this.running = true;
    this.log(`${app.file}: API v${app.api}, started`);
    this.inEvent = true;
    const rc = this.ex.sim_start(app.api);
    this.inEvent = false;
    if (rc) { this.fail(`The app returned ${rc}`); return; }
    if (app.api >= 1 && !this.ex.sim_has_handler()) { this.fail("The app registered no event handler."); return; }
    this.wantPaint = true; this.after();
  }
  fail(msg) { this.log(msg, "bad"); this.stopTimer(); this.running = false; this.error = msg; this.paint(); }

  // ---- the loader's behaviour ----
  event(ev, arg) {
    if (!this.running || !this.ex) return 0;
    this.inEvent = true;
    let r = 0;
    try { r = this.ex.sim_event(ev, arg); }
    catch (e) { this.inEvent = false; this.fail(`The app crashed: ${e.message} (on the phone: a restart)`); return 0; }
    this.inEvent = false;
    this.after();
    return r;
  }
  after() {
    if (this.wantClose) { this.wantClose = this.wantPaint = false; this.close("api->close()"); return; }
    if (this.wantPaint) { this.wantPaint = false; this.paint(); }
  }
  setTimer(ms) {
    this.stopTimer(); this.timerMs = ms;
    if (ms) this.timer = setTimeout(() => this.tick(), ms);
  }
  stopTimer() { clearTimeout(this.timer); this.timer = null; this.timerMs = 0; }
  tick() {
    this.timer = null;
    if (!this.running) return;
    if (this.timerMs) this.timer = setTimeout(() => this.tick(), this.timerMs);
    this.event(SDK_EV.TIMER, 0);
  }
  close(why) {
    if (!this.running) return;
    this.stopTimer();
    if (this.app.api >= 1) this.event(SDK_EV.CLOSE, 0);
    this.files.closeAll();
    this.running = false; this.error = null;
    this.log(`closed (${why})`);
    this.paint();
  }
  stop(quiet) { if (this.running && !quiet) this.close("stopped"); this.stopTimer(); this.running = false; }
  key(code, kind, raw) {
    if (!this.running) return;
    if (code === 0x17) { if (kind === 0) this.close("Back"); return; }	// Back always closes
    raw = raw || ((0xfa + kind) << 8 | code);
    this.keys++;
    if (this.app.api < 1) return;
    const r = this.event(SDK_EV.KEY, (raw << 16 | kind << 8 | code) >>> 0);
    if (kind === 0) this.log(`key 0x${raw.toString(16)} code ${code} -> ${r ? "used" : "not used"}`);
  }

  // ---- drawing the window ----
  // status bar (0..27) + softkey bar (282..319). v1/v2 apps have no title bar (the loader's canvas window
  // has none, because on the phone the title is drawn over the client rect's top); v0 apps get one,
  // over the top of the client area, as on the phone.
  chrome() {
    const g = this.g;
    g.fillStyle = "#101418"; g.fillRect(0, 0, SIM.W, SIM.CLIENT[1]);
    g.fillStyle = "#e8eef6"; g.font = "15px PhoneUI, sans-serif"; g.textBaseline = "middle";
    g.textAlign = "right"; g.fillText(new Date().toTimeString().slice(0, 5), SIM.W - 6, SIM.CLIENT[1] / 2); g.textAlign = "left";
    g.fillStyle = "#000"; g.fillRect(0, SIM.CLIENT[3] + 1, SIM.W, SIM.H - SIM.CLIENT[3] - 1);
    g.fillStyle = "#e8eef6"; g.textAlign = "right";
    g.fillText(this.running ? "Back" : "", SIM.W - 8, (SIM.CLIENT[3] + 1 + SIM.H) / 2);
    g.textAlign = "left";
  }
  paint() {
    const g = this.g, [l, t, r, b] = SIM.CLIENT;
    this.chrome();
    g.fillStyle = "#000"; g.fillRect(l, t, r - l + 1, b - t + 1);
    if (this.error || !this.running) {
      g.fillStyle = this.error ? "#ff8080" : "#8aa"; g.font = "16px PhoneUI, sans-serif"; g.textBaseline = "top";
      this.wrap(this.error || "App closed. Press Run to start it again.", l + 6, t + 6, r - l - 12);
      return;
    }
    if (this.app.api >= 1) this.event(SDK_EV.PAINT, 0);
    else {
      g.fillStyle = "#1d2733"; g.fillRect(l, t, r - l + 1, 24);
      g.fillStyle = "#e8eef6"; g.font = "16px PhoneUI, sans-serif"; g.textBaseline = "top"; g.fillText(this.title || "", l + 6, t + 4);
      g.fillStyle = "#fff"; this.wrap(this.text, l + 6, t + 30, r - l - 12);
    }
  }
  wrap(s, x, y, w) {
    const g = this.g;
    for (const para of s.split("\n")) {
      let line = "";
      for (const word of para.split(" ")) {
        const tryLine = line ? line + " " + word : word;
        if (g.measureText(tryLine).width > w && line) { g.fillText(line, x, y); y += 20; line = word; }
        else line = tryLine;
      }
      g.fillText(line, x, y); y += 20;
    }
  }
}

async function loadSimFont() {
  if (SIM_FONT) return;
  try { SIM_FONT = new FontFace("PhoneUI", `url(${(S.meta && S.meta.stock_font) || "/extracted/fonts/ui_font0.ttf"})`);
    document.fonts.add(await SIM_FONT.load()); }
  catch (e) { console.warn("phone font", e); }
}

let SDK_SIM = null;

async function renderApps(c) {
  await loadSimFont();
  const apps = await api("/api/sdk/apps");
  const logBox = el("div", { class: "sdk-log", "aria-live": "polite" });
  const log = (msg, cls) => {
    logBox.prepend(el("div", { class: cls || "" }, `${new Date().toTimeString().slice(0, 8)}  ${msg}`));
    while (logBox.childNodes.length > 60) logBox.lastChild.remove();
  };
  const canvas = el("canvas", { width: SIM.W, height: SIM.H, class: "sdk-screen", "aria-label": "Simulated app screen" });
  if (SDK_SIM) SDK_SIM.stop(true);
  const sim = SDK_SIM = new SdkSim(canvas, log);
  sim.paint();

  // press: raw 0xfa00|code (the left softkey arrives as 0xe001 on the phone); release: 0xfb00|code
  const kb = (label, code, raw, cls) => {
    const b = el("button", { class: "sdk-key " + (cls || ""), "aria-label": label }, label);
    b.addEventListener("pointerdown", e => { e.preventDefault(); sim.key(code, 0, raw); });
    b.addEventListener("pointerup", () => sim.key(code, 1));
    return b;
  };
  const pad = el("div", { class: "sdk-pad" },
    el("div", { class: "row3" }, kb("Select", 0x16, 0xe001, "soft"), kb("●", 0x1b), kb("Back", 0x17, 0, "soft")),
    el("div", { class: "row3" }, el("span"), kb("▲", 0x01), el("span")),
    el("div", { class: "row3" }, kb("◀", 0x03), kb("▼", 0x02), kb("▶", 0x04)),
    ...[[1, 2, 3], [4, 5, 6], [7, 8, 9]].map(r => el("div", { class: "row3" }, r.map(d => kb(String(d), 0x07 + d)))),
    el("div", { class: "row3" }, kb("*", 0x11), kb("0", 0x12), kb("#", 0x13)));
  const phone = el("div", { class: "sdk-phone", tabindex: "0", title: "Click here, then use the keyboard: arrows, 0-9, * #, Enter = centre, Q = left softkey, Esc = Back" }, canvas, pad);
  phone.addEventListener("keydown", e => {
    if (e.key === "Escape" || e.key === "Backspace") { e.preventDefault(); e.stopPropagation(); if (!e.repeat) sim.key(0x17, 0); return; }
    const code = KEYMAP[e.key];
    if (code === undefined) return;
    e.preventDefault(); e.stopPropagation();
    if (e.repeat) sim.key(code, 3); else sim.key(code, 0, code === 0x16 ? 0xe001 : 0);
  });
  phone.addEventListener("keyup", e => { const code = KEYMAP[e.key]; if (code !== undefined) { e.stopPropagation(); sim.key(code, 1); } });

  const src = el("pre", { class: "log sdk-src" }, "Select a source file.");
  const showSrc = async (a, f) => { try { src.textContent = (await api(`/api/sdk/source/${a.name}/${f}`)).text; } catch (e) { toast(e.message); } };

  const card = a => {
    const status = el("span", { class: "sdk-built" }, a.built[".wasm"] ? "built" : "not built");
    const run = el("button", { class: "primary", disabled: !a.built[".wasm"], onclick: async () => {
      try { await sim.start(a); phone.focus(); } catch (e) { toast(e.message); log(e.message, "bad"); } } }, IC("controller"), "Run");
    const dl = el("a", { href: `/sdk-build/${a.file}`, download: a.file, hidden: !a.built[".APP"] }, IC("download"), a.file);
    const build = el("button", { onclick: async () => {
      build.disabled = true; status.textContent = "building…";
      try {
        const r = await api(`/api/sdk/build/${a.name}`, { method: "POST" });
        log(r.log, r.ok ? "" : "bad");
        Object.assign(a, r.app);
        status.textContent = r.ok ? "built" : "build failed";
        run.disabled = !a.built[".wasm"]; dl.hidden = !a.built[".APP"];
        if (r.ok) { await sim.start(a); phone.focus(); }
      } catch (e) { toast(e.message); status.textContent = "error"; }
      build.disabled = false;
    } }, IC("compile"), "Build");
    return el("div", { class: "card sdk-card" },
      el("div", { class: "sdk-card-head" }, el("b", {}, a.title), el("span", { class: "sdk-api" }, `API v${a.api}`), status),
      el("div", { class: "sdk-files" }, a.sources.map(f => el("button", { class: "link", onclick: () => showSrc(a, f) }, f))),
      el("div", { class: "row", style: "display:flex;gap:8px;align-items:center;flex-wrap:wrap" }, build, run, dl));
  };

  // deep link: #view=apps&run=NAME starts a built app straight away
  const want = new URLSearchParams(location.hash.slice(1)).get("run");
  const auto = apps.find(a => a.name === want && a.built[".wasm"]);
  // &keys=... presses those keys after the start (keyboard names as in KEYMAP: 0-9 * # and q = left softkey)
  const keys = new URLSearchParams(location.hash.slice(1)).get("keys") || "";
  if (auto) setTimeout(() => sim.start(auto).then(() => {
    phone.focus();
    [...keys].forEach((k, i) => setTimeout(() => { const c = KEYMAP[k]; if (c !== undefined) { sim.key(c, 0, c === 0x16 ? 0xe001 : 0); sim.key(c, 1); } }, 200 * (i + 1)));
  }).catch(e => log(e.message, "bad")), 0);
  c.replaceChildren(head("controller", "Apps (SDK)"),
    el("p", { class: "lead" }, "Apps from sdk/apps. Build makes NAME.APP for the phone (copy it to E:\\APPS on the memory card) and a browser build that runs here, with the same C code against a JavaScript version of the API. Click the phone and use the keyboard: arrows, 0-9, * and #, Enter = centre key, Q = left softkey, Esc = Back."),
    el("div", { class: "body sdk-layout" },
      el("div", { class: "sdk-list" }, apps.length ? apps.map(card) : el("p", {}, "No apps in sdk/apps."), src),
      el("div", { class: "sdk-run" }, phone,
        el("h3", {}, IC("information"), "Log"), logBox,
        el("p", { class: "hint" }, "Simulator differences: the status bar and softkey bar are drawn approximately; text is the phone's own font but rendered by the browser; key auto-repeat is sent as 0xfd.. (not yet confirmed on the phone). An app crash here is an error message - on the phone it restarts the phone."))));
}
window.renderApps = renderApps;
