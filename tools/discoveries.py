#!/usr/bin/env python3
"""Generate extracted/discoveries.html: a visual list of apps, hidden menus, secret codes, online services
and leftovers found in the Nokia 235 4G (TA-1614) firmware.

usage: python3 -I tools/discoveries.py [extracted]
Reads the extract (images, strings) and the code images in extracted/partitions.
"""
import collections, csv, html, os, re, sys

EX = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "extracted")
RES = os.path.join(EX, "resources")
E = html.escape

# ---------- data from the extract ----------
idx = list(csv.DictReader(open(os.path.join(RES, "INDEX.csv"))))
by_name = {r["name"]: r for r in idx if r["name"]}
by_mod = collections.defaultdict(list)
for r in idx:
    if r["png_preview"]:
        by_mod[int(r["module"])].append(r)
strings = collections.defaultdict(list)
langs = []
with open(os.path.join(RES, "strings_all.csv"), encoding="utf-8") as f:
    for r in csv.reader(f):
        if r[0] == "module":
            langs = r[2:]
            continue
        strings[int(r[0])].append(r[2].replace("\n", " ").strip())
code = b""
for fn in ("11_mmi_app.bin", "10_ps_kernel.bin"):
    p = os.path.join(EX, "partitions", fn)
    if os.path.exists(p):
        code += open(p, "rb").read()


def png(r):
    return "resources/" + r["file"].rsplit(".", 1)[0] + ".png"


def icon(name, size=44):
    r = by_name.get(name)
    if not r:
        return ""
    return f'<img class="ic" src="{E(png(r))}" width="{size}" height="{size}" alt="">'


def sprites(mi, n=8, maxw=96):
    rs = [r for r in by_mod.get(mi, []) if 12 <= int(r["width"]) <= 200][:n]
    return "".join(f'<img class="sp" src="{E(png(r))}" style="max-width:{maxw}px" alt="" '
                   f'title="module {mi} #{r["index"]}">' for r in rs)


def sample(mi, n=10, flt=None):
    xs = [s for s in strings.get(mi, []) if 2 < len(s) < 60 and (not flt or flt(s))]
    xs = list(dict.fromkeys(xs))[:n]
    return "".join(f"<span class=chip>{E(s)}</span>" for s in xs)


def has(s):
    return s.encode() in code


# ---------- secret codes ----------
codes = sorted(set(m.group().decode() for m in re.finditer(rb"(?:\*#|####|#\*)[0-9*#]{2,14}#", code)))
cc_lang = {"0044": "English (UK)", "0033": "French", "0034": "Spanish", "0039": "Italian", "0049": "German",
           "0090": "Turkish", "0045": "Danish", "0031": "Dutch", "0358": "Finnish", "0047": "Norwegian",
           "0046": "Swedish", "0351": "Portuguese", "0359": "Bulgarian", "0420": "Czech", "0421": "Slovak",
           "0385": "Croatian", "0386": "Slovenian", "0086": "Chinese", "0886": "Chinese (Taiwan)",
           "0966": "Arabic", "0972": "Hebrew", "0060": "Malay", "0062": "Indonesian", "0066": "Thai",
           "0084": "Vietnamese", "0091": "Hindi", "0007": "Russian", "0030": "Greek", "0040": "Romanian",
           "0036": "Hungarian", "0048": "Polish", "0000": "automatic / reset to SIM language"}
lang_codes = [c for c in codes if re.fullmatch(r"\*#(\d{4})#", c) and c[2:6] in cc_lang]
reg_codes = [c for c in ("*#20002030#", "*#13795#", "*#20231025#") if has(c)]
eng_codes = [c for c in codes if c not in lang_codes and c not in reg_codes and c != "*#06#"
             and re.search(r"\d{2}", c) and len(c) >= 6]

