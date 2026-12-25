"""Draw the images shown when a page is shared, and the browser tab icon.

Social sites do not show SVGs in link previews, so each post's SVG thumbnail is
converted to a 1200 x 630 PNG. Run this after a thumbnail changes and commit the result:

    python3 scripts/make_social_images.py

It needs Google Chrome and macOS's `sips`, so it is not part of `make reproduce`.
"""
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
IVORY, INK, BRASS = "#F4F0E7", "#18223C", "#A8834D"
MARK = (ROOT / "assets/marks/pjh_monogram.svg").as_uri()


def screenshot(body, width, height, out, background=IVORY):
    page = f"""<!DOCTYPE html><meta charset="utf-8"><style>
    @font-face {{ font-family: Cormorant; src: url("{(ROOT / 'assets/fonts/CormorantGaramond_400Regular.woff2').as_uri()}"); }}
    @font-face {{ font-family: Inter; src: url("{(ROOT / 'assets/fonts/Inter_400Regular.woff2').as_uri()}"); }}
    html, body {{ margin: 0; width: {width}px; height: {height}px; overflow: hidden; background: {background}; }}
    body {{ display: flex; align-items: center; justify-content: center; color: {INK}; }}
    </style>{body}"""
    with tempfile.TemporaryDirectory() as tmp:
        html = Path(tmp) / "page.html"
        html.write_text(page)
        subprocess.run([CHROME, "--headless=new", "--hide-scrollbars", "--default-background-color=00000000", "--force-device-scale-factor=1",
                        "--allow-file-access-from-files", f"--user-data-dir={tmp}/profile",
                        "--virtual-time-budget=2000", f"--window-size={width},{height}",
                        f"--screenshot={out}", html.as_uri()], check=True, capture_output=True, timeout=60)
    print("wrote", out.relative_to(ROOT))


# One preview per post whose page names a PNG that has an SVG of the same name beside it.
for page in sorted(ROOT.glob("investigations/*/index.qmd")):
    match = re.search(r"^image: (\S+)\.png$", page.read_text(), re.M)
    svg = page.parent / f"{match[1]}.svg" if match else None
    if svg and svg.exists():
        drawing = svg.read_text().replace("<svg ", '<svg height="630" ', 1)
        screenshot(drawing, 1200, 630, svg.with_suffix(".png"))

# The preview for pages without an image of their own.
screenshot(f"""<div style="display:flex;align-items:center;gap:70px">
<img src="{MARK}" style="height:300px">
<div style="border-left:2px solid {BRASS};padding-left:70px">
<div style="font:92px Cormorant;line-height:1.1">Paul J. Hamilton</div>
<div style="font:30px Inter;margin-top:22px">Research on innovation, R&amp;D and AI</div></div></div>""",
           1200, 630, ROOT / "assets/images/social-card.png")

# The tab icon is a simplified version of the circular seal, whose lettering is too fine to read
# at this size. Outside the circle it is transparent.
icon = ROOT / "assets/marks/favicon.png"
screenshot(f'''<svg width="540" height="540" viewBox="0 0 100 100">
<circle cx="50" cy="50" r="47.5" fill="{IVORY}" stroke="{INK}" stroke-width="5"/>
<image href="{MARK}" x="24.6" y="20" width="51.8" height="62"/></svg>''', 540, 540, icon, "transparent")
subprocess.run(["sips", "-z", "180", "180", str(icon)], check=True, capture_output=True)
