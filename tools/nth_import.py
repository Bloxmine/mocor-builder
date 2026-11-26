#!/usr/bin/env python3
"""Import Nokia Series 40 themes (.nth) into a Nokia 235 4G theme folder.

usage:
  python3 -I tools/nth_import.py --list [NTH_DIR]
  python3 -I tools/nth_import.py THEME.nth THEME_NAME [--parts icons,wallpaper,highlight,statusbar,tones]

An .nth is a zip with either
  theme_descriptor.xml  (Nokia THEME 2.0 DTD: <menu_item item_id grid_view_icon list_view_icon>,
                         <wallpaper main_display_graphics>, <highlight grid>, <background idle_status_area_bg>,
                         <tones ringtone msg_alert>)
  theme.xml             (XML 3.0: <wallpaper><image display="main" source>, <grid-menu><selected><background source>,
                         <status-area><background source>)
Only the files named by the descriptor are read, in memory, with a size cap; images are re-encoded via Pillow.
"""
import argparse, collections, csv, io, json, os, re, shutil, subprocess, sys, tempfile, zipfile
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import imgfit  # noqa: E402

MAX_MEMBER = 12 << 20
PARTS = ("icons", "wallpaper", "highlight", "statusbar", "tones")

# Real main-menu icons of the 235 4G (from the MMI app table, see tools/mmi_menu.py):
# app label -> (76x76 grid icon, 160x160 big icon), common module (0) image indexes.
# (The IMAGE_MAINMENU_ICON_MESSAGE-style 48x48 images in the cscs list are a legacy set the phone doesn't show.)
APP_ICONS = {
    "Call logs": (1188, 1219), "Contacts": (1189, 1220), "Gallery": (1190, 1221), "Internet": (1191, 1222),
    "Messages": (1192, 1223), "Camera": (1193, 1224), "Radio": (1195, 1226), "Alarm": (1196, 1227),
    "Music": (1197, 1228), "Settings": (1199, 1230), "Files": (1200, 1231), "Extras": (1201, 1232),
    "Videos": (1205, 1236), "Calendar": (1253, 1254), "Calculator": (1255, 1256), "Recorder": (1257, 1258),
    "Torch": (1251, 1252), "Snake": (1216, 1247), "Racing Attack": (1211, 1242), "Doodle Jump": (1212, 1243),
    "Crossy Road": (1213, 1244), "Ninja Up": (1214, 1245), "Air Strike": (1215, 1246),
    "Arrow Master": (1217, 1248), "Blackjack": (1218, 1249), "Football cup": (1198, 1229),
}
# S40 menu item_id -> 235 app. S40's menu is organised differently: "Media" is the camera/video/radio hub
# (its icon is usually a camera), "Gallery" is the media file browser, "Applications" holds games and apps,
# "Organiser" holds alarm and calendar.
ICON_MAP = {
    "messages": "APP:Messages", "ams_messages": "APP:Messages", "contacts": "APP:Contacts",
    "callregister": "APP:Call logs", "gallery": "APP:Gallery", "media": "APP:Camera", "camera": "APP:Camera",
    "settings": "APP:Settings", "organizer": "APP:Alarm", "applications": "APP:Extras", "extras": "APP:Extras",
    "services": "APP:Internet", "goto": "APP:Internet", "web": "APP:Internet", "radio": "APP:Radio",
    "music": "APP:Music", "musicplayer": "APP:Music", "calendar": "APP:Calendar", "alarm": "APP:Alarm",
}
# targets an S40 icon can go to (name -> label)
MENU_TARGETS = [(f"APP:{k}", k) for k in APP_ICONS]


def default_mapping(icon_ids):
    """item_id -> target name, resolving collisions (camera vs media, applications vs extras)."""
    m = {i: ICON_MAP[i] for i in icon_ids if i in ICON_MAP}
    if "camera" in m and "media" in m:
        m["media"] = "APP:Videos"
    if "extras" in m and "applications" in m:
        m["extras"] = "APP:Calculator"
    if "organizer" in m and "alarm" in m:
        m["organizer"] = "APP:Calendar"
    if "messages" in m and "ams_messages" in m:
        m.pop("ams_messages")
    if "services" in m and "goto" in m:
        m.pop("goto")
    return m


