#!/usr/bin/env python3
"""Nokia 235 4G Theme Studio - local web app.

usage: python3 -I tools/webapp/server.py [--port 8235]
then open http://127.0.0.1:8235/

Only listens on 127.0.0.1. Nothing here talks to the phone: builds produce files plus the
spd_dump commands to run yourself (see tools/flash_plan.py).
"""
import argparse, csv, io, json, mimetypes, os, re, shutil, subprocess, sys, threading, time, traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
ROOT = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)

EXTRACT = os.path.join(ROOT, "extracted")
THEMES = os.path.join(ROOT, "themes")
NAND = os.path.join(ROOT, "dump", "nand_raw.bin")
BACKUP_OOB = os.path.join(ROOT, "backup", "nand_raw_oob.bin")
STATIC = os.path.join(HERE, "static")
NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")

SIM_IMAGES = ["IMAGE_STATUS_BAR", "IMAGE_IDLE_TITLE_ICON_SIGNAL5_AND_T", "IMAGE_IDLE_TITLE_ICON_BATTERY8",
              "IMAGE_MAINMENU_ICON_SELECT"]
SIM_STRINGS = ["Menu", "Select", "Back", "Options", "Contacts", "Settings", "Display", "Sounds",
               "Language", "Phone settings", "Security", "Date and time", "Call settings", "Messages"]
# common-module images identified from photos of a stock phone (not in the cscs name list)
SIM_IMAGE_IDX = dict(NO_SIM=488, SIM1=489, SIM2=490, BATTERY=58, SK_MENU=391, SK_BACK=392, SK_BAR=390,
                     RING=222, LOCK_LEFT=686, LOCK_RIGHT=684, BIG_BG=1250)
# (module, string id) for texts whose English wording is ambiguous
SIM_STRING_IDS = {"Select": (0, 15), "Back": (0, 17), "Unlock": (0, 29), "No SIM card": (0, 3593), "Monday": (0, 192)}
WALLPAPER = (39, 0)  # module 39 image 0: the default 240x320 wallpaper


class Data:
    """Stock resources read from the extract."""
    def __init__(self):
        if not os.path.exists(os.path.join(EXTRACT, "resources", "INDEX.csv")):
            print("no extract found, running tools/extract.py (takes a minute)...")
            subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "extract.py"), NAND, EXTRACT], check=True)
        res = os.path.join(EXTRACT, "resources")
        self.images = {}
        self.names = {}
        for r in csv.DictReader(open(os.path.join(res, "INDEX.csv"))):
            mi, i = int(r["module"]), int(r["index"])
            png = r["file"].rsplit(".", 1)[0] + ".png" if r["png_preview"] else None
            self.images[(mi, i)] = dict(module=mi, index=i, w=int(r["width"]), h=int(r["height"]),
                                       kind=r["kind"], name=r.get("name", ""),
                                       stock="/extracted/resources/" + png if png else None,
                                       file=os.path.basename(r["file"]))
            if r.get("name"):
                self.names.setdefault(r["name"], (mi, i))
        self.langs = [l.split(None, 1)[1] for l in open(os.path.join(res, "_global", "lang.txt")) if l.strip()]
        self.strings = {}
        self.by_text = {}
        with open(os.path.join(res, "strings_all.csv"), encoding="utf-8") as f:
            for r in csv.reader(f):
                if r[0] == "module":
                    continue
                key = (int(r[0]), int(r[1]))
                self.strings[key] = r[2:]
                self.by_text.setdefault(r[2].strip().lower(), key)
        self.modules = []
        mods = sorted({k[0] for k in self.images} | {k[0] for k in self.strings})
        for mi in mods:
            en = [v[0] for k, v in sorted(self.strings.items()) if k[0] == mi and 2 < len(v[0]) < 26]
            label = " · ".join(list(dict.fromkeys(en))[:4])
            self.modules.append(dict(id=mi, label=label or "(no text)",
                                     images=sum(1 for k in self.images if k[0] == mi),
                                     strings=sum(1 for k in self.strings if k[0] == mi)))
        # stock colour table (module 0, type 6) + names from the cscs list (COLOR_RES_*)
        from sres_pack import SresContainer, read_partition
        cont = SresContainer(read_partition(open(NAND, "rb").read()))
        cnames = {}
        cs = os.path.join(res, "_global", "cscs_image_names.txt")
        for l in open(cs) if os.path.exists(cs) else []:
            k, n = l.split(None, 1)
            if n.startswith("COLOR_RES_"):
                cnames[int(k, 16)] = n.strip()
        self.colors = []
        for i, v in enumerate(cont.colors()):
            r, g, b = (v >> 11 & 31) * 255 // 31, (v >> 5 & 63) * 255 // 63, (v & 31) * 255 // 31
            self.colors.append(dict(idx=i, name=cnames.get(i, f"colour {i}"), value=f"#{r:02x}{g:02x}{b:02x}"))
        self.sounds = []
        sd = os.path.join(EXTRACT, "sounds")
        for fn in sorted(os.listdir(sd)) if os.path.isdir(sd) else []:
            m = re.match(r"module_(\d+)_(\d+)\.(\w+)$", fn)
            if m:
                self.sounds.append(dict(module=int(m.group(1)), index=int(m.group(2)), ext=m.group(3),
                                        url="/extracted/sounds/" + fn,
                                        size=os.path.getsize(os.path.join(sd, fn))))

    def string(self, text):
        k = self.by_text.get(text.lower())
        return self.strings[k] if k else [text] * len(self.langs)

    def saved_menu(self):
        """the phone's saved menu order (NV item 0xca0) from the dump"""
        if not hasattr(self, "_saved"):
            import nv_menu
            self._saved = nv_menu.saved_list_from_main(open(NAND, "rb").read())
        return self._saved

    def sim(self):
        """Simulator data. The main menu comes from the MMI app table + NV (tools/mmi_menu.py): real icons,
        real labels, real stock order."""
        import mmi_menu
        if not hasattr(self, "_menu"):
            self._menu = mmi_menu.stock(open(NAND, "rb").read())
        apps = []
        for a in self._menu["apps"]:
            m, i = a["text"]
            apps.append(dict(app=a["app"], key="%d:%d" % tuple(a["icon"]),
                             big="%d:%d" % tuple(a["big_icon"]) if a["big_icon"] else None,
                             text_key=f"{m}:{i}", label=self.strings.get((m, i), [f"{m}:{i}"] * len(self.langs)),
                             stk=a["stk"], cloud=a["cloud"]))
        imgs = {n: "%d:%d" % self.names[n] for n in SIM_IMAGES if n in self.names}
        imgs.update({n: f"0:{i}" for n, i in SIM_IMAGE_IDX.items()})
        keys = {}
        for t in SIM_STRINGS + ["Send someone a message and say Hi!"]:
            k = self.by_text.get(t.lower())
            if k:
                keys[t] = "%d:%d" % k
        strings = {s: self.string(s) for s in SIM_STRINGS}
        for t, k in SIM_STRING_IDS.items():
            keys[t] = "%d:%d" % k
            strings[t] = self.strings.get(k, [t] * len(self.langs))
        return dict(apps=apps, slots=self._menu["slots"], saved=self.saved_menu(), images=imgs, wallpaper="%d:%d" % WALLPAPER,
                    strings=strings, string_keys=keys,
                    sample=self.string("Send someone a message and say Hi!"), logo="/extracted/resources/_global/logo_0.png")