# ---------- page ----------
apps = [
    ("IMAGE_MAINMENU_ICON_MESSAGE", "Messages", 7, "SMS conversations, cell broadcast, SIM box, blocked messages.", 6, "MMS composer and settings (module 6)."),
    ("IMAGE_MAINMENU_ICON_PB", "Contacts", 15, "Phonebook with groups, speed dial, import/export (vCard), fixed dialling.", None, None),
    ("IMAGE_MAINMENU_ICON_CL", "Call log & calls", 13, "In-call UI: conference calls, hold/switch, redial, DTMF.", None, None),
    ("IMAGE_MAINMENU_ICON_CAMERA", "Camera", 28, "Effects, frames, burst shots, self-timer.", 30, "A full image editor (rotate, crop, hue, emboss…) in module 30; slideshow in module 31."),
    ("IMAGE_MAINMENU_ICON_AUDIO_PLAYER", "Music player", 12, "Playlists, set as ringtone, Bluetooth audio.", None, None),
    ("IMAGE_MAINMENU_ICON_FM", "FM radio", 8, "Headphone antenna, channel scan, background play.", None, None),
    ("IMAGE_MAINMENU_ICON_RECORD", "Recorder", 20, "Records to WAV, MP3 or AMR.", None, None),
    ("IMAGE_MAINMENU_ICON_VIDEO_PLAYER", "Video player", 38, "Local playback plus RTSP/RTP <b>network streaming</b> with port settings.", None, None),
    ("IMAGE_MAINMENU_ICON_EBOOK", "eBook reader", 9, "Text e-books with bookmarks, up to 500 MB files.", None, None),
    ("IMAGE_MAINMENU_ICON_CALENDAR", "Calendar, alarms & clock", 22, "10 alarms, scheduled power on/off, events.", None, None),
    ("IMAGE_MAINMENU_ICON_CALCULATOR", "Tools", 21, "Calculator, torch, world time, USB modes incl. <b>PC Camera (webcam)</b> and U-disk.", None, None),
    ("IMAGE_MAINMENU_ICON_FAVORITE", "Files", 25, "File manager for phone memory and microSD.", None, None),
    ("IMAGE_MAINMENU_ICON_BT", "Bluetooth", 23, "File transfer, hands-free, visibility.", None, None),
    ("IMAGE_MAINMENU_ICON_BROWSER", "Dorado WAP browser", 5, "Spreadtrum's built-in WAP 2.0 browser (UA: <code>Dorado WAP-Browser/1.0.0</code>), offline pages, push messages.", 4, "A 'Browser selection' screen chooses between browsers (module 4)."),
    ("IMAGE_MAINMENU_ICON_SET", "Settings & sounds", 11, "Ringtones, alert tones, profiles (Normal, Silent, Meeting…).", None, None),
    ("", "Data counters", 54, "Call, SMS, MMS and data usage counters.", None, None),
]


def app_card(ic, title, mi, desc, mi2, desc2):
    extra = f'<p class="more">{desc2}</p><div class="chips">{sample(mi2, 6)}</div>' if mi2 is not None else ""
    return f"""<article class="card">
  <header>{icon(ic)}<div><h3>{E(title)}</h3><span class="tag">module {mi}</span></div></header>
  <p>{desc}</p><div class="chips">{sample(mi, 8)}</div>{extra}</article>"""


eng_items = [s for s in strings.get(17, []) if 2 < len(s) < 40]
notable_eng = [s for s in eng_items if re.search(
    r"test|aging|reboot|imei|flash id|log|assert|band|plmn|hidden partition|eut|bqb|version|rf|lcd|sensor|layer1|sidetone|torch|mp4|restore english", s, re.I)]
notable_eng = list(dict.fromkeys(notable_eng))[:60]
net_items = list(dict.fromkeys(s for s in strings.get(19, []) if 2 < len(s) < 30))[:40]
input_langs = [s for s in strings.get(2, []) if re.fullmatch(r"[A-Z][A-Za-z -]{2,20}", s)
               and s not in ("Abc", "ABC", "En", "EN", "Input language settings", "Pinyin fuzzy settings")][:70]

hosts = sorted(set(re.sub(r"key=[^&\s]+", "key=…(redacted)", m.group().decode()) for m in re.finditer(
    rb"https?://[a-z0-9.-]*(?:redstoneota|hmdglobal|puffin|facebook|wikipedia|google|nokia|sonyericsson|chinaunicom|hlp\.im)[A-Za-z0-9./:_?=&%-]*", code)))
puffin_hosts = sorted(set(m.group().decode() for m in re.finditer(rb"lycoris-[a-z0-9-]+\.puffin\.com", code)))

stats = dict(images=len(idx), strings=sum(len(v) for v in strings.values()), langs=len(langs),
             sounds=len(os.listdir(os.path.join(EX, "sounds"))) if os.path.isdir(os.path.join(EX, "sounds")) else 0,
             modules=len({int(r["module"]) for r in idx} | set(strings)))

