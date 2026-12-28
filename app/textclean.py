"""Clean up feed texts with embedded HTML (e.g. feeds of state parliaments: <br />, <a href=...>PDF</a>) for display and evaluation.

Display only: stored texts (and with them dedupe hashes) stay unchanged.
"""
import re
from html import unescape

_BR = re.compile(r"<\s*br\s*/?\s*>|</\s*(p|div|li|tr)\s*>", re.I)
_A = re.compile(r"<a\b[^>]*?href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a\s*>", re.I | re.S)
_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"[ \t ]+")
_NL = re.compile(r"\s*\n\s*(\n\s*)*")


def has_html(s: str | None) -> bool:
    return bool(s) and ("<" in s and ">" in s)


def html_to_text(s: str | None) -> str:
    """Strip tags, <br> -> line break, resolve entities. Plain text stays unchanged."""
    if not s:
        return ""
    if not has_html(s) and "&" not in s:
        return s
    t = _BR.sub("\n", s)
    t = _A.sub(lambda m: m.group(2), t)          # keep the link text, the target is in links()
    t = _TAG.sub("", t)
    t = unescape(t)
    t = _SPACE.sub(" ", t)
    t = _NL.sub("\n", t)
    return t.strip()


def links(s: str | None) -> list:
    """[(text, URL)] of the http(s) links in the raw text (only for displaying them as real links)."""
    out = []
    for href, label in _A.findall(s or ""):
        href = unescape(href).strip()
        if href.startswith(("http://", "https://")):
            out.append((html_to_text(label) or "Link", href))
    return out


def safe_headline(h: str | None) -> str:
    """ts_headline output: only the <b> highlighting stays, everything else (including foreign HTML from feeds) is made harmless."""
    from markupsafe import Markup, escape
    t = (h or "").replace("<b>", "\ue000").replace("</b>", "\ue001")
    t = html_to_text(t)
    t = str(escape(t)).replace("\ue000", "<b>").replace("\ue001", "</b>")
    # Everything is escaped above, only our own <b> markers are put back.
    return Markup(t)  # nosemgrep: explicit-unescape-with-markup


# ── Safe output of foreign content ──────────────────────────────────────────

_MD_TAGS = {"p", "br", "strong", "em", "b", "i", "ul", "ol", "li", "h2", "h3", "h4", "blockquote", "code", "pre",
            "a", "hr"}


def safe_markdown(text: str | None):
    """Markdown (e.g. from an AI summary) -> HTML in which only harmless tags and http(s) links
    remain. Model texts can contain any HTML through prompt injection from the posts
    observed; so they are never output unfiltered."""
    import markdown as _md
    import nh3
    from markupsafe import Markup
    html = _md.markdown(text or "")
    clean = nh3.clean(html, tags=_MD_TAGS, attributes={"a": {"href", "title"}},
                      url_schemes={"http", "https"}, link_rel="noopener noreferrer nofollow")
    return Markup(clean)  # nosemgrep: explicit-unescape-with-markup


def safe_href(url) -> str:
    """Only output http(s) links and links within the site; everything else (javascript:, data: ...) becomes '#'."""
    u = (url or "").strip() if isinstance(url, str) else ""
    low = u.lower()
    if low.startswith(("https://", "http://")) or (u.startswith("/") and not u.startswith("//")) or u.startswith("#"):
        return u
    return "#"