DATA = None
BUILDS = {}  # theme -> dict(state, log, started)


def theme_dir(name):
    if not NAME_RE.match(name or ""):
        raise ValueError("bad theme name")
    return os.path.join(THEMES, name)


def theme_state(name):
    d = theme_dir(name)
    if not os.path.isdir(d):
        raise FileNotFoundError(name)
    images = {}
    for root, _, files in os.walk(d):
        m = re.search(r"module_(\d+)[/\\]images$", root)
        if not m:
            continue
        for f in files:
            mm = re.match(r"(\d+)_.*\.png$", f)
            if mm:
                rel = os.path.relpath(os.path.join(root, f), THEMES).replace(os.sep, "/")
                images[f"{int(m.group(1))}:{int(mm.group(1))}"] = f"/themes/{rel}?v={int(os.path.getmtime(os.path.join(root, f)))}"
    font = None
    fj = os.path.join(d, "font", "font.json")
    if os.path.exists(fj):
        font = json.load(open(fj))
    sounds = {}
    sd = os.path.join(d, "sounds")
    for f in sorted(os.listdir(sd)) if os.path.isdir(sd) else []:
        m = re.match(r"module_(\d+)_(\d+)\.(\w+)$", f)
        if m:
            sounds[f"{int(m.group(1))}:{int(m.group(2))}"] = f"/themes/{name}/sounds/{f}"
    b = BUILDS.get(name)
    build = None
    if b:
        build = {k: v for k, v in b.items() if k != "thread"}
    elif os.path.exists(os.path.join(d, "build", "report.txt")):
        build = dict(state="done", log=open(os.path.join(d, "build", "report.txt")).read(),
                     files=_build_files(name))
    fits = {k: v for k, v in _fits(name).items() if k in images}
    tones = []
    tdir = os.path.join(d, "imported_tones")
    for f in sorted(os.listdir(tdir)) if os.path.isdir(tdir) else []:
        tones.append(dict(kind=f.split(".")[0], file=f, url=f"/themes/{name}/imported_tones/{f}"))
    src = os.path.join(d, "imported_from.json")
    imported = json.load(open(src)) if os.path.exists(src) else None
    texts = json.load(open(os.path.join(d, "texts.json"))) if os.path.exists(os.path.join(d, "texts.json")) else {}
    colors = json.load(open(os.path.join(d, "colors.json"))) if os.path.exists(os.path.join(d, "colors.json")) else {}
    lp = os.path.join(d, "logo", "logo.png")
    logo = f"/themes/{name}/logo/logo.png?v={int(os.path.getmtime(lp))}" if os.path.exists(lp) else None
    mj = os.path.join(d, "menu.json")
    menu = json.load(open(mj)).get("slots") if os.path.exists(mj) else None
    return dict(name=name, images=images, font=font, sounds=sounds, build=build, fits=fits, tones=tones, imported=imported,
                texts=texts, colors=colors, logo=logo, logo_fit=_fits(name).get("logo"), menu=menu)


def _build_files(name):
    out = {}
    bd = os.path.join(theme_dir(name), "build")
    for f in ("mmires_pages.bin", "mmires.bin", "report.txt", "flash_commands.txt"):
        if os.path.exists(os.path.join(bd, f)):
            out[f] = f"/themes/{name}/build/{f}"
    if os.path.exists(os.path.join(bd, "preview", "gallery.html")):
        out["preview gallery"] = f"/themes/{name}/build/preview/gallery.html"
    return out


