"""Renders the PNG images that platforms need instead of SVG (runs during the Docker build).

  app/static/og-image.png          1200x630  link preview (Signal, Mastodon, X, Facebook ...)
  app/static/apple-touch-icon.png   180x180  icon on the iPhone home screen
  app/static/logo/app-icon-512.png  512x512  profile picture for Mastodon, Bluesky, Signal

The sources are the SVG files in the repo; the PNGs are not checked in. Needs Playwright with Chromium
and the fonts from app/static/vendor/fonts (make assets, or the assets stage in the Dockerfile).
    python scripts/render_images.py
"""
import base64
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
FONTS = STATIC / "vendor" / "fonts"


def _font(name: str) -> str:
    # embedded as a data: URI: pages from set_content() may not load file:// fonts
    return "data:font/woff2;base64," + base64.b64encode((FONTS / name).read_bytes()).decode()


def font_css() -> str:
    return f"""
@font-face {{ font-family: "Archivo"; font-weight: 100 900; font-stretch: 62% 125%;
  src: url("{_font('archivo-latin-wdth-normal.woff2')}") format("woff2"); }}
@font-face {{ font-family: "Literata"; font-weight: 400; src: url("{_font('literata-latin-400-normal.woff2')}") format("woff2"); }}
@font-face {{ font-family: "Literata"; font-weight: 600; src: url("{_font('literata-latin-600-normal.woff2')}") format("woff2"); }}
html, body {{ margin: 0; padding: 0; background: transparent; }}
svg {{ display: block; width: 100%; height: 100%; }}
"""


def svg(name: str) -> str:
    text = (STATIC / name).read_text(encoding="utf-8")
    return text[text.index("<svg"):]


def jobs():
    icon = svg("logo/app-icon.svg")
    return [
        ("og-image.png", svg("og-image.svg"), 1200, 630),
        ("apple-touch-icon.png", icon.replace('rx="28"', 'rx="0"'), 180, 180),   # iOS rounds the corners itself
        ("logo/app-icon-512.png", icon, 512, 512),
    ]


def main() -> int:
    need = ("archivo-latin-wdth-normal.woff2", "literata-latin-400-normal.woff2", "literata-latin-600-normal.woff2")
    missing = [f for f in need if not (FONTS / f).exists()]
    if missing:
        print(f"Fonts missing in {FONTS}: {', '.join(missing)} -> run 'make assets' first", file=sys.stderr)
        return 1
    css = font_css()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for out, markup, w, h in jobs():
            page = browser.new_page(viewport={"width": w, "height": h})
            page.set_content(f"<!doctype html><html><head><style>{css}</style></head><body>{markup}</body></html>")
            page.evaluate("document.fonts.ready")
            if "<text" in markup and not page.evaluate("document.fonts.check('640 40px Archivo')"):
                print(f"{out}: font Archivo not loaded", file=sys.stderr)
                return 1
            page.screenshot(path=str(STATIC / out), omit_background=True)
            page.close()
            print(f"{out}: {w}x{h}")
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
