"""Relevanz und Region eines Beitrags.

Relevant ist ein Beitrag, wenn er einen der beobachteten Konflikte betrifft (app/conflicts.py) oder
einen der zusaetzlichen FILTER_KEYWORDS enthaelt. Collectors, die schon nach Land filtern
(ReliefWeb, DIP mit Konflikt-Treffer), setzen die Region selbst; das gilt dann als Treffer "quelle".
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
    """Gematchte Begriffe als "kuerzel:begriff" bzw. Zusatz-Keyword. Akzeptiert RawItem oder String."""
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
    """Prueft Relevanz. Akzeptiert RawItem oder String."""
    return len(matched_keywords(item)) > 0


def region_of(item) -> Optional[str]:
    """Region (Konflikt-Kuerzel) eines Beitrags: vom Collector gesetzt, sonst aus dem Text erkannt.
    Mehrere Konflikte oder keiner -> None (uebergreifend)."""
    explicit = None if isinstance(item, str) else getattr(item, "bundesland", None)
    if isinstance(explicit, str) and explicit:
        return explicit                 # vom Collector/Kanal gesetzt: unveraendert uebernehmen
    return conflicts.region_for(_text(item))