# ----- SDK apps (Apps tab): list, build for the phone (.APP) and for the browser simulator (.wasm) -----
SDK_APPS = os.path.join(ROOT, "sdk", "apps")
SDK_BUILD = os.path.join(ROOT, "sdk", "build")
APP_RE = re.compile(r"^[a-z0-9_]{1,8}$")


def sdk_apps():
    out = []
    for d in sorted(os.listdir(SDK_APPS)) if os.path.isdir(SDK_APPS) else []:
        src = os.path.join(SDK_APPS, d)
        if not (APP_RE.match(d) and os.path.isdir(src)):
            continue
        mj = os.path.join(src, "app.json")
        meta = json.load(open(mj)) if os.path.exists(mj) else {}
        built = {ext: os.path.exists(os.path.join(SDK_BUILD, d.upper() + ext)) for ext in (".APP", ".wasm")}
        out.append(dict(name=d, api=meta.get("api", 0), title=meta.get("name", d), file=d.upper() + ".APP",
                        sources=sorted(f for f in os.listdir(src) if f.endswith((".c", ".h", ".json"))), built=built))
    return out


def sdk_build(name):
    if not APP_RE.match(name) or not os.path.isdir(os.path.join(SDK_APPS, name)):
        raise FileNotFoundError(name)
    os.makedirs(SDK_BUILD, exist_ok=True)
    src = os.path.join(SDK_APPS, name)
    tool = os.path.join(TOOLS, "build_app.py")
    log, ok = [], True
    for args in ([src, os.path.join(SDK_BUILD, name.upper() + ".APP")],
                 ["--wasm", src, os.path.join(SDK_BUILD, name.upper() + ".wasm")]):
        r = subprocess.run([sys.executable, "-I", tool] + args, capture_output=True, text=True)
        log.append((r.stdout + r.stderr).strip())
        ok = ok and r.returncode == 0
    return dict(ok=ok, log="\n".join(log), app=next(a for a in sdk_apps() if a["name"] == name))


# ----- Mods tab: menu entries -> SDK apps (MMI patch), the App manager's icon / label, Calendar+ tags -----
DEFAULT_TAGS = [["Work", "#468cff"], ["Personal", "#50c85a"], ["Family", "#ff9628"], ["Health", "#f04646"],
                ["Travel", "#be64ff"], ["Study", "#28d2d2"]]
APPMGR_ICONS = ((0, 1215, "1215_76x76.png"), (0, 1246, "1246_160x160.png"))	# Air Strike's row = the App manager
APPMGR_LABEL = (0, 4537)


def mods_state(name):
    d = theme_dir(name)
    mp = os.path.join(d, "mods.json")
    mods = json.load(open(mp)) if os.path.exists(mp) else {}
    mods.setdefault("redirects", {})
    mods.setdefault("tags", DEFAULT_TAGS)
    sdk = os.environ.get("SDK_M1_DIR") or os.path.join(ROOT, "flashtest", "sdk")	# as tools/build_sdk_m1.py
    plan_p = os.path.join(sdk, "mods", "plan.json")
    return dict(mods=mods, apps=[a["file"] for a in sdk_apps()],
                plan=json.load(open(plan_p)) if os.path.exists(plan_p) else None,
                installed=os.path.exists(os.path.join(sdk, "src_330.bin")))


def mods_put(name, body):
    mods = json.loads(body or b"{}")
    red = {}
    for k, v in (mods.get("redirects") or {}).items():
        mid = int(k, 0)
        if not 0 < mid < 0x100 or mid == 0x1c:
            raise ValueError("bad menu entry %r" % k)
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,8}\.[Aa][Pp][Pp]", v or ""):
            raise ValueError("bad app %r" % v)
        red[hex(mid)] = v.upper()
    tags = []
    for t in (mods.get("tags") or [])[:6]:
        nm, col = str(t[0])[:11], str(t[1])
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", col) or not re.fullmatch(r"[^\s]{1,11}", nm):
            raise ValueError("tag names: 1-11 characters, no spaces; colours #RRGGBB")
        tags.append([nm, col.lower()])
    json.dump(dict(redirects=red, tags=tags), open(os.path.join(theme_dir(name), "mods.json"), "w"), indent=1)
    return mods_state(name)


def tags_txt(name):
    tags = mods_state(name)["mods"]["tags"]
    return "".join("%s %s\r\n" % (n, c[1:].upper()) for n, c in tags)


def mods_build(name):
    mp = os.path.join(theme_dir(name), "mods.json")
    if not os.path.exists(mp):
        json.dump(dict(redirects={}, tags=DEFAULT_TAGS), open(mp, "w"))
    r = subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "build_mmi_mods.py"), mp],
                       capture_output=True, text=True)
    return dict(ok=r.returncode == 0, log=(r.stdout + r.stderr).strip(), **mods_state(name))