def icon_plan(path):
    """[(item_id, best member or None, default target or "")] for the mapping dialog."""
    info = parse(path)
    z = zipfile.ZipFile(path)
    use = collections.Counter(m for c in info["icons"].values() for m in set(c))
    dm = default_mapping(info["icons"])
    out = []
    for iid, cands in sorted(info["icons"].items()):
        good = next((m for m in cands if use[m] < 3 and _visible(z, m)), None)
        out.append((iid, good, dm.get(iid, "") if good else ""))
    return out
WALLPAPER = (39, 0)  # default wallpaper slot (module 39, image 0)
TARGETS = {"highlight": "IMAGE_MAINMENU_ICON_SELECT", "statusbar": "IMAGE_STATUS_BAR"}
IMG_EXT = (".png", ".jpg", ".jpeg", ".gif", ".bmp")


def _images_index(extract_dir):
    names, sizes = {}, {}
    with open(os.path.join(extract_dir, "resources", "INDEX.csv")) as f:
        for r in csv.DictReader(f):
            k = (int(r["module"]), int(r["index"]))
            sizes[k] = (int(r["width"]), int(r["height"]))
            if r.get("name"):
                names.setdefault(r["name"], k)
    return names, sizes


def _member(z, name):
    """Find a zip member case-insensitively (themes are sloppy with case and folders)."""
    if not name:
        return None
    name = name.strip().replace("\\", "/")
    low = {i.filename.lower(): i for i in z.infolist()}
    i = low.get(name.lower()) or next((v for k, v in low.items() if k.endswith("/" + name.lower())), None)
    if i and i.file_size <= MAX_MEMBER:
        return i
    return None


def _xml(z):
    for n in z.namelist():
        if n.lower().endswith(("theme_descriptor.xml", "theme.xml")) and z.getinfo(n).file_size < 1 << 20:
            raw = z.read(n)
            txt = raw.decode("utf-8-sig", "replace")
            txt = re.sub(r"<!DOCTYPE[^>]*>", "", txt)          # no external DTD fetching
            txt = re.sub(r"&(?!(amp|lt|gt|quot|apos|#\d+|#[xX][0-9a-fA-F]+);)", "&amp;", txt)
            return n.lower().endswith("theme.xml"), ET.fromstring(txt.strip())
    raise ValueError("no theme descriptor in this .nth")


def parse(path):
    """Return what the theme offers: {name, format, icons{item_id: member}, wallpaper, highlight, statusbar, tones{}}."""
    z = zipfile.ZipFile(path)
    v3, root = _xml(z)
    out = dict(name=root.get("name") or os.path.splitext(os.path.basename(path))[0], format="3.0" if v3 else "2.0",
               icons={}, wallpaper=None, highlight=None, statusbar=None, tones={}, thumbnail=None)

    def img(n):
        i = _member(z, n)
        return i.filename if i and i.filename.lower().endswith(IMG_EXT) else None

    if v3:
        for w in root.iter("wallpaper"):
            for im in w.iter("image"):
                if im.get("display", "main") == "main":
                    out["wallpaper"] = out["wallpaper"] or img(im.get("source"))
        for g in root.iter("grid-menu"):
            for sel in g.iter("selected"):
                for b in sel.iter("background"):
                    out["highlight"] = out["highlight"] or img(b.get("source"))
        for sa in root.iter("status-area"):
            for b in sa.iter("background"):
                out["statusbar"] = out["statusbar"] or img(b.get("source"))
    else:
        for e in root:
            tag = e.tag.lower()
            if tag == "menu_item":
                iid = (e.get("item_id") or "").strip()
                cands = [img(e.get(a)) for a in ("grid_view_icon", "animating_grid", "list_view_icon")]
                cands = list(dict.fromkeys(c for c in cands if c))
                if iid and cands:
                    out["icons"][iid] = cands
            elif tag == "wallpaper":
                out["wallpaper"] = img(e.get("main_display_graphics") or e.get("src"))
            elif tag == "highlight":
                out["highlight"] = img(e.get("grid"))
            elif tag == "background":
                out["statusbar"] = img(e.get("idle_status_area_bg"))
            elif tag == "tones":
                for k in ("ringtone", "msg_alert"):
                    i = _member(z, e.get(k))
                    if i and i.filename.lower().rsplit(".", 1)[-1] in ("mp3", "mid", "midi", "wav", "aac", "amr", "m4a"):
                        out["tones"][k] = i.filename
    for n in ("large_thumbnail.png", "large_thumbnail.gif", "large_thumbnail.jpg", "small_thumbnail.gif"):
        if _member(z, n):
            out["thumbnail"] = _member(z, n).filename
            break
    return out


