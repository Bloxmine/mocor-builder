#!/usr/bin/env python3
"""Make themes/sdk-apps: the main-menu icon and label of the App manager's menu slot.

The App manager is reached through the Air Strike row of the main-menu table (menu_id 0x1c), whose
handler the SDK patch points at 0x88c00001. That row's icon and label are resources in MMIRes, which
is not signed, so a theme can replace them:
  module 0 image 1215  76x76    grid icon (transparent background, like the stock grid icons)
  module 0 image 1246  160x160  one-big-icon style (opaque black background, like the stock ones)
  module 0 string 4537          "Air Strike" in all 12 languages -> "Apps"
(ids from tools/mmi_menu.py: row menu_id 0x1c, text (0, 4537), icon (0, 1215), big icon2 (0, 1246))

Build it on top of whatever theme is on the phone (later --theme folders win):
  python3 -I tools/build_mmires.py dump/nand_raw.bin OUT --theme themes/MY_THEME --theme themes/sdk-apps
Without another theme, only these three resources differ from stock.

usage: python3 -I sdk/menu/make_theme.py [--label Apps] [--color ff9f0a]
"""
import argparse, json, os
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "themes", "sdk-apps")
SS = 8                      # supersampling factor
LANGS = 12                  # English French Spanish Italian Turkish German Danish Dutch Finnish Icelandic Norwegian Swedish


def glyph(size, box, color, bg):
    """2x2 tiles: three filled, the fourth a plus sign (apps + install). box = (x0, y0, x1, y1) of the content."""
    big = size * SS
    im = Image.new("RGBA", (big, big), bg)
    d = ImageDraw.Draw(im)
    x0, y0, x1, y1 = (v * SS for v in box)
    w = x1 - x0
    gap = w * 0.12
    t = (w - gap) / 2
    r = t * 0.24
    cells = [(x0, y0), (x0 + t + gap, y0), (x0, y0 + t + gap)]
    for cx, cy in cells:
        d.rounded_rectangle((cx, cy, cx + t, cy + t), radius=r, fill=color)
    px, py = x0 + t + gap, y0 + t + gap
    bar = t * 0.24
    mid_x, mid_y = px + t / 2, py + t / 2
    d.rounded_rectangle((px + t * 0.08, mid_y - bar / 2, px + t * 0.92, mid_y + bar / 2), radius=bar / 2, fill=color)
    d.rounded_rectangle((mid_x - bar / 2, py + t * 0.08, mid_x + bar / 2, py + t * 0.92), radius=bar / 2, fill=color)
    return im.resize((size, size), Image.LANCZOS)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--label", default="Apps")
    ap.add_argument("--color", default="ff9f0a", help="RRGGBB")
    a = ap.parse_args()
    v = int(a.color, 16)
    color = (v >> 16 & 255, v >> 8 & 255, v & 255, 255)

    img = os.path.join(OUT, "module_00", "images")
    os.makedirs(img, exist_ok=True)
    # Stock grid icons draw in about 15..61 of 76; the big ones in 15..145 of 160 on black.
    glyph(76, (16, 16, 60, 60), color, (0, 0, 0, 0)).save(os.path.join(img, "1215_76x76.png"))
    glyph(160, (20, 20, 140, 140), color, (0, 0, 0, 255)).save(os.path.join(img, "1246_160x160.png"))
    with open(os.path.join(OUT, "texts.json"), "w") as f:
        json.dump({"0:4537": {str(l): a.label for l in range(LANGS)}}, f, ensure_ascii=False, indent=1)
    print(f"wrote {OUT}: icons 1215 (76x76), 1246 (160x160), label '{a.label}'")


if __name__ == "__main__":
    main()
