"""Zweisprachigkeit (Deutsch/Englisch) fuer die oeffentlichen Seiten.

URL-Schema: Deutsch ohne Praefix (/lage/gaza), Englisch unter /en (/en/lage/gaza). Die Middleware
entfernt das Praefix, bevor geroutet wird, und legt die Sprache in ``scope["lang"]`` ab; alle Routen
gelten damit fuer beide Sprachen. Admin, API und statische Dateien gibt es nur ohne Praefix.

In Templates (siehe ``install``):
  t("key", n=...)        Text aus CATALOG; Platzhalter werden HTML-escaped, ausser sie sind Markup
  url("/lage/gaza")      Pfad in der aktuellen Sprache
  alt_url("en")          dieselbe Seite in der anderen Sprache (Sprachumschalter, hreflang)
  num(1234)              1.234 bzw. 1,234
  date_long(d) / date_short(d) / month(d)
  lang()                 "de" | "en"
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from jinja2 import pass_context
from markupsafe import Markup, escape

LANGS = ("de", "en")
DEFAULT = "de"
PREFIXES = {"de": "", "en": "/en"}
# Diese Bereiche gibt es nur in einer Fassung (ohne Sprachpraefix)
NO_PREFIX = ("/admin", "/api", "/static", "/feed", "/healthz", "/robots.txt", "/sitemap.xml", "/pgp.asc", "/.well-known")


class LangMiddleware:
    """Reine ASGI-Middleware: /en/... -> Sprache en, Pfad ohne Praefix."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = scope.get("path", "")
            lang = DEFAULT
            if path == "/en" or path.startswith("/en/"):
                rest = path[3:] or "/"
                if not rest.startswith(NO_PREFIX):
                    lang = "en"
                    scope = dict(scope, path=rest, raw_path=rest.encode())
            scope = dict(scope, lang=lang)
        await self.app(scope, receive, send)


def lang_of(request) -> str:
    try:
        return request.scope.get("lang", DEFAULT)
    except Exception:
        return DEFAULT


def prefixed(path: str, lang: str) -> str:
    if not path.startswith("/") or path.startswith("//") or path.startswith(NO_PREFIX):
        return path
    prefix = PREFIXES.get(lang, "")
    if not prefix:
        return path
    return prefix if path == "/" else prefix + path


