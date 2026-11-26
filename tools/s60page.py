#!/usr/bin/env python3
"""Shared Symbian S60-style page frame for the generated HTML pages (gallery, discoveries).

install_assets(out_dir) copies the stylesheet and the FatCow icons into out_dir/assets/, so pages work
when opened as files, through Theme Studio, or inside a build preview.
page(...) returns a complete HTML document with S60 status pane, tab pane, content and softkey bar.
Icons: FatCow Farm-Fresh (CC BY 3.0, fatcow.com). Font: Nokia Sans if installed locally (not bundled).
"""
import html, os, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
ICON_SRC = os.path.join(HERE, "webapp", "static", "vendor", "fatcow")

CSS = r"""
@font-face { font-family: "Nokia UI"; src: local("Nokia Sans S60"), local("NokiaSansS60"), local("Nokia Sans"),
  local("NokiaSans"), local("Nokia Sans Wide"), local("Nokia Pure Text"), local("NokiaPureText"); }
:root { --font: "Nokia UI", "Nokia Sans S60", "Nokia Sans", "Nokia Pure Text", Tahoma, Verdana, "DejaVu Sans", sans-serif;
  --ink:#102038; --muted:#50627c; --panel:#f7faff; --panel-2:#e7eef9; --line:#9fb6d6; --line-soft:#c9d7ea;
  --hl-top:#d5ecff; --hl-mid:#8cc4f7; --hl-bot:#4d9ae6; --hl-border:#2a6fc2; --warn:#a65a00; color-scheme: light; }
* { box-sizing: border-box; }
html { scroll-behavior: smooth; scroll-padding-top: 110px; }
body { margin: 0; font: 14px/1.45 var(--font); color: var(--ink); padding-bottom: 56px;
  background: radial-gradient(ellipse at 20% -10%, #6fb0ff 0%, rgba(111,176,255,0) 55%),
              radial-gradient(ellipse at 110% 110%, #3a7be0 0%, rgba(58,123,224,0) 50%),
              linear-gradient(160deg, #1b4f9e 0%, #0b2c66 55%, #061a3f 100%) fixed; }
img { vertical-align: middle; }
a { color: #0d3f91; }
a:focus-visible, button:focus-visible { outline: 2px solid #ffb400; outline-offset: 1px; }
h1, h2, h3 { margin: 0; }
.top { position: sticky; top: 0; z-index: 10; }
.status-pane { display: grid; grid-template-columns: auto auto 1fr auto auto; align-items: center; gap: 14px; padding: 8px 16px;
  color: #fff; border-bottom: 1px solid #04122d; box-shadow: 0 2px 6px rgba(0,0,0,.35);
  background: linear-gradient(to bottom, rgba(255,255,255,.30) 0%, rgba(255,255,255,.10) 48%, rgba(255,255,255,0) 50%),
              linear-gradient(to bottom, #3a78d8, #123e86 55%, #0a2557); }
.sp-title h1 { font-size: 18px; text-shadow: 0 1px 1px rgba(0,0,0,.45); }
.sp-title p { margin: 0; font-size: 12px; opacity: .85; }
.sp-appicon { filter: drop-shadow(0 1px 2px rgba(0,0,0,.4)); }
.sp-clock { font-weight: 700; font-size: 16px; text-shadow: 0 1px 1px rgba(0,0,0,.5); }
.bars { display: flex; flex-direction: column; gap: 2px; width: 22px; }
.bars i { display: block; height: 3px; border-radius: 1px; background: #7fe36b; box-shadow: 0 0 2px rgba(127,227,107,.7); }
.bars.l { align-items: flex-start; } .bars.r { align-items: flex-end; }
.bars i:nth-child(1){width:22px}.bars i:nth-child(2){width:19px}.bars i:nth-child(3){width:16px}.bars i:nth-child(4){width:13px}
.bars i:nth-child(5){width:10px}.bars i:nth-child(6){width:7px}.bars i:nth-child(7){width:4px}
.nav-pane { display: flex; flex-wrap: wrap; gap: 3px; padding: 6px 16px 0; border-bottom: 1px solid #071c44; background: linear-gradient(#0d2f6b, #0a2556); }
.tab { display: inline-flex; align-items: center; gap: 7px; padding: 6px 14px 7px; border: 1px solid #305f9f; border-bottom: none;
  border-radius: 9px 9px 0 0; color: #d9e7ff; text-decoration: none; white-space: nowrap;
  background: linear-gradient(to bottom, rgba(255,255,255,.18) 0%, rgba(255,255,255,.04) 50%, rgba(255,255,255,0) 51%), linear-gradient(#24539c, #173f7e); }
.tab:hover { color: #fff; border-color: #5d8fd6; }
.tab.active { color: var(--ink); font-weight: 700; border-color: #8fb3e6; background: linear-gradient(to bottom, #fff 0%, #eef5ff 50%, #dce9fb 51%, var(--panel) 100%); }
.wrap { max-width: 1240px; margin: 0 auto; padding: 14px 14px 30px; }
.panel { background: linear-gradient(to bottom, var(--panel), var(--panel-2)); border: 1px solid var(--line); border-radius: 10px;
  box-shadow: 0 4px 14px rgba(0,0,0,.3), inset 0 1px 0 #fff; margin: 0 0 14px; overflow: hidden; }
.panel-head { display: flex; align-items: center; gap: 9px; padding: 8px 14px; font-weight: 700; color: #fff; text-shadow: 0 1px 1px rgba(0,0,0,.4);
  background: linear-gradient(to bottom, rgba(255,255,255,.3) 0%, rgba(255,255,255,.08) 50%, rgba(255,255,255,0) 51%), linear-gradient(#3b7bd9, #1a4b9a); }
.panel-head h2 { font-size: 16px; } .panel-head .hint { font-weight: 400; opacity: .9; font-size: 12px; margin-left: 4px; }
.panel-head .right { margin-left: auto; font-weight: 400; font-size: 12px; opacity: .9; }
.panel-body { padding: 14px 16px; }
.lead { color: var(--muted); max-width: 80ch; margin: 0 0 10px; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 12px; }
.card { background: linear-gradient(#ffffff, #f0f5fc); border: 1px solid var(--line); border-radius: 9px; padding: 12px 14px;
  box-shadow: 0 1px 3px rgba(0,0,0,.1); }
.card:hover { border-color: var(--hl-border); box-shadow: 0 0 0 2px rgba(77,154,230,.3); }
.card header { display: flex; gap: 10px; align-items: center; margin-bottom: 6px; }
.card h3 { font-size: 15px; color: #0d2f66; } .card p { margin: 6px 0; } .card p.more { color: var(--muted); font-size: 13px; }
.tag { font-size: 12px; color: var(--muted); }
.badge { display: inline-block; font-size: 10.5px; font-weight: 700; letter-spacing: .03em; text-transform: uppercase; padding: 1px 8px;
  border-radius: 999px; color: #fff; margin-right: 6px; background: linear-gradient(#5aa0ff, #1f62c8); box-shadow: 0 1px 2px rgba(0,0,0,.25); }
.badge.warn { background: linear-gradient(#ffc25c, #c77700); }
.chips { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 8px; }
.chip { border: 1px solid #b7c9e3; border-radius: 6px; padding: 1px 8px; font-size: 12.5px; background: linear-gradient(#ffffff, #e6eef9); }
.stats { display: flex; flex-wrap: wrap; gap: 10px; }
.stat { display: flex; gap: 10px; align-items: center; border: 1px solid var(--line); border-radius: 9px; padding: 8px 14px; min-width: 150px;
  background: linear-gradient(to bottom, #ffffff 0%, #eef4fd 49%, #d6e4f7 51%, #e8f0fb 100%); box-shadow: 0 1px 2px rgba(0,0,0,.12), inset 0 1px 0 #fff; }
.stat b { display: block; font-size: 20px; color: #0d2f66; } .stat span { color: var(--muted); font-size: 12px; }
.codes { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 6px; margin-top: 10px; }
.code { font: 13px ui-monospace, SFMono-Regular, Menlo, monospace; border: 1px solid #b7c9e3; border-radius: 7px; padding: 5px 9px;
  display: flex; justify-content: space-between; gap: 8px; background: linear-gradient(#ffffff, #e9f0fa); }
.code:hover { border-color: var(--hl-border); background: linear-gradient(var(--hl-top), var(--hl-mid)); }
.code span { font-family: var(--font); color: var(--muted); font-size: 12px; text-align: right; }
.notice { display: flex; gap: 10px; align-items: flex-start; border: 1px solid #e0b15c; background: linear-gradient(#fff8e6, #ffefc7);
  padding: 10px 14px; border-radius: 8px; margin: 0 0 12px; }
ul.plain { margin: 6px 0; padding-left: 18px; } ul.plain li { margin: 3px 0; }
code { font: 12.5px ui-monospace, SFMono-Regular, Menlo, monospace; background: #e3ecf8; border: 1px solid #c9d7ea; padding: 0 4px; border-radius: 4px; word-break: break-all; }
.muted { color: var(--muted); } .small { font-size: 12px; }
.sprites { display: flex; flex-wrap: wrap; gap: 6px; align-items: flex-end; margin: 10px 0 4px; padding: 10px; border-radius: 8px;
  border: 1px solid #b7c6db; background: repeating-conic-gradient(#a9acb3 0 25%, #c4c6cc 0 50%) 0 0/12px 12px; }
.sp { image-rendering: pixelated; height: auto; }
.ic { border-radius: 12px; flex: none; }
/* gallery tiles */
.tiles { display: flex; flex-wrap: wrap; gap: 8px; }
figure.tile { margin: 0; padding: 6px; min-width: 76px; text-align: center; border: 1px solid var(--line); border-radius: 8px;
  background: linear-gradient(#ffffff, #edf3fb); box-shadow: 0 1px 2px rgba(0,0,0,.1); }
figure.tile:hover { border-color: var(--hl-border); box-shadow: 0 0 0 2px rgba(77,154,230,.35); }
figure.tile img { image-rendering: pixelated; background: repeating-conic-gradient(#a9acb3 0 25%, #c4c6cc 0 50%) 0 0/12px 12px; border-radius: 3px; }
figure.tile figcaption { font-size: 11px; color: var(--muted); margin-top: 4px; line-height: 1.25; }
figure.tile figcaption b { color: var(--ink); }
figure.tile .raw { width: 48px; height: 48px; display: flex; align-items: center; justify-content: center; margin: auto; font-size: 10px;
  color: #333; border-radius: 4px; background: repeating-conic-gradient(#a9acb3 0 25%, #c4c6cc 0 50%) 0 0/12px 12px; }
figure.tile audio { width: 230px; }
.specimen { max-width: 100%; border: 1px solid var(--line); border-radius: 8px; background: #fff; }
/* softkeys */
.cba { position: fixed; left: 0; right: 0; bottom: 0; z-index: 10; display: grid; grid-template-columns: 1fr auto 1fr; align-items: center;
  padding: 4px 16px; border-top: 1px solid #000;
  background: linear-gradient(to bottom, rgba(255,255,255,.22) 0%, rgba(255,255,255,.05) 50%, rgba(255,255,255,0) 51%), linear-gradient(#3a3f49, #0c0d10); }
.sk { color: #fff; font-weight: 700; font-size: 16px; padding: 6px 10px; text-decoration: none; text-shadow: 0 1px 1px #000; border-radius: 6px;
  background: none; border: 0; cursor: pointer; font-family: var(--font); justify-self: start; }
.sk.r { justify-self: end; } .sk:hover { background: rgba(255,255,255,.12); }
footer.credit { color: #c9d8f0; font-size: 12px; text-align: center; padding: 8px; }
footer.credit a { color: #fff; }
"""

