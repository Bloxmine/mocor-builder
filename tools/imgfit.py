#!/usr/bin/env python3
"""Shared image resizing + theme-folder writing (used by Theme Studio and the S40 .nth importer).

Theme folder layout:
  themes/<name>/module_NN/images/IIII_WxH.png   rendered image the build uses
  themes/<name>/originals/module_NN/IIII.png    original upload, kept for re-fitting
  themes/<name>/fit.json                        {"module:index": "fill" | "stretch" | "fit"}
"""
import json, os

FIT_MODES = ("fill", "stretch", "fit")


def resize(im, w, h, mode="fit", bg=None):
    """Resize a PIL image to exactly w x h.
    fill    = zoom in until the frame is covered, centre-crop (no bars)
    stretch = scale to w x h, ignoring the aspect ratio
    fit     = whole image, centred, with bars (bg colour; transparent if None)"""
    from PIL import Image
    im = im.convert("RGBA")
    if im.size == (w, h):
        return im
    iw, ih = im.size
    if mode == "stretch":
        return im.resize((w, h), Image.LANCZOS)
    if mode == "fill":
        s = max(w / iw, h / ih)
        nw, nh = max(w, round(iw * s)), max(h, round(ih * s))
        im = im.resize((nw, nh), Image.LANCZOS)
        x, y = (nw - w) // 2, (nh - h) // 2
        return im.crop((x, y, x + w, y + h))
    s = min(w / iw, h / ih)
    nw, nh = max(1, round(iw * s)), max(1, round(ih * s))
    im = im.resize((nw, nh), Image.LANCZOS)
    c = Image.new("RGBA", (w, h), bg or (0, 0, 0, 0))
    c.alpha_composite(im, ((w - nw) // 2, (h - nh) // 2))
    return c


def is_backdrop(w, h):
    """Wallpaper-sized images get black bars in 'fit' mode (the phone has nothing behind them)."""
    return w >= 200 and h >= 200


def fits(theme_path):
    p = os.path.join(theme_path, "fit.json")
    return json.load(open(p)) if os.path.exists(p) else {}


def save_original(theme_path, mi, idx, im):
    od = os.path.join(theme_path, "originals", f"module_{mi:02d}")
    os.makedirs(od, exist_ok=True)
    for f in os.listdir(od):
        if f.startswith(f"{idx:04d}."):
            os.remove(os.path.join(od, f))
    im.convert("RGBA").save(os.path.join(od, f"{idx:04d}.png"))


def render(theme_path, mi, idx, w, h, mode):
    """(Re)render the theme image from the kept original with the chosen resize mode."""
    from PIL import Image
    od = os.path.join(theme_path, "originals", f"module_{mi:02d}")
    src = os.path.join(od, f"{idx:04d}.png")
    if not os.path.exists(src):
        raise ValueError("no original kept for this image; upload it again")
    im = resize(Image.open(src), w, h, mode, (0, 0, 0, 255) if is_backdrop(w, h) else None)
    d = os.path.join(theme_path, f"module_{mi:02d}", "images")
    os.makedirs(d, exist_ok=True)
    for f in os.listdir(d):
        if f.startswith(f"{idx:04d}_"):
            os.remove(os.path.join(d, f))
    im.save(os.path.join(d, f"{idx:04d}_{w}x{h}.png"))
    fm = fits(theme_path)
    fm[f"{mi}:{idx}"] = mode
    json.dump(fm, open(os.path.join(theme_path, "fit.json"), "w"))


def set_image(theme_path, mi, idx, w, h, im, mode):
    """Store an original and render it into the theme."""
    save_original(theme_path, mi, idx, im)
    render(theme_path, mi, idx, w, h, mode)