# ── Texte ──
# Kurze Oberflaechentexte. Laengere Seiten (Methodik, Datenschutz ...) stehen zweisprachig im Template.
CATALOG: dict[str, dict[str, str]] = {
    "site.name": {"de": "Crisis in Data", "en": "Crisis in Data"},
    "site.tagline": {"de": "Krisen in Zahlen", "en": "Crises in numbers"},
    "site.description": {
        "de": "Gewalt, Opfer, Hunger, Vertreibung und Hilfe in Gaza, Sudan, DR Kongo, Myanmar, Jemen und der Ukraine: offene Daten von UN, ACLED und Gesundheitsbehörden als Diagramme, täglich aktualisiert.",
        "en": "Violence, casualties, hunger, displacement and aid in Gaza, Sudan, DR Congo, Myanmar, Yemen and Ukraine: open data from the UN, ACLED and health authorities as charts, updated daily."},
    "nav.overview": {"de": "Übersicht", "en": "Overview"},
    "nav.methodology": {"de": "Methodik", "en": "Methodology"},
    "nav.contact": {"de": "Kontakt", "en": "Contact"},
    "nav.tip": {"de": "Anonymer Hinweis", "en": "Anonymous tip"},
    "nav.imprint": {"de": "Impressum", "en": "Legal notice"},
    "nav.privacy": {"de": "Datenschutz", "en": "Privacy"},
    "nav.source": {"de": "Quellcode", "en": "Source code"},
    "nav.feed": {"de": "RSS-Feed", "en": "RSS feed"},
    "nav.menu": {"de": "Menü", "en": "Menu"},
    "nav.main": {"de": "Hauptnavigation", "en": "Main navigation"},
    "nav.sections": {"de": "Abschnitte", "en": "Sections"},
    "nav.skip": {"de": "Zum Inhalt springen", "en": "Skip to content"},
    "lang.switch": {"de": "English", "en": "Deutsch"},
    "lang.switch_label": {"de": "This page in English", "en": "Diese Seite auf Deutsch"},

    "home.lede": {
        "de": "Was offene Daten über Kriege und humanitäre Krisen zeigen: gemeldete Todesopfer, Hunger, Vertreibung und wie viel der benötigten Hilfe finanziert ist. Jede Zahl mit Quelle und Stand.",
        "en": "What open data shows about wars and humanitarian crises: reported deaths, hunger, displacement and how much of the aid needed is funded. Every figure with its source and date."},
    "home.sources_title": {"de": "Woher die Zahlen kommen", "en": "Where the figures come from"},
    "home.to_detail": {"de": "Alle Zahlen zu {name}", "en": "All figures for {name}"},
    "home.has_brief": {"de": "mit Einordnung der Woche", "en": "with this week in context"},
    "home.chart": {"de": "Gemeldete Todesopfer politischer Gewalt je Monat", "en": "Reported deaths from political violence per month"},

    "tile.fatalities_month": {"de": "Gemeldete Todesopfer politischer Gewalt im {month}", "en": "Reported deaths from political violence in {month}"},
    "tile.killed_total": {"de": "Getötete im Gazastreifen seit Oktober 2023", "en": "People killed in the Gaza Strip since October 2023"},
    "tile.ipc3": {"de": "Menschen in akuter Ernährungsunsicherheit (IPC 3 und höher)", "en": "People in acute food insecurity (IPC 3 and above)"},
    "tile.idps": {"de": "Binnenvertriebene", "en": "Internally displaced people"},
    "tile.need": {"de": "Menschen, die humanitäre Hilfe brauchen", "en": "People in need of humanitarian aid"},
    "tile.funded": {"de": "des Hilfsbedarfs finanziert", "en": "of aid requirements funded"},
    "tile.more": {"de": "{n} mehr als im Vormonat", "en": "{n} more than the month before"},
    "tile.fewer": {"de": "{n} weniger als im Vormonat", "en": "{n} fewer than the month before"},
    "tile.share": {"de": "{p} der untersuchten Bevölkerung", "en": "{p} of the population analysed"},
    "tile.as_of": {"de": "Stand {date}, {source}", "en": "As of {date}, {source}"},
    "tile.none": {"de": "Noch keine Daten geladen.", "en": "No data loaded yet."},

    "brief.title": {"de": "Einordnung der Woche", "en": "This week in context"},
    "brief.week": {"de": "Woche ab {date}", "en": "Week of {date}"},
    "brief.older": {"de": "Frühere Wochen", "en": "Earlier weeks"},
    "brief.none": {"de": "Die erste Einordnung entsteht am kommenden Montag.", "en": "The first summary will be written next Monday."},
    "brief.ai": {
        "de": "KI-generiert (Anthropic Claude) ausschließlich aus den Zahlen auf dieser Seite, nicht redaktionell geprüft. Maßgeblich sind die Diagramme und ihre Quellen. Kennzeichnung nach EU AI Act Art. 50.",
        "en": "AI-generated (Anthropic Claude) solely from the figures on this page, not editorially reviewed. The charts and their sources are authoritative. Labelled under EU AI Act Art. 50."},

    "sec.violence": {"de": "Gewalt", "en": "Violence"},
    "violence.chart": {"de": "Gemeldete Todesopfer politischer Gewalt je Monat, letzte 24 Monate", "en": "Reported deaths from political violence per month, last 24 months"},
    "violence.fatalities": {"de": "Todesopfer", "en": "Deaths"},
    "violence.civ": {"de": "davon bei gezielter Gewalt gegen Zivilisten", "en": "of which in attacks targeting civilians"},
    "violence.events_chart": {"de": "Gemeldete Ereignisse politischer Gewalt je Monat", "en": "Reported political violence events per month"},
    "violence.events": {"de": "Ereignisse", "en": "Events"},
    "violence.regions": {"de": "Todesopfer nach Gebiet, {since} bis {until}", "en": "Deaths by area, {since} to {until}"},
    "violence.note": {
        "de": "ACLED zählt Kämpfe, Explosionen, Luft- und Drohnenangriffe und Gewalt gegen Zivilisten nach Medien- und Partnerberichten; HDX fasst sie je Monat und Gebiet zusammen. Gezielte Gewalt gegen Zivilisten ist eine Teilmenge. Der jüngste Monat kann noch unvollständig sein, ACLED ergänzt nachträglich.",
        "en": "ACLED counts battles, explosions, air and drone strikes and violence against civilians from media and partner reports; HDX aggregates them by month and area. Attacks targeting civilians are a subset. The latest month may still be incomplete; ACLED adds events later."},
    "violence.none": {"de": "Noch keine ACLED-Daten von HDX geladen.", "en": "No ACLED data loaded from HDX yet."},

    "sec.casualties": {"de": "Gemeldete Opfer", "en": "Reported casualties"},
    "cas.Gaza": {"de": "Gazastreifen", "en": "Gaza Strip"},
    "cas.Westjordanland": {"de": "Westjordanland", "en": "West Bank"},
    "cas.weekly": {"de": "Getötete je Woche, letzte 12 Monate", "en": "People killed per week, last 12 months"},
    "cas.killed": {"de": "Getötete", "en": "Killed"},
    "cas.cumulative": {"de": "Getötete seit Oktober 2023, kumuliert", "en": "People killed since October 2023, cumulative"},
    "cas.killed_cum": {"de": "Getötete", "en": "Killed"},
    "cas.injured_cum": {"de": "Verletzte", "en": "Injured"},
    "cas.killed_children_cum": {"de": "davon Kinder", "en": "of whom children"},
    "cas.killed_women_cum": {"de": "davon Frauen", "en": "of whom women"},
    "cas.press_killed_cum": {"de": "Getötete Journalistinnen und Journalisten", "en": "Journalists killed"},
    "cas.med_killed_cum": {"de": "Getötetes medizinisches Personal", "en": "Medical staff killed"},
    "cas.civdef_killed_cum": {"de": "Getötete Rettungskräfte", "en": "Emergency responders killed"},
    "cas.settler_attacks_cum": {"de": "Angriffe von Siedlern auf Zivilisten", "en": "Settler attacks on civilians"},
    "cas.as_of": {"de": "Seit 7. Oktober 2023, Stand {date}", "en": "Since 7 October 2023, as of {date}"},
    "cas.note_gaza": {
        "de": "Angaben des Gesundheitsministeriums in Gaza, zusammengestellt von Tech for Palestine. Die UN verwenden diese Zahlen in ihren Berichten; unabhängig überprüfen lassen sie sich nur eingeschränkt. Sie unterscheiden nicht zwischen Zivilisten und Kämpfern. Lücken in den Tagesmeldungen sind hochgerechnet.",
        "en": "Figures from the Ministry of Health in Gaza, compiled by Tech for Palestine. The UN uses these figures in its reports; they can only be verified independently to a limited extent. They do not distinguish between civilians and combatants. Gaps in daily reports are extrapolated."},
    "cas.note_wb": {
        "de": "Angaben von UN OCHA (Flash Updates, noch nicht abschließend verifiziert), zusammengestellt von Tech for Palestine. Seit 2025 meist wöchentlich gemeldet.",
        "en": "Figures from UN OCHA (flash updates, not yet fully verified), compiled by Tech for Palestine. Mostly reported weekly since 2025."},

    "sec.food": {"de": "Hunger", "en": "Hunger"},
    "food.current": {"de": "Aktuelle IPC-Analyse, {start} bis {end}", "en": "Current IPC analysis, {start} to {end}"},
    "food.projection": {"de": "Prognose ab {start}: {n} Menschen in IPC-Phase 3 und höher, davon {p5} in Phase 5.",
                        "en": "Projection from {start}: {n} people in IPC Phase 3 and above, {p5} of them in Phase 5."},
    "food.trend": {"de": "Menschen in IPC-Phase 3 und höher, je Analyse", "en": "People in IPC Phase 3 and above, per analysis"},
    "food.p3": {"de": "IPC 3+", "en": "IPC 3+"},
    "food.note": {
        "de": "Die Integrated Food Security Phase Classification (IPC) teilt die Bevölkerung in fünf Phasen ein; ab Phase 3 gilt die Lage als Krise, Phase 5 bedeutet Katastrophe bzw. Hungersnot. Analysen erscheinen unregelmäßig und decken nicht immer das ganze Land ab.",
        "en": "The Integrated Food Security Phase Classification (IPC) sorts the population into five phases; from Phase 3 the situation counts as a crisis, Phase 5 means catastrophe or famine. Analyses appear irregularly and do not always cover the whole country."},
    "food.none": {"de": "Noch keine IPC-Daten geladen.", "en": "No IPC data loaded yet."},
    "ipc.1": {"de": "Minimal", "en": "Minimal"},
    "ipc.2": {"de": "Angespannt", "en": "Stressed"},
    "ipc.3": {"de": "Krise", "en": "Crisis"},
    "ipc.4": {"de": "Notlage", "en": "Emergency"},
    "ipc.5": {"de": "Katastrophe/Hungersnot", "en": "Catastrophe/Famine"},

    "sec.displacement": {"de": "Vertreibung", "en": "Displacement"},
    "disp.idps": {"de": "Binnenvertriebene je Erhebung", "en": "Internally displaced people per survey"},
    "disp.people": {"de": "Personen", "en": "People"},
    "disp.refugees": {"de": "Geflüchtete und Asylsuchende nach Aufnahmeland, Stand {date}", "en": "Refugees and asylum seekers by host country, as of {date}"},
    "disp.refugees_total": {"de": "Insgesamt {n} Menschen, davon {others} in weiteren Ländern.", "en": "{n} people in total, {others} of them in other countries."},
    "disp.note": {
        "de": "Binnenvertriebene: Erhebungen von IOM (Displacement Tracking Matrix) und UN. Geflüchtete: UNHCR, Jahreswerte. Verschiedene Erhebungen zählen unterschiedlich und sind nicht addierbar.",
        "en": "Internally displaced: surveys by IOM (Displacement Tracking Matrix) and the UN. Refugees: UNHCR, annual figures. Different surveys count differently and cannot be added up."},
    "disp.none": {"de": "Noch keine Daten zur Vertreibung geladen.", "en": "No displacement data loaded yet."},

    "sec.needs": {"de": "Bedarf und Finanzierung", "en": "Needs and funding"},
    "needs.total": {"de": "{n} Menschen brauchen humanitäre Hilfe (Humanitarian Needs Overview {year}).",
                    "en": "{n} people need humanitarian aid (Humanitarian Needs Overview {year})."},
    "needs.sectors": {"de": "Menschen in Not nach Bereich", "en": "People in need by sector"},
    "fund.chart": {"de": "Hilfsaufrufe der UN: Bedarf und Finanzierung je Jahr", "en": "UN appeals: requirements and funding per year"},
    "fund.required": {"de": "Bedarf", "en": "Required"},
    "fund.funded": {"de": "finanziert", "en": "funded"},
    "fund.pct": {"de": "Anteil", "en": "Share"},
    "fund.note": {
        "de": "Erfasst sind Mittel für die koordinierten Aufrufe der UN (Financial Tracking Service von OCHA). Hilfe außerhalb dieser Aufrufe fehlt.",
        "en": "Covers money for the UN coordinated appeals (OCHA Financial Tracking Service). Aid outside these appeals is not included."},
    "needs.none": {"de": "Noch keine Daten zu Bedarf und Finanzierung geladen.", "en": "No data on needs and funding loaded yet."},

    "sec.map": {"de": "Wo sich Ereignisse häufen", "en": "Where events concentrate"},
    "events.map_note": {
        "de": "Kreise zeigen ACLED-Ereignisse der letzten {days} Tage je Ort, ihre Fläche die gemeldeten Todesopfer. Pflaumenfarben: mindestens ein Angriff auf Zivilisten. Umrisse: Natural Earth.",
        "en": "Circles show ACLED events of the last {days} days per location; their area shows reported deaths. Plum: at least one attack on civilians. Outlines: Natural Earth."},
    "events.map_note_districts": {
        "de": "Kreise zeigen ACLED-Zahlen je Bezirk von {since} bis {until} nach HDX HAPI, ihre Fläche die gemeldeten Todesopfer. Pflaumenfarben: mindestens die Hälfte der Todesopfer bei gezielter Gewalt gegen Zivilisten. Wo sich ein Bezirk nicht zuordnen ließ, steht der Kreis im Mittelpunkt der Provinz. Bezirksmittelpunkte: geoBoundaries; Umrisse: Natural Earth.",
        "en": "Circles show ACLED figures per district from {since} to {until} via HDX HAPI; their area shows reported deaths. Plum: at least half of the deaths in attacks targeting civilians. Where a district could not be matched, the circle sits at the centre of its province. District centres: geoBoundaries; outlines: Natural Earth."},
    "events.map_fallback": {"de": "Die Karte braucht JavaScript.", "en": "The map needs JavaScript."},
    "events.popup": {"de": "{events} Ereignisse, {fatalities} Tote", "en": "{events} events, {fatalities} deaths"},
    "events.popup_civ": {"de": "davon {n} gegen Zivilisten", "en": "{n} of them against civilians"},

    "sec.reports": {"de": "Neue Berichte von UN und Hilfswerken", "en": "New reports from the UN and aid agencies"},
    "sec.parliament": {"de": "Deutscher Bundestag", "en": "German Bundestag"},
    "lists.reports_none": {"de": "Noch keine Berichte von ReliefWeb.", "en": "No ReliefWeb reports yet."},
    "lists.parliament_none": {"de": "Keine aktuellen Vorgänge.", "en": "No recent proceedings."},

    "sec.data": {"de": "Daten herunterladen", "en": "Download the data"},
    "data.csv": {"de": "Alle Kennzahlen dieser Seite als CSV", "en": "All figures on this page as CSV"},
    "data.csv_note": {
        "de": "Ohne die ACLED-Zahlen: Die gibt es nach deren Nutzungsbedingungen direkt bei HDX bzw. ACLED.",
        "en": "Without the ACLED figures: under ACLED's terms of use they are available directly from HDX or ACLED."},
    "data.fetched": {"de": "Zuletzt abgerufen: {date}", "en": "Last retrieved: {date}"},

    "chart.table": {"de": "Werte als Tabelle", "en": "Values as a table"},


    "footer.ai": {
        "de": "Die wöchentliche Einordnung entsteht mit KI aus den Zahlen der Seite und ist gekennzeichnet.",
        "en": "The weekly summary is written by AI from the figures on the page and is labelled as such."},
    "footer.data": {"de": "Daten: HDX HAPI (UN OCHA) mit ACLED, IPC, IOM, UNHCR und FTS; Gesundheitsministerium Gaza und UN OCHA über Tech for Palestine; ReliefWeb; Deutscher Bundestag (DIP).",
                    "en": "Data: HDX HAPI (UN OCHA) with ACLED, IPC, IOM, UNHCR and FTS; Gaza Ministry of Health and UN OCHA via Tech for Palestine; ReliefWeb; German Bundestag (DIP)."},

    "err.404": {"de": "Diese Seite gibt es nicht.", "en": "This page does not exist."},
    "err.home": {"de": "Zur Übersicht", "en": "Go to the overview"},
}