page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>What's inside the Nokia 235 4G firmware</title>
<style>
:root {{ --bg:#f5f5f2; --panel:#fff; --ink:#1b1c1e; --muted:#6a6d73; --line:#e4e4df; --accent:#2b59e6; --warn:#b45309; --chip:#eef1f7; color-scheme: light dark; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#121315; --panel:#1b1d20; --ink:#e9eaec; --muted:#9a9ea6; --line:#2b2e33; --accent:#7b97ff; --chip:#252a35; }} }}
* {{ box-sizing:border-box; }}
body {{ margin:0; font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif; background:var(--bg); color:var(--ink); }}
.wrap {{ max-width:1180px; margin:0 auto; padding:34px 24px 80px; }}
h1 {{ font-size:30px; margin:0 0 6px; letter-spacing:-.01em; }}
.lede {{ color:var(--muted); max-width:72ch; margin:0 0 22px; }}
h2 {{ font-size:21px; margin:46px 0 6px; }}
h2 + p {{ color:var(--muted); margin:0 0 16px; max-width:75ch; }}
.stats {{ display:flex; flex-wrap:wrap; gap:10px; margin:18px 0 6px; }}
.stat {{ background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:10px 16px; min-width:120px; }}
.stat b {{ display:block; font-size:22px; font-variant-numeric:tabular-nums; }}
.stat span {{ color:var(--muted); font-size:13px; }}
.toc {{ display:flex; flex-wrap:wrap; gap:8px; margin:10px 0 0; }}
.toc a {{ color:var(--accent); text-decoration:none; border:1px solid var(--line); background:var(--panel); padding:4px 12px; border-radius:999px; font-size:13px; }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(330px,1fr)); gap:14px; }}
.card {{ background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:16px 18px; }}
.card header {{ display:flex; gap:12px; align-items:center; margin-bottom:6px; }}
.card h3 {{ margin:0; font-size:16px; }}
.card p {{ margin:6px 0; }}
.card p.more {{ color:var(--muted); font-size:14px; }}
.ic {{ border-radius:12px; flex:none; }}
.tag {{ font-size:12px; color:var(--muted); }}
.badge {{ display:inline-block; font-size:11px; font-weight:700; letter-spacing:.03em; text-transform:uppercase; padding:2px 8px; border-radius:6px; background:var(--chip); color:var(--accent); margin-right:6px; }}
.badge.warn {{ color:var(--warn); }}
.chips {{ display:flex; flex-wrap:wrap; gap:5px; margin-top:8px; }}
.chip {{ background:var(--chip); border-radius:6px; padding:2px 8px; font-size:12.5px; }}
.sprites {{ display:flex; flex-wrap:wrap; gap:6px; align-items:flex-end; margin:10px 0 4px; padding:10px; border-radius:10px; background:repeating-conic-gradient(#c9cbd0 0 25%,#dddfe3 0 50%) 0 0/12px 12px; }}
.sp {{ image-rendering:pixelated; height:auto; }}
.codes {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(210px,1fr)); gap:6px; margin-top:10px; }}
.code {{ font:13px ui-monospace,SFMono-Regular,Menlo,monospace; background:var(--chip); padding:5px 9px; border-radius:7px; display:flex; justify-content:space-between; gap:8px; }}
.code span {{ font-family:system-ui; color:var(--muted); font-size:12px; text-align:right; }}
.notice {{ border-left:3px solid var(--warn); background:color-mix(in srgb,var(--warn) 9%,transparent); padding:10px 14px; border-radius:8px; margin:12px 0; }}
ul.plain {{ margin:6px 0; padding-left:18px; }}
ul.plain li {{ margin:3px 0; }}
code {{ font:13px ui-monospace,SFMono-Regular,Menlo,monospace; background:var(--chip); padding:1px 5px; border-radius:4px; word-break:break-all; }}
.muted {{ color:var(--muted); }}
footer {{ margin-top:50px; color:var(--muted); font-size:13px; }}
</style></head><body><div class="wrap">

<h1>What's inside the Nokia 235 4G firmware</h1>
<p class="lede">Apps, hidden menus, secret codes, online services and leftovers found while reverse-engineering the
TA-1614 flash dump. Everything below comes from the phone's own resources and code images. Items marked
<span class="badge">confirmed</span> were seen in the resources or code; <span class="badge warn">inferred</span> means the purpose is
deduced from names and strings, not tested on the phone.</p>
<div class="stats">
  <div class="stat"><b>{stats['modules']}</b><span>resource modules</span></div>
  <div class="stat"><b>{stats['images']:,}</b><span>images</span></div>
  <div class="stat"><b>{stats['strings']:,}</b><span>texts × {stats['langs']} languages</span></div>
  <div class="stat"><b>{stats['sounds']}</b><span>sounds</span></div>
  <div class="stat"><b>{len(codes)}</b><span>dial codes in code</span></div>
</div>
<nav class="toc"><a href="#apps">Apps</a><a href="#games">Games</a><a href="#hidden">Hidden menus &amp; codes</a>
<a href="#online">Online services</a><a href="#leftovers">Leftovers</a><a href="#tech">Under the hood</a><a href="gallery.html">Full resource gallery →</a></nav>

<h2 id="apps">Apps</h2>
<p>Each app has its own resource module. Icons are the real main-menu icons from the firmware.</p>
<div class="grid">{''.join(app_card(*a) for a in apps)}</div>

<h2 id="games">Games</h2>
<p>Ten games from two publishers, all as <b>try-before-you-buy demos</b>: a few free plays, then the full game is unlocked
with a code you receive after paying by premium SMS.</p>
<div class="grid">
<article class="card"><header>{icon("IMAGE_MAINMENU_ICON_GAME")}<div><h3>Gameloft collection</h3><span class="tag">module 48 · <code>gameloft_gui.c</code>, <code>gameloft_network.c</code></span></div></header>
<p><span class="badge">confirmed</span><b>Tetris</b> (unlock all 50 levels), <b>Ninja Up</b>, <b>Air Strike</b>, <b>Arrow Master</b> ("save the Queen"),
<b>Snake</b> (Classic, Modern and Campaign modes with mazes: Box, Tunnel, Mill, Rails, Apartment) and <b>Blackjack</b>.
"Gameloft Presents … 2024 Gameloft". Purchase: "Valid for 30 days. No auto-renewal. + cost of 1 SMS", support.gameloft.com;
revive packs are sold too. Billing is looked up per carrier (<code>Gameloft_Get_mcc_mnc</code>).</p>
<div class="sprites">{sprites(48, 16)}</div></article>
<article class="card"><header>{icon("IMAGE_MAINMENU_ICON_GAME")}<div><h3>Origin Data game pack</h3><span class="tag">module 57 · <code>ORIGIN_DATA_SMART_GAME_*</code></span></div></header>
<p><span class="badge">confirmed</span><b>Doodle Jump</b> (Lima Sky; Classic, Jungle and Space games), <b>Crossy Road</b> (Hipster Whale;
play as Chicken, Lucky Cat or Rusty Robot), <b>Football Cup</b> (pick a country) and <b>Racing Attack</b>.
Unlock by SMS ("Play – %d free trial(s) left", "Enter unlock code"); prices are fetched per carrier from
<code>http://profiles.hlp.im/api/profiles/update?…&amp;mccmnc=%d</code>; support <code>help@hlp.im</code>.</p>
<div class="sprites">{sprites(57, 18)}</div></article>
</div>

<h2 id="hidden">Hidden menus &amp; secret codes</h2>
<p>Menus that normal users never see, reachable through dial codes typed on the home screen.</p>
<div class="notice"><b>Careful:</b> none of these codes have been tried on the phone. Some engineering options change radio
settings, the IMEI or partitions, and on classic Nokias <code>*#7370#</code> wiped the phone. Make sure you have the backup before experimenting.</div>
<div class="grid">
<article class="card"><header><div><h3>Factory / engineering test menu</h3><span class="tag">module 17 · {len(strings.get(17, []))} texts · <code>MMIENG_*</code></span></div></header>
<p><span class="badge">confirmed</span>The factory test suite: automatic phone test, aging test, reboot test, LCD/vibrator/speaker/SD-card/torch tests,
audio tuning (sidetone, PGA, digital gain), RF and band selection, assert/crash modes, ARM/DSP logging to microSD,
<b>"Update IMEI Number"</b>, <b>"Hidden partition visible"</b>, Bluetooth EUT/BQB test modes, "Restore English language".</p>
<div class="chips">{''.join(f"<span class=chip>{E(s)}</span>" for s in notable_eng)}</div></article>
<article class="card"><header><div><h3>Network engineering monitor</h3><span class="tag">module 19</span></div></header>
<p><span class="badge">confirmed</span>Live modem diagnostics: L1/L2/L3 and NAS info, serving and neighbour cells, BLER, timeslot measurements, DSP reset.</p>
<div class="chips">{''.join(f"<span class=chip>{E(s)}</span>" for s in net_items)}</div></article>
</div>

<div class="card" style="margin-top:14px"><h3>Language override codes <span class="badge warn">inferred</span></h3>
<p class="muted">The classic Nokia scheme <code>*#00&lt;country code&gt;#</code> switches the UI language; <code>*#0000#</code> goes back to automatic.
Only 12 UI languages are installed, so most of these do nothing useful on this phone.</p>
<div class="codes">{''.join(f'<div class="code">{E(c)}<span>{E(cc_lang[c[2:6]])}</span></div>' for c in lang_codes)}</div></div>

<div class="card" style="margin-top:14px"><h3>Engineering &amp; test codes <span class="badge warn">purpose not verified</span></h3>
<p class="muted">Stored next to the engineering-mode code (<code>MMIENG_MAIN</code>). <code>8378</code> spells TEST on the keypad.
Expect test modes, version info, logging switches and factory functions.</p>
<div class="codes">{''.join(f'<div class="code">{E(c)}<span>{"test mode" if "8378" in c else "engineering"}</span></div>' for c in eng_codes)}</div>
<p class="muted small" style="margin-top:10px"><code>*#06#</code> shows the IMEI, as on every phone.</p></div>

<div class="card" style="margin-top:14px"><h3>Registration SMS <span class="badge warn">inferred</span></h3>
<p>Codes {', '.join(f'<code>{E(c)}</code>' for c in reg_codes)} sit next to the strings <code>Mo body:</code>, <code>Shortcode:</code>,
<code>Project_id=%d</code>, <code>RANDOM_CODE:%d</code>, <code>Plmn=%d</code> and a date <code>20240429</code>. That looks like a
<b>device registration / sales-tracking SMS</b> that the phone sends to a short code; the codes probably show its status or trigger it.</p></div>

<h2 id="online">Online services</h2>
<p>Servers and services the firmware knows about.</p>
<div class="grid">
<article class="card"><h3>Puffin cloud apps ("lycoris")</h3>
<p><span class="badge">confirmed</span>A client for <b>CloudMosa's Puffin</b> cloud platform: apps run on a server and are streamed to the phone.
It includes session management, uploads, text input, audio/MP4 streaming and a camera permission (<code>allow_puffin_with_camera</code>).
This is how HMD offers "cloud apps" on 2024 feature phones.</p>
<ul class="plain">{''.join(f"<li><code>{E(h)}</code></li>" for h in puffin_hosts)}</ul></article>
<article class="card"><h3>Software updates (FOTA)</h3>
<p><span class="badge">confirmed</span>Two update systems: <b>Redstone FOTA</b> and HMD's own <b>SWOTA</b>. Plus an update screen that scans for
<code>.pac</code> packages ("Fota Pac List", "Scan Packages") and a <code>.pac</code> installer in the kernel that can flash MMIRes, kernel, user image and NV.</p>
<ul class="plain">{''.join(f"<li><code>{E(h)}</code></li>" for h in hosts if "ota" in h or "productsapi" in h)}</ul>
<div class="chips">{sample(56, 10)}</div></article>
<article class="card"><h3>Device activation &amp; feedback (HMD)</h3>
<p><span class="badge">confirmed</span>The phone knows HMD's device API <code>dapi.hmdglobal.net</code> (and a <code>.cn</code> twin) with two services,
each with an API key embedded in the firmware (redacted here):</p>
<ul class="plain"><li><code>/api/v1/dafp/activation</code>: <b>device activation</b>, i.e. the phone reporting itself to HMD.</li>
<li><code>/api/v1/npsfp/feedback</code>: upload of the <b>satisfaction (NPS) survey</b>, whose texts still say "Feedback to Microsoft".</li></ul>
<p><span class="badge warn">inferred</span>Together with the registration-SMS strings this looks like HMD's activation and sales tracking. When and over
which channel (data or SMS) it is sent hasn't been checked.</p></article>
<article class="card"><h3>Opera Mini 4</h3>
<p><span class="badge">confirmed</span>Opera Mini 4 code is compiled in (<code>mmi_app/app/operamini4/…</code>, Opera device font and key/pen tracker),
with a Google search URL <code>client=ms-opera_mb</code>. There's also a main-menu icon for it (<code>IMAGE_MAINMENU_ICON_OPERAMINI</code>).</p>
<p>{icon("IMAGE_MAINMENU_ICON_OPERAMINI", 40)} {icon("IMAGE_MAINMENU_ICON_DORADO", 40)}</p></article>
<article class="card"><h3>Other addresses in the code</h3>
<ul class="plain">{''.join(f"<li><code>{E(h)}</code></li>" for h in hosts if not ("ota" in h or "productsapi" in h))}</ul>
<p class="muted">The browser identifies itself with old user-agent profiles (Nokia NN95 and Sony Ericsson K700 UAProf links).</p></article>
</div>

<h2 id="leftovers">Leftovers</h2>
<p>Features and data from other markets, other phones or older platforms that are still in this firmware.</p>
<div class="grid">
<article class="card"><h3>"Feedback to Microsoft"</h3>
<p><span class="badge">confirmed</span>A complete customer-satisfaction survey ("How likely… 0–10, feedback to Microsoft"), from the years when
Microsoft owned Nokia's feature-phone business and Series 30+.</p><div class="chips">{sample(42, 8)}</div></article>
<article class="card"><h3>Chinese-market leftovers</h3>
<p><span class="badge">confirmed</span>China Mobile / China Unicom access points (CMCC, CUCC), a <code>MMIAPISET_IsChinaVersion</code> switch,
Pinyin, Zhuyin and stroke input with fuzzy-Pinyin settings, T9 Chinese (simplified and traditional), CMMB mobile-TV test menus.</p>
<div class="chips">{sample(24, 8)}{sample(2, 10, lambda s: "/" in s)}</div></article>
<article class="card"><h3>~60 input languages</h3>
<p><span class="badge">confirmed</span>Only 12 UI languages are installed, but the input-method module lists many more keyboards,
plus shaping code for Thai, Khmer, Myanmar and Tibetan scripts and bidi (right-to-left) text.</p>
<div class="chips">{''.join(f"<span class=chip>{E(s)}</span>" for s in input_langs)}</div></article>
<article class="card"><h3>Hidden main-menu icons</h3>
<p><span class="badge warn">inferred</span>Menu icons exist for apps that aren't in this phone's menu: Opera Mini, Dorado, STK (SIM toolkit),
one-key backup, unit converter, countdown timer, video recorder, download manager.</p>
<p>{''.join(icon(n, 40) for n in ("IMAGE_MAINMENU_ICON_STK", "IMAGE_MAINMENU_ICON_IKEYBACKUP", "IMAGE_MAINMENU_ICON_UNITCONVERSION", "IMAGE_MAINMENU_ICON_COUNTEDTIME", "IMAGE_MAINMENU_ICON_DV", "IMAGE_MAINMENU_ICON_LINK", "IMAGE_MAINMENU_ICON_OTHERS", "IMAGE_MAINMENU_ICON_SECURITY", "IMAGE_MAINMENU_ICON_TOOLS"))}</p></article>
<article class="card"><h3>Wi-Fi and VoWiFi test hooks</h3>
<p><span class="badge">confirmed</span>The phone has no Wi-Fi, yet there are VoWiFi AT commands (<code>+VOWIFIEN</code>, <code>+WIFISYNC</code>),
a <code>+SPWIFITEST</code> command and a WLAN radio-frequency test window in engineering mode. These come from the shared Unisoc platform.</p></article>
<article class="card"><h3>HMD boot logo &amp; wallpapers</h3>
<p><span class="badge">confirmed</span>The boot logo says "HMD – Makers of Nokia phones". Three 240×320 wallpapers ship in the resources.</p>
<div class="sprites">{''.join(f'<img class="sp" src="{E(png(r))}" style="max-width:90px" alt="">' for r in by_mod.get(39, [])[:3])}
<img class="sp" src="resources/_global/logo_0.png" style="max-width:90px" alt=""></div></article>
</div>

<h2 id="tech">Under the hood</h2>
<div class="grid">
<article class="card"><h3>Platform</h3><ul class="plain">
<li>Unisoc T107 (UMS9117), MOCOR RTOS with the Series 30+ UI</li>
<li>Signed boot chain boot0 → boot1 → kernel → MMI app (RSA-2048). The boot ROM doesn't check boot0.</li>
<li>LTE with <b>VoLTE / IMS</b> (SIP stack), VoLTE status icons</li>
<li>LCD controller ST7789P3 (three panel variants supported)</li></ul></article>
<article class="card"><h3>Text &amp; fonts</h3><ul class="plain">
<li>One vector UI font: a <b>Noto Sans</b> subset (1,360 characters), rendered by Unisoc's <code>spml</code> engine (OpenType GPOS/kern, autofit hinting)</li>
<li>T9 predictive text by Tegic (2005 copyright) with LDB dictionaries</li>
<li>12 UI languages: {E(", ".join(langs))}</li></ul></article>
<article class="card"><h3>Debug features</h3><ul class="plain">
<li>ARM, DSP and CM4 logs can be saved to the microSD card (<code>E:\\Logsave\\armlog_*.log</code>)</li>
<li>USB logging switch, assert/crash modes, Layer1 monitor</li>
<li>A test harness for the cloud client (<code>puffin_test_app</code>, memory/assert tests) is compiled in</li></ul></article>
</div>

<footer>Generated by <code>tools/discoveries.py</code> from the local extract. Contains HMD firmware graphics: keep it private.</footer>
</div></body></html>"""

# ---------- S60 frame (shared with the gallery, see s60page.py) ----------
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import s60page  # noqa: E402
s60page.install_assets(EX)
I = s60page.icon
body = page.split('<div class="wrap">', 1)[1].split("<footer>", 1)[0]
lede = re.search(r'<p class="lede">(.*?)</p>', body, re.S).group(1)
stat_icons = ["folder", "images", "table", "sound", "phone"]
stats_html = re.search(r'<div class="stats">(.*?)</div>\s*<nav', body, re.S).group(1)
stat_items = re.findall(r'<div class="stat"><b>(.*?)</b><span>(.*?)</span></div>', stats_html)
stats_html = "".join(f'<div class="stat">{I(stat_icons[i % len(stat_icons)], 32)}<div><b>{b}</b><span>{t}</span></div></div>'
                     for i, (b, t) in enumerate(stat_items))
rest = body[body.index("</nav>") + len("</nav>"):]
SEC_ICON = {"apps": "application_view_icons", "games": "controller", "hidden": "eye", "online": "world",
            "leftovers": "package_go", "tech": "cog"}
out_parts = [f'<section class="panel" id="about"><div class="panel-head">{I("information")}<h2>About this page</h2></div>'
             f'<div class="panel-body"><p class="lead">{lede}</p><div class="stats">{stats_html}</div>'
             f'<p class="muted small" style="margin:12px 0 0">Generated by <code>tools/discoveries.py</code> from the local extract. '
             f'Contains HMD firmware graphics: keep it private.</p></div></section>']
for m in re.finditer(r'<h2 id="(\w+)">(.*?)</h2>\s*(?:<p>(.*?)</p>)?(.*?)(?=<h2 id=|\Z)', rest, re.S):
    sid, title, lead, content = m.group(1), m.group(2), m.group(3), m.group(4)
    content = content.replace('<div class="notice">', f'<div class="notice">{I("error", 32)}<div>', 1)
    if 'class="notice"' in m.group(4):
        content = content.replace("Make sure you have the backup before experimenting.</div>",
                                  "Make sure you have the backup before experimenting.</div></div>", 1)
    content = content.replace('<div class="card" style="margin-top:14px">', '<div class="card" style="margin-top:12px">')
    out_parts.append(f'<section class="panel" id="{sid}"><div class="panel-head">{I(SEC_ICON.get(sid, "information"))}'
                     f'<h2>{title}</h2></div><div class="panel-body">'
                     + (f'<p class="lead">{lead}</p>' if lead else "") + content + "</div></section>")
tabs = [("#about", "About", "information"), ("#apps", "Apps", "application_view_icons"), ("#games", "Games", "controller"),
        ("#hidden", "Hidden & codes", "eye"), ("#online", "Online", "world"), ("#leftovers", "Leftovers", "package_go"),
        ("#tech", "Under the hood", "cog"), ("gallery.html", "Gallery", "images")]
page = s60page.page("What's inside the firmware", "Nokia 235 4G (TA-1614) · apps, hidden menus, secret codes",
                    "magnifier", "\n".join(out_parts), tabs=tabs, right=("Gallery", "gallery.html"))

out = os.path.join(EX, "discoveries.html")
open(out, "w", encoding="utf-8").write(page)
print("wrote", out, f"({len(codes)} codes, {len(lang_codes)} language codes, {len(eng_codes)} engineering codes)")