def summary(info):
    mapped = sorted({ICON_MAP[k] for k in info["icons"] if k in ICON_MAP})  # before placeholder filtering
    return dict(icons=len(mapped), wallpaper=bool(info["wallpaper"]), highlight=bool(info["highlight"]),
                statusbar=bool(info["statusbar"]), tones=sorted(info["tones"]))


def _open_image(z, member):
    from PIL import Image
    im = Image.open(io.BytesIO(z.read(member)))
    im.seek(0)          # first frame of animated GIFs
    im.load()
    return im.convert("RGBA")


def _visible(z, member, min_cover=0.08):
    """False for (nearly) fully transparent placeholder images."""
    try:
        a = _open_image(z, member).getchannel("A")
        hist = a.histogram()
        return sum(hist[24:]) / max(1, a.width * a.height) >= min_cover
    except Exception:
        return False


def _convert_tone(z, member, dest_base):
    """Keep MP3/MIDI/WAV; convert AAC/AMR/M4A to MP3 with ffmpeg. Returns the written file name."""
    ext = member.lower().rsplit(".", 1)[-1]
    data = z.read(member)
    if ext in ("mp3", "wav"):
        p = f"{dest_base}.{ext}"
        open(p, "wb").write(data)
        return p
    if ext in ("mid", "midi"):
        p = f"{dest_base}.mid"
        open(p, "wb").write(data)
        return p
    if not shutil.which("ffmpeg"):
        raise ValueError(f"{ext} tone needs ffmpeg to convert")
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "in." + ext)
        open(src, "wb").write(data)
        p = f"{dest_base}.mp3"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-t", "60", "-ac", "1", "-ar", "32000", "-b:a", "64k", p],
                       check=True)
    return p