PLURALS = {
    "event": {"de": ("Ereignis", "Ereignisse"), "en": ("event", "events")},
    "death": {"de": ("gemeldetes Todesopfer", "gemeldete Todesopfer"), "en": ("reported death", "reported deaths")},
}


def text(key: str, lang: str, **kw) -> Markup:
    entry = CATALOG.get(key)
    if entry is None:                       # unbekannt: Teil nach dem Praefix zeigen (z. B. neuer ACLED-Typ)
        return Markup(escape(key.split(".", 1)[-1]))
    tmpl = Markup(entry.get(lang) or entry.get(DEFAULT, key))
    return tmpl.format(**kw) if kw else tmpl


# Kennzahl-Namen aus dem HAPI-Collector (deutsch gespeichert) fuer die Tabellen
IPC_LABELS = {
    "de": [("Bevoelkerung analysiert", "Bevölkerung analysiert"), ("Projektion", "Prognose")],
    "en": [("Bevoelkerung analysiert", "Population analysed"), ("(aktuell)", "(current)"),
           ("Projektion 1", "first projection"), ("Projektion 2", "second projection")],
}


def indicator_label(name: str, lang: str) -> str:
    out = name or ""
    for a, b in IPC_LABELS.get(lang, []):
        out = out.replace(a, b)
    return out


