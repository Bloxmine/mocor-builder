#!/usr/bin/env python3
"""Copy menu icons a theme put on the legacy 48x48 slots (IMAGE_MAINMENU_ICON_MESSAGE etc., which the
phone doesn't show) onto the real main-menu icons: 76x76 grid icon + 160x160 big icon.
Non-destructive: the legacy files stay, and real slots the theme already customised are left alone.

usage: python3 -I tools/migrate_menu_icons.py themes/NAME [themes/NAME ...]
"""
import os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import imgfit  # noqa: E402
from nth_import import APP_ICONS  # noqa: E402

LEGACY = {  # legacy common-module index -> app on the real menu
    216: "Messages", 217: "Contacts", 213: "Call logs", 198: "Camera", 207: "Gallery", 219: "Music",
    193: "Radio", 220: "Settings", 214: "Files", 196: "Calendar", 203: "Alarm", 195: "Calculator",
    194: "Internet", 208: "Recorder", 211: "Videos", 221: "Extras",
}


def migrate(theme):
    from PIL import Image
    imgs = os.path.join(theme, "module_00", "images")
    orig = os.path.join(theme, "originals", "module_00")
    have = {int(f[:4]) for f in os.listdir(imgs)} if os.path.isdir(imgs) else set()
    done = []
    for idx, app in LEGACY.items():
        if idx not in have:
            continue
        src = next((os.path.join(orig, f) for f in (os.listdir(orig) if os.path.isdir(orig) else [])
                    if re.match(rf"{idx:04d}\.", f)), None)
        src = src or next(os.path.join(imgs, f) for f in os.listdir(imgs) if f.startswith(f"{idx:04d}_"))
        for target, size in zip(APP_ICONS[app], (76, 160)):
            if target in have:
                continue
            imgfit.set_image(theme, 0, target, size, size, Image.open(src).convert("RGBA"), "fit")
        done.append(app)
    return done


if __name__ == "__main__":
    for t in sys.argv[1:]:
        print(f"{t}: {', '.join(migrate(t)) or 'nothing to migrate'}")