def appmgr_default(name):
    """the default Apps icon (sdk/menu/make_theme.py) and the name "Apps" into this theme"""
    src = os.path.join(THEMES, "sdk-apps", "module_00", "images")
    if not all(os.path.exists(os.path.join(src, f)) for _, _, f in APPMGR_ICONS):
        subprocess.run([sys.executable, "-I", os.path.join(ROOT, "sdk", "menu", "make_theme.py")], check=True,
                       capture_output=True)
    dst = os.path.join(theme_dir(name), "module_00", "images")
    os.makedirs(dst, exist_ok=True)
    for mi, idx, f in APPMGR_ICONS:
        for old in os.listdir(dst):
            if old.startswith("%04d_" % idx):
                os.remove(os.path.join(dst, old))
        shutil.copy(os.path.join(src, f), os.path.join(dst, f))
    tp = os.path.join(theme_dir(name), "texts.json")
    texts = json.load(open(tp)) if os.path.exists(tp) else {}
    texts["%d:%d" % APPMGR_LABEL] = {str(l): "Apps" for l in range(len(DATA.langs))}
    json.dump(texts, open(tp, "w"), ensure_ascii=False, indent=1)
    return theme_state(name)


def run_build(name, preview):
    d = theme_dir(name)
    bd = os.path.join(d, "build")
    st = BUILDS[name]
    try:
        if os.path.isdir(bd):
            shutil.rmtree(bd)
        cmd = [sys.executable, "-I", os.path.join(TOOLS, "build_mmires.py"), NAND, bd, "--theme", d]
        fj = os.path.join(d, "font", "font.json")
        if os.path.exists(fj):
            cmd += ["--font", os.path.join(d, "font", json.load(open(fj))["source"])]
        sd = os.path.join(d, "sounds")
        for f in sorted(os.listdir(sd)) if os.path.isdir(sd) else []:
            m = re.match(r"module_(\d+)_(\d+)\.(\w+)$", f)
            if m:
                cmd += ["--sound", f"{int(m.group(1))}:{int(m.group(2))}={os.path.join(sd, f)}"]
        if not preview:
            cmd.append("--no-preview")
        p = subprocess.run(cmd, capture_output=True, text=True)
        st["log"] = (p.stdout + p.stderr).strip()
        if p.returncode:
            st["state"] = "failed"
            return
        import flash_plan
        backup = BACKUP_OOB if os.path.exists(BACKUP_OOB) else None
        cmds = flash_plan.plan(os.path.join(bd, "mmires_pages.bin"), backup)
        mj = os.path.join(d, "menu.json")
        if os.path.exists(mj):
            # The menu is changed through the phone's own NV setting (tools/nv_menu.py), never by patching
            # the signed MMI app (that boot-loops, see NOTES.md). It needs a fresh read of the phone's NV area.
            import nv_menu
            ids = nv_menu.check_layout(json.load(open(mj))["slots"], DATA.saved_menu())
            st["log"] += f"\n\nmain menu: {len(ids)} items {ids} (NV items 0xca0 + 0x2a8, written with flashtest/stepN2_nv_menu.sh)"
            cmds += ("\n\n# MAIN MENU (NV setting, one appended page, nothing erased). Without booting in between:\n"
                     "cd ../flashtest\n./stepN1_read_nv.sh\n"
                     f"./stepN2_nv_menu.sh {os.path.abspath(mj)}\n"
                     "# undo: ./stepN1_read_nv.sh && ./stepN2_nv_menu.sh --stock")
        open(os.path.join(bd, "flash_commands.txt"), "w").write(cmds)
        st["files"] = _build_files(name)
        st["state"] = "done"
    except Exception:
        st["state"] = "failed"
        st["log"] = traceback.format_exc()
    finally:
        st["finished"] = time.time()


