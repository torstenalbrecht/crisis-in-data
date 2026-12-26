"""Beobachtete Konflikte: zentrale Definition fuer Collectors, Filter, Zusammenfassungen und Seiten.

Ein Konflikt hat ein Kuerzel (GAZA, SUDAN, COD, MMR, YEM, UKR). Dieses Kuerzel steht -- wie frueher das
Bundesland-Kuerzel -- in der Spalte ``bundesland`` von Post.
Die Spalte heisst aus Kompatibilitaetsgruenden noch so; inhaltlich ist sie jetzt die *Region*.

Erkennung (``detect``): deterministisch, ohne KI, nachvollziehbar.
- *starke* Begriffe reichen allein (z. B. "Gazastreifen", "Darfur", "El Fasher").
- *schwache* Begriffe sind mehrdeutig (z. B. "RSF" = auch Reporter ohne Grenzen, "IDF", "Hamas"
  in Debatten ohne Gaza-Bezug). Sie zaehlen nur zusammen mit einem starken Begriff oder ab zwei
  verschiedenen schwachen Begriffen.
Alle Begriffe werden mit Wortgrenzen gesucht, Umlaute sind vereinheitlicht.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Iterable, Optional

_FOLD = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "’": "'", "‘": "'", "–": "-", "—": "-"})


def fold(text: str) -> str:
    """Kleinschreibung + Umlaute vereinheitlicht ("Süd" -> "sued")."""
    return (text or "").lower().translate(_FOLD)


@dataclass(frozen=True)
class Conflict:
    code: str                      # Kuerzel in der DB (max. 32 Zeichen)
    label: str                     # kurzer Anzeigename
    title: str                     # Seitentitel
    iso3: str                      # ISO-3 fuer ReliefWeb / HDX HAPI
    acled_countries: tuple         # Laendernamen wie in ACLED
    strong: tuple                  # Begriffe, die allein reichen
    weak: tuple = ()               # mehrdeutige Begriffe
    exclude: tuple = ()            # Treffer in diesen Wendungen zaehlen nicht (z. B. "Suedsudan")
    description: str = ""
    map_center: tuple = (0.0, 0.0)
    map_zoom: int = 6
    admin1_focus: tuple = field(default_factory=tuple)   # Teilgebiete, die zuerst gezeigt werden
    title_en: str = ""
    description_en: str = ""
    slug: str = ""                 # URL-Teil (/lage/<slug>); zugleich CSS-Klasse fuer die Konfliktfarbe
    label_en: str = ""
    watchlist_rank: int = 0        # Platz in der IRC Emergency Watchlist (1-10); 0 = nicht unter den ersten zehn

    def text(self, name: str, lang: str = "de") -> str:
        """title/description in der gewuenschten Sprache (Englisch faellt auf Deutsch zurueck)."""
        if lang == "en":
            return getattr(self, f"{name}_en", "") or getattr(self, name)
        return getattr(self, name)


CONFLICTS: dict[str, Conflict] = {
    "GAZA": Conflict(
        code="GAZA",
        watchlist_rank=5,
        label="Gaza",
        title="Gaza und Westjordanland",
        iso3="PSE",
        acled_countries=("Palestine",),
        strong=(
            "gaza", "gazastreifen", "gaza strip", "gaza-streifen", "rafah", "khan younis", "khan yunis",
            "chan junis", "chan yunis", "deir al-balah", "deir el-balah", "jabalia", "dschabalia",
            "beit lahia", "beit hanoun", "nuseirat", "al-mawasi", "mawasi", "unrwa", "westjordanland",
            "west bank", "westbank", "ostjerusalem", "east jerusalem", "jenin", "dschenin", "tulkarem",
            "nablus", "palaestinenser", "palaestinensisch", "palaestina", "palestinian", "palestine",
            "gaza humanitarian foundation", "ghf",
        ),
        weak=(
            "hamas", "idf", "israelische armee", "israeli army", "israeli military", "netanjahu",
            "netanyahu", "geisel", "geiseln", "hostages", "siedler", "settlers", "waffenruhe", "ceasefire",
            "hilfsgueter", "aid trucks", "voelkermord", "genocide", "icj", "igh", "kerem shalom",
        ),
        description="Krieg in Gaza, humanitäre Lage im Gazastreifen und Gewalt im Westjordanland.",
        title_en="Gaza and the West Bank",
        description_en="War in Gaza, the humanitarian situation in the Gaza Strip and violence in the West Bank.",
        slug="gaza",
        map_center=(31.7, 34.8),
        map_zoom=8,
        admin1_focus=("Gaza Strip", "West Bank"),
    ),
    "SUDAN": Conflict(
        code="SUDAN",
        watchlist_rank=1,
        label="Sudan",
        title="Sudan",
        iso3="SDN",
        acled_countries=("Sudan",),
        strong=(
            "sudan", "sudanese", "sudanesisch", "sudanesen", "khartum", "khartoum", "omdurman",
            "darfur", "el fasher", "el-fasher", "al-fashir", "al fashir", "el fascher", "kordofan",
            "el obeid", "al-obeid", "geneina", "el geneina", "port sudan", "gezira", "al-dschasira",
            "al jazirah", "wad madani", "zamzam", "tawila", "rapid support forces",
            "schnelle eingreiftruppe", "schnellen eingreiftruppe", "sudanesische armee",
            "sudanese armed forces", "hemedti", "dagalo",
        ),
        weak=(
            "rsf", "saf", "burhan", "al-burhan", "janjaweed", "dschandschawid", "masalit",
            "hungersnot", "famine", "cholera", "tschad", "chad", "adre",
        ),
        exclude=("suedsudan", "south sudan", "south sudanese", "suedsudanesisch", "suedsudanesen"),
        description="Krieg zwischen Armee (SAF) und RSF, Hungersnot, Vertreibung und Gewalt gegen Zivilisten.",
        title_en="Sudan",
        description_en="War between the army (SAF) and the RSF, famine, displacement and violence against civilians.",
        slug="sudan",
        map_center=(15.5, 30.0),
        map_zoom=5,
        admin1_focus=("North Darfur", "Khartoum", "North Kordofan", "South Kordofan", "Al Jazirah"),
    ),
    "COD": Conflict(
        code="COD",
        watchlist_rank=6,
        label="DR Kongo",
        label_en="DR Congo",
        title="Demokratische Republik Kongo",
        title_en="Democratic Republic of the Congo",
        iso3="COD",
        acled_countries=("Democratic Republic of Congo",),
        strong=(
            "dr kongo", "demokratische republik kongo", "dem. rep. kongo", "drc", "dr congo",
            "democratic republic of the congo", "democratic republic of congo", "kinshasa", "ostkongo",
            "eastern congo", "goma", "bukavu", "nord-kivu", "nordkivu", "north kivu", "sued-kivu", "suedkivu",
            "south kivu", "kivu", "ituri", "bunia", "uvira", "masisi", "rutshuru", "m23", "monusco",
            "fardc", "afc/m23", "kongolesisch", "congolese",
        ),
        weak=("kongo", "congo", "tshisekedi", "kagame", "coltan", "adf", "beni"),
        exclude=("republik kongo", "republic of the congo", "republic of congo", "kongo-brazzaville",
                 "congo-brazzaville", "brazzaville"),
        description="Krieg im Osten des Landes (M23, ADF und weitere bewaffnete Gruppen), Vertreibung, Hunger und Gewalt gegen Zivilisten.",
        description_en="War in the east of the country (M23, ADF and other armed groups), displacement, hunger and violence against civilians.",
        slug="kongo",
        map_center=(-2.5, 23.5),
        map_zoom=5,
        admin1_focus=("Nord-Kivu", "Sud-Kivu", "Ituri"),
    ),
    "MMR": Conflict(
        code="MMR",
        watchlist_rank=9,
        label="Myanmar",
        title="Myanmar",
        title_en="Myanmar",
        iso3="MMR",
        acled_countries=("Myanmar",),
        strong=(
            "myanmar", "burma", "birma", "birmanisch", "burmese", "rohingya", "rakhine", "arakan army",
            "naypyidaw", "naypyitaw", "yangon", "rangun", "mandalay", "sagaing", "kachin-staat", "kachin state",
            "karen-staat", "karen state", "chin state", "shan state", "tatmadaw", "militaerjunta in myanmar", "suu kyi", "min aung hlaing",
        ),
        weak=("junta", "militaerjunta", "military junta", "kachin", "karen", "cox's bazar"),
        description="Bürgerkrieg seit dem Militärputsch 2021, Luftangriffe, Vertreibung und die Lage der Rohingya.",
        description_en="Civil war since the 2021 military coup, air strikes, displacement and the situation of the Rohingya.",
        slug="myanmar",
        map_center=(19.5, 96.5),
        map_zoom=5,
        admin1_focus=("Sagaing", "Rakhine", "Mandalay", "Magway"),
    ),
    "YEM": Conflict(
        code="YEM",
        watchlist_rank=2,
        label="Jemen",
        label_en="Yemen",
        title="Jemen",
        title_en="Yemen",
        iso3="YEM",
        acled_countries=("Yemen",),
        strong=(
            "jemen", "yemen", "jemenitisch", "jemeniten", "yemeni", "sanaa", "sana'a", "hodeidah", "hudaida",
            "al-hudaida", "hodeida", "marib", "taiz", "huthi", "huthis", "houthi", "houthis", "ansar allah",
            "ansarallah",
        ),
        weak=("aden", "rotes meer", "red sea", "bab al-mandab"),
        description="Krieg zwischen Regierung, Huthis und weiteren Kräften, Hunger, Cholera und eine der größten Hilfsoperationen der Welt.",
        description_en="War between the government, the Houthis and other forces, hunger, cholera and one of the largest aid operations in the world.",
        slug="jemen",
        map_center=(15.5, 47.5),
        map_zoom=6,
        admin1_focus=("Taizz", "Al Hodeidah", "Marib", "Sana'a"),
    ),
    "UKR": Conflict(
        code="UKR",
        label="Ukraine",
        title="Ukraine",
        title_en="Ukraine",
        iso3="UKR",
        acled_countries=("Ukraine",),
        strong=(
            "ukraine", "ukrainisch", "ukrainische", "ukrainer", "ukrainian", "ukrainians", "kiew", "kyjiw",
            "kyiv", "kiev", "charkiw", "kharkiv", "odesa", "odessa", "saporischschja", "zaporizhzhia",
            "cherson", "kherson", "donezk", "donetsk", "luhansk", "mariupol", "donbas", "donbass",
            "selenskyj", "zelensky", "zelenskyy", "dnipro", "sumy", "pokrowsk", "pokrovsk",
        ),
        weak=("russischer angriffskrieg", "angriffskrieg", "putin", "kreml", "kremlin"),
        description="Russischer Angriffskrieg: Angriffe auf Städte und Infrastruktur, Opfer unter Zivilisten, Vertreibung und humanitäre Hilfe.",
        description_en="Russia's war of aggression: attacks on cities and infrastructure, civilian casualties, displacement and humanitarian aid.",
        slug="ukraine",
        map_center=(48.5, 31.5),
        map_zoom=5,
        admin1_focus=("Donetska", "Kharkivska", "Khersonska", "Zaporizka", "Sumska"),
    ),
}


# IRC Emergency Watchlist 2027 (15.12.2026), https://www.rescue.org/watchlist
WATCHLIST_EDITION = 2027
WATCHLIST_URL = "https://www.rescue.org/watchlist"


def _rank_key(code: str) -> tuple:
    r = CONFLICTS[code].watchlist_rank
    return (0, r) if r else (1, 0)


def by_watchlist(codes) -> list[str]:
    """Anzeige-Reihenfolge: nach Watchlist-Platz, Krisen ohne Platz danach in der gegebenen Reihenfolge."""
    return sorted(codes, key=_rank_key)


def all_codes() -> list[str]:
    return list(CONFLICTS)


def enabled_codes() -> list[str]:
    """Kuerzel aus CONFLICTS_ENABLED (Standard: alle), unbekannte werden ignoriert."""
    try:
        from app.config import get_settings
        raw = get_settings().conflicts_enabled
    except Exception:
        raw = ""
    codes = [c.strip().upper() for c in (raw or "").split(",") if c.strip()]
    return [c for c in codes if c in CONFLICTS] or all_codes()


def get(code: Optional[str]) -> Optional[Conflict]:
    """Konflikt nach Kuerzel (GAZA) oder URL-Slug (gaza, kongo)."""
    if not isinstance(code, str):
        return None
    c = CONFLICTS.get(code.upper())
    if c:
        return c
    slug = code.lower()
    return next((x for x in CONFLICTS.values() if x.slug == slug), None)


def label(code: Optional[str]) -> str:
    """Anzeigename; None = konfliktuebergreifend."""
    if not code:
        return "Uebergreifend"
    c = get(code)
    return c.label if c else code


def by_iso3(iso3: str) -> Optional[Conflict]:
    iso3 = (iso3 or "").upper()
    return next((c for c in CONFLICTS.values() if c.iso3 == iso3), None)


def by_acled_country(country: str) -> Optional[Conflict]:
    return next((c for c in CONFLICTS.values() if country in c.acled_countries), None)


# ── Erkennung ────────────────────────────────────────────────────────────────

def _pattern(terms: Iterable[str]) -> Optional[re.Pattern]:
    terms = sorted({fold(t) for t in terms if t}, key=len, reverse=True)
    if not terms:
        return None
    alt = "|".join(re.escape(t) for t in terms)
    # Wortgrenzen auch fuer Begriffe mit Bindestrich/Leerzeichen; Buchstaben/Ziffern duerfen nicht angrenzen
    return re.compile(rf"(?<![\w-])(?:{alt})(?![\w])")


@lru_cache(maxsize=None)
def _compiled(code: str):
    c = CONFLICTS[code]
    return _pattern(c.strong), _pattern(c.weak), _pattern(c.exclude)


def matched_terms(text: str, code: str) -> list[str]:
    """Gefundene Begriffe dieses Konflikts (leer, wenn die Regeln nicht erfuellt sind)."""
    strong, weak, exclude = _compiled(code)
    t = fold(text)
    if exclude is not None:
        t = exclude.sub(" ", t)      # "Suedsudan" soll nicht als "Sudan" zaehlen
    s_hits = sorted(set(strong.findall(t))) if strong is not None else []
    w_hits = sorted(set(weak.findall(t))) if weak is not None else []
    if s_hits:
        return s_hits + w_hits
    if len(w_hits) >= 2:
        return w_hits
    return []


def detect(text: str, codes: Optional[Iterable[str]] = None) -> list[str]:
    """Alle Konflikte, auf die der Text Bezug nimmt (Reihenfolge wie in CONFLICTS)."""
    codes = list(codes) if codes is not None else enabled_codes()
    return [c for c in codes if matched_terms(text, c)]


def detect_all_terms(text: str, codes: Optional[Iterable[str]] = None) -> dict[str, list[str]]:
    codes = list(codes) if codes is not None else enabled_codes()
    out = {}
    for c in codes:
        hits = matched_terms(text, c)
        if hits:
            out[c] = hits
    return out


def region_for(text: str, codes: Optional[Iterable[str]] = None) -> Optional[str]:
    """Genau ein Konflikt erkannt -> sein Kuerzel; keiner oder mehrere -> None (uebergreifend)."""
    found = detect(text, codes)
    return found[0] if len(found) == 1 else None