def plural(n: int, key: str, lang: str) -> str:
    one, many = PLURALS[key][lang]
    return one if n == 1 else many


# ── Zahlen und Daten ──
MONTHS = {
    "de": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
           "November", "Dezember"],
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"],
}
WEEKDAYS = {
    "de": ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
}


def fmt_num(v, lang: str) -> str:
    if v is None:
        return "–"
    s = f"{float(v):,.0f}"
    return s.replace(",", ".") if lang == "de" else s


def fmt_pct(part: int, whole: int, lang: str) -> str:
    if not whole:
        return "–"
    p = round(100 * part / whole)
    return f"{p} %" if lang == "de" else f"{p}%"


def _d(v) -> Optional[date]:
    if v is None:
        return None
    return v.date() if isinstance(v, datetime) else v


def fmt_date_long(v, lang: str, weekday: bool = False) -> str:
    d = _d(v)
    if not d:
        return ""
    m = MONTHS[lang][d.month - 1]
    core = f"{d.day}. {m} {d.year}" if lang == "de" else f"{d.day} {m} {d.year}"
    return f"{WEEKDAYS[lang][d.weekday()]}, {core}" if weekday else core


def fmt_date_short(v, lang: str) -> str:
    d = _d(v)
    if not d:
        return ""
    return d.strftime("%d.%m.%Y") if lang == "de" else f"{d.day} {MONTHS['en'][d.month - 1][:3]} {d.year}"