def apply(path, theme_path, extract_dir, parts=PARTS, mapping=None):
    """mapping: optional {item_id: target name or "" (skip)} overriding the default icon mapping."""
    """Write the theme's assets into theme_path. Returns a list of report lines."""
    names, sizes = _images_index(extract_dir)
    info = parse(path)
    z = zipfile.ZipFile(path)
    os.makedirs(theme_path, exist_ok=True)
    rep = [f"S40 theme '{info['name']}' (format {info['format']}) from {os.path.basename(path)}"]

    def put(key, member, mode, label):
        mi, idx = key
        w, h = sizes[key]
        try:
            imgfit.set_image(theme_path, mi, idx, w, h, _open_image(z, member), mode)
            rep.append(f"  {label}: {member} -> module {mi} #{idx} ({w}x{h}, {mode})")
        except Exception as e:  # one broken file shouldn't stop the import
            rep.append(f"  {label}: skipped {member} ({e})")

    if "icons" in parts:
        done, blank = set(), []
        use = collections.Counter(m for c in info["icons"].values() for m in set(c))
        plan = default_mapping(info["icons"])
        if mapping is not None:
            plan = {k: v for k, v in mapping.items() if v and v in dict(MENU_TARGETS)}
        for iid, cands in sorted(info["icons"].items()):
            tgt = plan.get(iid)
            if not tgt or tgt in done or tgt[4:] not in APP_ICONS:
                continue
            good = next((m for m in cands if use[m] < 3 and _visible(z, m)), None)
            if good:
                done.add(tgt)
                small, big = APP_ICONS[tgt[4:]]
                put((0, small), good, "fit", f"icon {iid} -> {tgt[4:]}")
                put((0, big), good, "fit", f"icon {iid} -> {tgt[4:]} (big)")
            else:
                blank.append(iid)
        if blank:
            rep.append(f"  kept stock icon (theme only has transparent/placeholder images) for: {', '.join(blank)}")
        skipped = sorted(k for k in info["icons"] if k not in plan)
        if skipped:
            rep.append(f"  not imported (no 235 equivalent or skipped): {', '.join(skipped)}")
    if "wallpaper" in parts and info["wallpaper"]:
        put(WALLPAPER, info["wallpaper"], "fill", "wallpaper")
    if "highlight" in parts and info["highlight"] and TARGETS["highlight"] in names and _visible(z, info["highlight"]):
        put(names[TARGETS["highlight"]], info["highlight"], "fit", "menu highlight")
    if "statusbar" in parts and info["statusbar"] and TARGETS["statusbar"] in names and _visible(z, info["statusbar"]):
        put(names[TARGETS["statusbar"]], info["statusbar"], "stretch", "status bar")
    if "tones" in parts and info["tones"]:
        td = os.path.join(theme_path, "imported_tones")
        os.makedirs(td, exist_ok=True)
        for k, member in info["tones"].items():
            label = {"ringtone": "ringtone", "msg_alert": "message"}[k]
            for f in os.listdir(td):
                if f.startswith(label + "."):
                    os.remove(os.path.join(td, f))
            try:
                p = _convert_tone(z, member, os.path.join(td, label))
                rep.append(f"  tone {label}: {member} -> {os.path.relpath(p, theme_path)} (assign it to a slot under Sounds)")
            except Exception as e:
                rep.append(f"  tone {label}: skipped {member} ({e})")
    json.dump(dict(source=os.path.basename(path), name=info["name"], report=rep),
              open(os.path.join(theme_path, "imported_from.json"), "w"))
    return rep


def scan(nth_dir):
    """List all .nth files under nth_dir with what they contain (and a sidecar screenshot if any)."""
    out = []
    for root, _, files in os.walk(nth_dir):
        pics = {re.sub(r"[^a-z0-9]", "", os.path.splitext(f)[0].lower()): os.path.join(root, f)
                for f in files if f.lower().endswith((".png", ".jpg", ".jpeg", ".gif"))}
        for f in sorted(files):
            if not f.lower().endswith(".nth"):
                continue
            p = os.path.join(root, f)
            try:
                info = parse(p)
            except Exception as e:
                out.append(dict(path=os.path.relpath(p, nth_dir), file=f, error=str(e)))
                continue
            key = re.sub(r"[^a-z0-9]", "", os.path.splitext(f)[0].lower())
            side = pics.get(key) or next((v for k, v in pics.items() if k and (k.startswith(key[:8]) or key.startswith(k[:8]))), None)
            out.append(dict(path=os.path.relpath(p, nth_dir), file=f, name=info["name"], format=info["format"],
                            pack=os.path.relpath(root, nth_dir), contains=summary(info),
                            screenshot=os.path.relpath(side, nth_dir) if side else None, thumbnail=info["thumbnail"]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("nth", nargs="?")
    ap.add_argument("theme", nargs="?")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--parts", default=",".join(PARTS))
    ap.add_argument("--extract", default=os.path.join(ROOT, "extracted"))
    a = ap.parse_args()
    if a.list:
        for t in scan(a.nth or os.path.join(ROOT, "nth")):
            if "error" in t:
                print(f"!! {t['path']}: {t['error']}")
            else:
                c = t["contains"]
                print(f"{t['path']}: '{t['name']}' icons={c['icons']} wallpaper={c['wallpaper']} "
                      f"highlight={c['highlight']} statusbar={c['statusbar']} tones={','.join(c['tones']) or '-'}")
        return
    if not (a.nth and a.theme):
        ap.error("give THEME.nth and THEME_NAME, or --list")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", a.theme):
        ap.error("theme name: letters, digits, - and _")
    print("\n".join(apply(a.nth, os.path.join(ROOT, "themes", a.theme), a.extract, a.parts.split(","))))


if __name__ == "__main__":
    main()