class Handler(BaseHTTPRequestHandler):
    server_version = "ThemeStudio/1"

    def log_message(self, fmt, *a):
        if "/api/" in (str(a[0]) if a else ""):
            sys.stderr.write("%s\n" % (fmt % a))

    # ----- helpers -----
    def send_json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def send_file(self, path):
        if not os.path.isfile(path):
            return self.send_error(404)
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if path.endswith(".ttf"):
            ctype = "font/ttf"
        size = os.path.getsize(path)
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        with open(path, "rb") as f:
            shutil.copyfileobj(f, self.wfile)

    def safe_join(self, base, rel):
        p = os.path.realpath(os.path.join(base, rel))
        if not p.startswith(os.path.realpath(base) + os.sep):
            raise PermissionError(rel)
        return p

    def body(self, limit=64 << 20):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise ValueError("upload too large")
        return self.rfile.read(n)

    # ----- routing -----
    def do_GET(self):
        try:
            u = urllib.parse.urlparse(self.path)
            p = urllib.parse.unquote(u.path)
            if p in ("/", "/index.html"):
                return self.send_file(os.path.join(STATIC, "index.html"))
            if p.startswith("/static/"):
                return self.send_file(self.safe_join(STATIC, p[len("/static/"):]))
            if p.startswith("/extracted/"):
                return self.send_file(self.safe_join(EXTRACT, p[len("/extracted/"):]))
            if p.startswith("/themes/"):
                return self.send_file(self.safe_join(THEMES, p[len("/themes/"):]))
            if p == "/api/meta":
                return self.send_json(dict(langs=DATA.langs, modules=DATA.modules, sim=DATA.sim(), colors=DATA.colors,
                                           named={n: "%d:%d" % k for n, k in DATA.names.items()},
                                           sounds=DATA.sounds, stock_font="/extracted/fonts/ui_font0.ttf"))
            m = re.match(r"^/api/module/(\d+)$", p)
            if m:
                mi = int(m.group(1))
                imgs = [v for k, v in sorted(DATA.images.items()) if k[0] == mi]
                strs = [dict(id=k[1], values=v) for k, v in sorted(DATA.strings.items()) if k[0] == mi]
                return self.send_json(dict(images=imgs, strings=strs))
            if p == "/api/images":  # all named / sim images in one go
                keys = u.query.split(",") if u.query else []
                out = {}
                for k in keys:
                    a, b = (int(x) for x in k.split(":"))
                    if (a, b) in DATA.images:
                        out[k] = DATA.images[(a, b)]
                return self.send_json(out)
            if p == "/api/nth":
                q = urllib.parse.parse_qs(u.query)
                return self.send_json(dict(dir=os.path.relpath(NTH_DIR, ROOT), items=nth_list(bool(q.get("refresh")))))
            m = re.match(r"^/api/nth/plan/(\d+)$", p)
            if m:
                items = nth_list()
                i = int(m.group(1))
                if not i < len(items) or "error" in items[i]:
                    raise ValueError("unknown S40 theme")
                plan = nth_import.icon_plan(os.path.join(NTH_DIR, items[i]["path"]))
                return self.send_json(dict(
                    targets=[dict(name=n, label=l, key="0:%d" % nth_import.APP_ICONS[l][0]) for n, l in nth_import.MENU_TARGETS],
                    icons=[dict(item_id=iid, target=t, usable=bool(mem),
                                thumb=f"/api/nth/icon/{i}/{iid}" if mem else None) for iid, mem, t in plan]))
            m = re.match(r"^/api/nth/icon/(\d+)/(\w+)$", p)
            if m:
                import zipfile
                from PIL import Image
                items = nth_list()
                i, iid = int(m.group(1)), m.group(2)
                path = os.path.join(NTH_DIR, items[i]["path"])
                mem = dict((a, b) for a, b, _ in nth_import.icon_plan(path)).get(iid)
                if not mem:
                    return self.send_error(404)
                im = Image.open(io.BytesIO(zipfile.ZipFile(path).read(mem)))
                im.seek(0)
                im = im.convert("RGBA")
                im.thumbnail((96, 96))
                out = io.BytesIO()
                im.save(out, "PNG")
                b = out.getvalue()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                return self.wfile.write(b)
            m = re.match(r"^/api/nth/thumb/(\d+)$", p)
            if m:
                items = nth_list()
                i = int(m.group(1))
                png = nth_thumb(items[i]) if i < len(items) and "error" not in items[i] else None
                if not png:
                    return self.send_error(404)
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(png)))
                self.send_header("Cache-Control", "max-age=3600")
                self.end_headers()
                return self.wfile.write(png)
            m = re.match(r"^/api/theme/([^/]+)/mods$", p)
            if m:
                return self.send_json(mods_state(m.group(1)))
            m = re.match(r"^/api/theme/([^/]+)/mods/TAGS\.TXT$", p)
            if m:
                b = tags_txt(m.group(1)).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Disposition", "attachment; filename=TAGS.TXT")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
                return
            if p == "/api/sdk/apps":
                return self.send_json(sdk_apps())
            if p.startswith("/sdk-build/"):
                return self.send_file(self.safe_join(SDK_BUILD, p[len("/sdk-build/"):]))
            m = re.match(r"^/api/sdk/source/([a-z0-9_]{1,8})/([A-Za-z0-9_.-]+)$", p)
            if m:
                f = self.safe_join(os.path.join(SDK_APPS, m.group(1)), m.group(2))
                return self.send_json(dict(name=m.group(2), text=open(f, encoding="utf-8", errors="replace").read()))
            if p == "/api/themes":
                os.makedirs(THEMES, exist_ok=True)
                return self.send_json(sorted(d for d in os.listdir(THEMES)
                                             if os.path.isdir(os.path.join(THEMES, d)) and NAME_RE.match(d)))
            m = re.match(r"^/api/theme/([^/]+)$", p)
            if m:
                return self.send_json(theme_state(m.group(1)))
            return self.send_error(404)
        except (PermissionError, ValueError) as e:
            return self.send_json(dict(error=str(e)), 400)
        except FileNotFoundError as e:
            return self.send_json(dict(error=f"not found: {e}"), 404)
        except Exception:
            traceback.print_exc()
            return self.send_json(dict(error="internal error"), 500)

    def do_POST(self):
        try:
            p = urllib.parse.urlparse(self.path).path
            m = re.match(r"^/api/theme/([^/]+)/mods/build$", p)
            if m:
                return self.send_json(mods_build(m.group(1)))
            m = re.match(r"^/api/theme/([^/]+)/appmgr/default$", p)
            if m:
                return self.send_json(appmgr_default(m.group(1)))
            m = re.match(r"^/api/sdk/build/([a-z0-9_]{1,8})$", p)
            if m:
                return self.send_json(sdk_build(m.group(1)))
            if p == "/api/themes":
                name = json.loads(self.body(4096) or b"{}").get("name", "")
                os.makedirs(theme_dir(name), exist_ok=True)
                return self.send_json(theme_state(name))
            m = re.match(r"^/api/theme/([^/]+)/logo/refit$", p)
            if m:
                mode = json.loads(self.body(4096) or b"{}").get("fit", "fill")
                if mode not in FIT_MODES:
                    raise ValueError("bad fit mode")
                self.save_logo(m.group(1), None, mode)
                return self.send_json(theme_state(m.group(1)))
            if p == "/api/nth/import":
                q = json.loads(self.body(4096) or b"{}")
                items = nth_list()
                i = int(q.get("id", -1))
                if not 0 <= i < len(items) or "error" in items[i]:
                    raise ValueError("unknown S40 theme")
                name = q.get("theme", "")
                td = theme_dir(name)
                if q.get("create"):
                    if os.path.exists(td):
                        raise ValueError(f"theme '{name}' already exists")
                    os.makedirs(td)
                elif not os.path.isdir(td):
                    raise FileNotFoundError(name)
                parts = [x for x in q.get("parts", list(nth_import.PARTS)) if x in nth_import.PARTS]
                mapping = q.get("mapping")
                if mapping is not None and not isinstance(mapping, dict):
                    raise ValueError("mapping must be an object")
                report = nth_import.apply(os.path.join(NTH_DIR, items[i]["path"]), td, EXTRACT, parts, mapping)
                return self.send_json(dict(theme=theme_state(name), report=report))
            m = re.match(r"^/api/theme/([^/]+)/sound/(\d+)/(\d+)/use-tone$", p)
            if m:
                name, mi, idx = m.group(1), int(m.group(2)), int(m.group(3))
                tone = json.loads(self.body(4096) or b"{}").get("tone", "")
                tdir = os.path.join(theme_dir(name), "imported_tones")
                src = next((f for f in (os.listdir(tdir) if os.path.isdir(tdir) else []) if f.split(".")[0] == tone), None)
                if not src or tone not in ("ringtone", "message"):
                    raise ValueError("no such imported tone")
                d = os.path.join(theme_dir(name), "sounds")
                os.makedirs(d, exist_ok=True)
                for f in os.listdir(d):
                    if f.startswith(f"module_{mi:02d}_{idx:03d}."):
                        os.remove(os.path.join(d, f))
                shutil.copyfile(os.path.join(tdir, src), os.path.join(d, f"module_{mi:02d}_{idx:03d}.{src.rsplit('.', 1)[1]}"))
                return self.send_json(theme_state(name))
            m = re.match(r"^/api/theme/([^/]+)/image/(\d+)/(\d+)/refit$", p)
            if m:
                name, mi, idx = m.group(1), int(m.group(2)), int(m.group(3))
                info = DATA.images.get((mi, idx))
                mode = json.loads(self.body(4096) or b"{}").get("fit", "fit")
                if not info or mode not in FIT_MODES:
                    raise ValueError("bad image or fit mode")
                _render_image(name, mi, idx, info, mode)
                return self.send_json(theme_state(name))
            m = re.match(r"^/api/theme/([^/]+)/build$", p)
            if m:
                name = m.group(1)
                theme_dir(name)
                q = json.loads(self.body(4096) or b"{}")
                if BUILDS.get(name, {}).get("state") == "running":
                    return self.send_json(dict(error="build already running"), 409)
                BUILDS[name] = dict(state="running", log="", started=time.time())
                t = threading.Thread(target=run_build, args=(name, bool(q.get("preview"))), daemon=True)
                t.start()
                return self.send_json(dict(state="running"))
            return self.send_error(404)
        except ValueError as e:
            return self.send_json(dict(error=str(e)), 400)
        except Exception:
            traceback.print_exc()
            return self.send_json(dict(error="internal error"), 500)

    def do_PUT(self):
        try:
            p = urllib.parse.urlparse(self.path)
            q = urllib.parse.parse_qs(p.query)
            m = re.match(r"^/api/theme/([^/]+)/image/(\d+)/(\d+)$", p.path)
            if m:
                name, mi, idx = m.group(1), int(m.group(2)), int(m.group(3))
                info = DATA.images.get((mi, idx))
                if not info:
                    raise ValueError("no such image")
                mode = q.get("fit", ["fit"])[0]
                if mode not in FIT_MODES:
                    raise ValueError("fit must be fill, stretch or fit")
                from PIL import Image
                data = self.body()
                im = Image.open(io.BytesIO(data))
                im.load()
                od = os.path.join(theme_dir(name), "originals", f"module_{mi:02d}")
                os.makedirs(od, exist_ok=True)
                for f in os.listdir(od):
                    if f.startswith(f"{idx:04d}."):
                        os.remove(os.path.join(od, f))
                imgfit.set_image(theme_dir(name), mi, idx, info["w"], info["h"], im, mode)  # keeps the original
                return self.send_json(theme_state(name))
            m = re.match(r"^/api/theme/([^/]+)/mods$", p.path)
            if m:
                return self.send_json(mods_put(m.group(1), self.body(1 << 16)))
            m = re.match(r"^/api/theme/([^/]+)/menu$", p.path)
            if m:
                import nv_menu
                name = m.group(1)
                slots = json.loads(self.body(1 << 14) or b"{}").get("slots")
                stock = DATA.sim()["slots"]
                if not isinstance(slots, list) or not all(x is None or isinstance(x, int) for x in slots):
                    raise ValueError("bad menu layout")
                nv_menu.check_layout(slots, DATA.saved_menu())  # what the phone can show (NV route)
                mp = os.path.join(theme_dir(name), "menu.json")
                if slots == stock:
                    if os.path.exists(mp):
                        os.remove(mp)
                else:
                    json.dump(dict(slots=slots), open(mp, "w"))
                return self.send_json(theme_state(name))
            m = re.match(r"^/api/theme/([^/]+)/text$", p.path)
            if m:
                name = m.group(1)
                q2 = json.loads(self.body(1 << 16) or b"{}")
                mi, sid, lang, text = int(q2["module"]), int(q2["id"]), int(q2["lang"]), str(q2.get("text", ""))
                stock = DATA.strings.get((mi, sid))
                if stock is None or not 0 <= lang < len(DATA.langs):
                    raise ValueError("no such string")
                if len(text) > 400:
                    raise ValueError("text too long")
                tp = os.path.join(theme_dir(name), "texts.json")
                texts = json.load(open(tp)) if os.path.exists(tp) else {}
                k = f"{mi}:{sid}"
                row = texts.get(k, {})
                if text == "" or text == stock[lang]:
                    row.pop(str(lang), None)
                else:
                    row[str(lang)] = text
                if row:
                    texts[k] = row
                else:
                    texts.pop(k, None)
                json.dump(texts, open(tp, "w"), ensure_ascii=False, indent=1)
                return self.send_json(theme_state(name))
            m = re.match(r"^/api/theme/([^/]+)/color/(\d+)$", p.path)
            if m:
                name, idx = m.group(1), int(m.group(2))
                val = json.loads(self.body(4096) or b"{}").get("color", "")
                if not re.fullmatch(r"#[0-9a-fA-F]{6}", val) or not idx < len(DATA.colors):
                    raise ValueError("bad colour")
                cp = os.path.join(theme_dir(name), "colors.json")
                cols = json.load(open(cp)) if os.path.exists(cp) else {}
                cols[str(idx)] = val.lower()
                json.dump(cols, open(cp, "w"), indent=1)
                return self.send_json(theme_state(name))
            m = re.match(r"^/api/theme/([^/]+)/logo$", p.path)
            if m:
                name = m.group(1)
                mode = q.get("fit", ["fill"])[0]
                if mode not in FIT_MODES:
                    raise ValueError("bad fit mode")
                from PIL import Image
                im = Image.open(io.BytesIO(self.body()))
                im.load()
                self.save_logo(name, im, mode)
                return self.send_json(theme_state(name))
            m = re.match(r"^/api/theme/([^/]+)/font$", p.path)
            if m:
                return self.send_json(self.put_font(m.group(1), q.get("filename", ["font.ttf"])[0]))
            m = re.match(r"^/api/theme/([^/]+)/sound/(\d+)/(\d+)$", p.path)
            if m:
                name, mi, idx = m.group(1), int(m.group(2)), int(m.group(3))
                ext = q.get("ext", [""])[0].lower()
                if ext not in ("mp3", "wav", "mid"):
                    raise ValueError("sound must be .mp3, .wav or .mid")
                data = self.body(8 << 20)
                d = os.path.join(theme_dir(name), "sounds")
                os.makedirs(d, exist_ok=True)
                for f in os.listdir(d):
                    if f.startswith(f"module_{mi:02d}_{idx:03d}."):
                        os.remove(os.path.join(d, f))
                open(os.path.join(d, f"module_{mi:02d}_{idx:03d}.{ext}"), "wb").write(data)
                return self.send_json(theme_state(name))
            return self.send_error(404)
        except ValueError as e:
            return self.send_json(dict(error=str(e)), 400)
        except Exception as e:
            traceback.print_exc()
            return self.send_json(dict(error=f"{type(e).__name__}: {e}"), 500)

    def save_logo(self, name, im, mode):
        d = os.path.join(theme_dir(name), "logo")
        os.makedirs(d, exist_ok=True)
        if im is not None:
            im.convert("RGBA").save(os.path.join(d, "original.png"))
        from PIL import Image
        src = Image.open(os.path.join(d, "original.png"))
        imgfit.resize(src, 240, 320, mode, (0, 0, 0, 255)).save(os.path.join(d, "logo.png"))
        fm = _fits(name)
        fm["logo"] = mode
        json.dump(fm, open(os.path.join(theme_dir(name), "fit.json"), "w"))

    def put_font(self, name, filename):
        import sfon, ttf2sfon
        ext = os.path.splitext(filename)[1].lower()
        if ext not in (".ttf", ".otf"):
            raise ValueError("font must be .ttf or .otf")
        d = os.path.join(theme_dir(name), "font")
        if os.path.isdir(d):
            shutil.rmtree(d)
        os.makedirs(d)
        src = "source" + ext
        open(os.path.join(d, src), "wb").write(self.body(32 << 20))
        res = ttf2sfon.convert(os.path.join(d, src), os.path.join(EXTRACT, "fonts", "ui_font0.sfon"),
                               os.path.join(d, "ui_font.sfon"))
        # preview = the converted phone font turned back into TTF: what you see is what the phone gets
        sfon.to_ttf(sfon.Sfon(open(os.path.join(d, "ui_font.sfon"), "rb").read()),
                    os.path.join(d, "preview.ttf"))
        info = dict(source=src, original=os.path.basename(filename), size=res["size"],
                    stock_size=res["stock_size"], chars=res["chars"],
                    missing=len(res["missing"]), too_big=len(res["too_big"]),
                    preview=f"/themes/{name}/font/preview.ttf?v={int(time.time())}")
        json.dump(info, open(os.path.join(d, "font.json"), "w"))
        return theme_state(name)

    def do_DELETE(self):
        try:
            p = urllib.parse.urlparse(self.path).path
            m = re.match(r"^/api/theme/([^/]+)/image/(\d+)/(\d+)$", p)
            if m:
                name, mi, idx = m.group(1), int(m.group(2)), int(m.group(3))
                d = os.path.join(theme_dir(name), f"module_{mi:02d}", "images")
                for f in os.listdir(d) if os.path.isdir(d) else []:
                    if f.startswith(f"{idx:04d}_"):
                        os.remove(os.path.join(d, f))
                od = os.path.join(theme_dir(name), "originals", f"module_{mi:02d}")
                for f in os.listdir(od) if os.path.isdir(od) else []:
                    if f.startswith(f"{idx:04d}."):
                        os.remove(os.path.join(od, f))
                fits = _fits(name)
                if fits.pop(f"{mi}:{idx}", None):
                    json.dump(fits, open(os.path.join(theme_dir(name), "fit.json"), "w"))
                return self.send_json(theme_state(name))
            m = re.match(r"^/api/theme/([^/]+)/menu$", p)
            if m:
                mp = os.path.join(theme_dir(m.group(1)), "menu.json")
                if os.path.exists(mp):
                    os.remove(mp)
                return self.send_json(theme_state(m.group(1)))
            m = re.match(r"^/api/theme/([^/]+)/color/(\d+)$", p)
            if m:
                cp = os.path.join(theme_dir(m.group(1)), "colors.json")
                cols = json.load(open(cp)) if os.path.exists(cp) else {}
                cols.pop(m.group(2), None)
                json.dump(cols, open(cp, "w"), indent=1)
                return self.send_json(theme_state(m.group(1)))
            m = re.match(r"^/api/theme/([^/]+)/logo$", p)
            if m:
                d = os.path.join(theme_dir(m.group(1)), "logo")
                if os.path.isdir(d):
                    shutil.rmtree(d)
                fm = _fits(m.group(1))
                if fm.pop("logo", None):
                    json.dump(fm, open(os.path.join(theme_dir(m.group(1)), "fit.json"), "w"))
                return self.send_json(theme_state(m.group(1)))
            m = re.match(r"^/api/theme/([^/]+)/font$", p)
            if m:
                d = os.path.join(theme_dir(m.group(1)), "font")
                if os.path.isdir(d):
                    shutil.rmtree(d)
                return self.send_json(theme_state(m.group(1)))
            m = re.match(r"^/api/theme/([^/]+)/sound/(\d+)/(\d+)$", p)
            if m:
                name, mi, idx = m.group(1), int(m.group(2)), int(m.group(3))
                d = os.path.join(theme_dir(name), "sounds")
                for f in os.listdir(d) if os.path.isdir(d) else []:
                    if f.startswith(f"module_{mi:02d}_{idx:03d}."):
                        os.remove(os.path.join(d, f))
                return self.send_json(theme_state(name))
            return self.send_error(404)
        except ValueError as e:
            return self.send_json(dict(error=str(e)), 400)