TAB_JS = """<script>
// highlight the tab of the section in view (S60 tab pane)
const tabs=[...document.querySelectorAll('.nav-pane a.tab[href^="#"]')];
const obs=new IntersectionObserver(es=>{es.forEach(e=>{if(e.isIntersecting){tabs.forEach(t=>t.classList.toggle('active',t.getAttribute('href')==='#'+e.target.id));}})},{rootMargin:'-120px 0px -70% 0px'});
tabs.forEach(t=>{const s=document.querySelector(t.getAttribute('href'));if(s)obs.observe(s);});
const c=document.getElementById('sp-clock');const tick=()=>{c.textContent=new Date().toTimeString().slice(0,5)};tick();setInterval(tick,15000);
</script>"""


def install_assets(out_dir, icons=None):
    """Copy stylesheet + icons to out_dir/assets/."""
    a = os.path.join(out_dir, "assets")
    for size in ("16", "32"):
        os.makedirs(os.path.join(a, "icons", size), exist_ok=True)
        src = os.path.join(ICON_SRC, size)
        if os.path.isdir(src):
            for f in os.listdir(src):
                if f.endswith(".png") and (icons is None or f[:-4] in icons):
                    shutil.copyfile(os.path.join(src, f), os.path.join(a, "icons", size, f))
    lic = os.path.join(ICON_SRC, "readme-fatcow.txt")
    if os.path.exists(lic):
        shutil.copyfile(lic, os.path.join(a, "icons", "readme-fatcow.txt"))
    with open(os.path.join(a, "s60.css"), "w") as f:
        f.write(CSS)