def fmt_month(v, lang: str) -> str:
    d = _d(v)
    if not d:
        return ""
    return f"{MONTHS[lang][d.month - 1]} {d.year}"


# ── Jinja ──
def install(templates) -> None:
    """Hilfsfunktionen als Template-Globale registrieren (Sprache kommt aus dem Request im Kontext)."""

    def _lang(ctx) -> str:
        return lang_of(ctx.get("request"))

    @pass_context
    def t(ctx, key, **kw):
        return text(key, _lang(ctx), **kw)

    @pass_context
    def url(ctx, path):
        return prefixed(path, _lang(ctx))

    @pass_context
    def alt_url(ctx, lang):
        req = ctx.get("request")
        path = req.url.path if req is not None else "/"
        q = ("?" + req.url.query) if req is not None and req.url.query else ""
        return prefixed(path, lang) + q

    @pass_context
    def lang(ctx):
        return _lang(ctx)

    @pass_context
    def num(ctx, v):
        return fmt_num(v, _lang(ctx))

    @pass_context
    def pct(ctx, part, whole):
        return fmt_pct(part, whole, _lang(ctx))

    @pass_context
    def date_long(ctx, v, weekday=False):
        return fmt_date_long(v, _lang(ctx), weekday)

    @pass_context
    def date_short(ctx, v):
        return fmt_date_short(v, _lang(ctx))

    @pass_context
    def month(ctx, v):
        return fmt_month(v, _lang(ctx))

    @pass_context
    def pl(ctx, n, key):
        return plural(n, key, _lang(ctx))

    def now_date():
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Europe/Berlin")).date()

    @pass_context
    def ind(ctx, name):
        return indicator_label(name, _lang(ctx))

    templates.env.globals.update(ind=ind, now_date=now_date, t=t, url=url, alt_url=alt_url, lang=lang, num=num, pct=pct, date_long=date_long,
                                 date_short=date_short, month=month, pl=pl, LANGS=LANGS)
