"""Relevance and region of a post.

A post is relevant if it concerns one of the conflicts watched (app/conflicts.py) or
contains one of the additional FILTER_KEYWORDS. Collectors that already filter by country
(ReliefWeb, DIP with a conflict match) set the region themselves; this then counts as the match "quelle".
"""
from typing import Optional

from app import conflicts
from app.config import get_settings


def _text(item) -> str:
    return item if isinstance(item, str) else (getattr(item, "text", None) or "")


def _explicit_region(item) -> Optional[str]:
    if isinstance(item, str):
        return None
    code = getattr(item, "bundesland", None)
    return code if conflicts.get(code) else None


def matched_keywords(item) -> list:
    """Matched terms as "code:term" or an additional keyword. Accepts a RawItem or a string."""
    text = _text(item)
    hits = []
    found = conflicts.detect_all_terms(text)
    for code, terms in found.items():
        hits.extend(f"{code.lower()}:{t}" for t in terms)
    explicit = _explicit_region(item)
    if explicit and explicit not in found:
        hits.append(f"{explicit.lower()}:quelle")
    low = text.lower()
    hits.extend(kw for kw in get_settings().filter_keyword_list if kw in low)
    return hits


def is_relevant(item) -> bool:
    """Checks relevance. Accepts a RawItem or a string."""
    return len(matched_keywords(item)) > 0


def region_of(item) -> Optional[str]:
    """Region (conflict code) of a post: set by the collector, otherwise detected from the text.
    Several conflicts or none -> None (overarching)."""
    explicit = None if isinstance(item, str) else getattr(item, "bundesland", None)
    if isinstance(explicit, str) and explicit:
        return explicit                 # set by the collector/channel: use it unchanged
    return conflicts.region_for(_text(item))