def icon(name, size=16, cls=""):
    return (f'<img src="assets/icons/{size}/{html.escape(name)}.png" width="{size}" height="{size}" alt=""'
            + (f' class="{cls}"' if cls else "") + ">")


def page(title, subtitle, app_icon, body, tabs=(), left=("Top", "#top"), right=("Back", "javascript:history.back()")):
    """tabs: [(href, label, icon_name)]; left/right: softkey (label, href)."""
    E = html.escape
    tab_html = "".join(f'<a class="tab" href="{E(h)}">{icon(ic)}{E(l)}</a>' for h, l, ic in tabs)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{E(title)}</title>
<link rel="icon" href="assets/icons/32/{E(app_icon)}.png"><link rel="stylesheet" href="assets/s60.css"></head>
<body id="top"><div class="top">
<header class="status-pane"><div class="bars l" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i><i></i></div>
{icon(app_icon, 32, "sp-appicon")}<div class="sp-title"><h1>{E(title)}</h1><p>{E(subtitle)}</p></div>
<span class="sp-clock" id="sp-clock">00:00</span><div class="bars r" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i><i></i></div></header>
{f'<nav class="nav-pane" aria-label="Sections">{tab_html}</nav>' if tabs else ''}</div>
<div class="wrap">{body}
<footer class="credit">Icons: FatCow Farm-Fresh, <a href="https://www.fatcow.com/free-icons">fatcow.com</a> (CC BY 3.0)</footer></div>
<nav class="cba"><a class="sk" href="{E(left[1])}">{E(left[0])}</a><span>{icon("phone_vintage")}</span><a class="sk r" href="{E(right[1])}">{E(right[0])}</a></nav>
{TAB_JS}</body></html>"""