import imgfit  # noqa: E402
import nth_import  # noqa: E402
FIT_MODES = imgfit.FIT_MODES
NTH_DIR = os.path.join(ROOT, "nth")
NTH_CACHE = {"items": None}


def _render_image(name, mi, idx, info, mode):
    imgfit.render(theme_dir(name), mi, idx, info["w"], info["h"], mode)


def _fits(name):
    return imgfit.fits(theme_dir(name))


def nth_list(refresh=False):
    if refresh or NTH_CACHE["items"] is None:
        items = nth_import.scan(NTH_DIR) if os.path.isdir(NTH_DIR) else []
        for i, it in enumerate(items):
            it["id"] = i
        NTH_CACHE["items"] = items
    return NTH_CACHE["items"]


def nth_thumb(item):
    """PNG preview of an S40 theme: sidecar screenshot, else the theme's own thumbnail, else its wallpaper."""
    import zipfile
    from PIL import Image
    im = None
    if item.get("screenshot"):
        p = os.path.realpath(os.path.join(NTH_DIR, item["screenshot"]))
        if p.startswith(os.path.realpath(NTH_DIR) + os.sep):
            im = Image.open(p)
    if im is None:
        z = zipfile.ZipFile(os.path.join(NTH_DIR, item["path"]))
        info = nth_import.parse(os.path.join(NTH_DIR, item["path"]))
        for m in (info.get("thumbnail"), info.get("wallpaper")):
            if m and z.getinfo(m).file_size < nth_import.MAX_MEMBER:
                im = Image.open(io.BytesIO(z.read(m)))
                break
    if im is None:
        return None
    im.seek(0)
    im = im.convert("RGB")
    im.thumbnail((180, 240))
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def main():
    global DATA
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8235)
    a = ap.parse_args()
    DATA = Data()
    os.makedirs(THEMES, exist_ok=True)
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    except OSError as e:
        if e.errno in (48, 98):  # address in use (macOS / Linux)
            sys.exit(f"Port {a.port} is already in use. Theme Studio may already be running: open "
                     f"http://127.0.0.1:{a.port}/ or start another copy with --port {a.port + 1}")
        raise
    print(f"Theme Studio: http://127.0.0.1:{a.port}/  (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
