"""Two languages (German/English) for the public pages.

URL scheme: German without a prefix (/lage/gaza), English under /en (/en/lage/gaza). The middleware
removes the prefix before routing and stores the language in ``scope["lang"]``; all routes
therefore apply to both languages. Admin, API and static files only exist without a prefix.

In templates (see ``install``):
  t("key", n=...)        text from CATALOG; placeholders are HTML-escaped unless they are Markup
  url("/lage/gaza")      path in the current language
  alt_url("en")          the same page in the other language (language switcher, hreflang)
  num(1234)              1.234 or 1,234
  date_long(d) / date_short(d) / month(d)
  lang()                 "de" | "en"
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from jinja2 import pass_context
from markupsafe import Markup, escape

# The site is now published in English only, without a language prefix. The German texts stay in the catalogue
# so that a second language can be switched on again later (LANGS, DEFAULT, PREFIXES, LangMiddleware).
LANGS = ("en",)
DEFAULT = "en"
PREFIXES = {"en": ""}
# These areas only exist in one version (without a language prefix)
NO_PREFIX = ("/admin", "/api", "/static", "/feed", "/healthz", "/robots.txt", "/sitemap.xml", "/pgp.asc", "/.well-known")


class LangMiddleware:
    """Plain ASGI middleware: old English addresses /en/... redirect permanently (301) to the same path without /en."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = scope.get("path", "")
            if path == "/en" or path.startswith("/en/"):
                rest = path[3:] or "/"
                qs = scope.get("query_string", b"")
                location = rest + ("?" + qs.decode("latin-1") if qs else "")
                await send({"type": "http.response.start", "status": 301,
                            "headers": [(b"location", location.encode("latin-1")), (b"content-length", b"0")]})
                await send({"type": "http.response.body", "body": b""})
                return
            scope = dict(scope, lang=DEFAULT)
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


# ── Texts ──
# Short interface texts. Longer pages (methodology, privacy ...) are in both languages in the template.
CATALOG: dict[str, dict[str, str]] = {
    "site.name": {"de": "Crisis in Data", "en": "Crisis in Data"},
    "site.tagline": {"de": "Krisen in Zahlen", "en": "Crises in numbers"},
    "site.description": {
        "de": "Gewalt, Opfer, Hunger, Vertreibung und Hilfe in Gaza, Sudan, DR Kongo, Myanmar, Jemen und der Ukraine, dazu die Klimakrise: offene Daten von UN, NASA, NOAA, ACLED und Gesundheitsbehörden als Diagramme, täglich aktualisiert.",
        "en": "Violence, casualties, hunger, displacement and aid in Gaza, Sudan, DR Congo, Myanmar, Yemen and Ukraine, plus the climate crisis: open data from the UN, NASA, NOAA, ACLED and health authorities as charts, updated daily."},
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
        "de": "Was offene Daten über Kriege, humanitäre Krisen und die Klimakrise zeigen: gemeldete Todesopfer, Hunger, Vertreibung, wie viel der benötigten Hilfe finanziert ist und wie schnell sich die Erde erwärmt. Jede Zahl mit Quelle und Stand.",
        "en": "What open data shows about wars, humanitarian crises and the climate crisis: reported deaths, hunger, displacement, how much of the aid needed is funded and how fast the planet is warming. Every figure with its source and date."},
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

    # ── Places: search, place pages, report on demand ──
    "nav.places": {"de": "Orte", "en": "Places"},
    "nav.crises": {"de": "Krisen", "en": "Crises"},
    "nav.satellite": {"de": "Bildzeuge", "en": "Visual Aids"},
    "places.satellite": {"de": "Satellitenbilder dieses Ortes vergleichen (Bildzeuge)", "en": "Compare satellite images of this place (Visual Aids)"},
    "nav.press": {"de": "Für die Presse", "en": "For journalists"},
    "places.title": {"de": "Orte", "en": "Places"},
    "places.lede": {"de": "Zahlen zu einem Land, einer Provinz oder einem Kreis: Gewalt, Hunger, Vertreibung, Bedarf und Hilfe, aus denselben offenen Daten wie die Krisenseiten. Jeder Ort hat ein Faktenblatt mit Stand zum Herunterladen.",
                    "en": "Figures for a country, province or district: violence, hunger, displacement, needs and aid, from the same open data as the crisis pages. Each place has a downloadable fact sheet with its date."},
    "places.search_label": {"de": "Ort suchen", "en": "Find a place"},
    "places.search_placeholder": {"de": "z. B. Darfur, Haiti, Khan Younis", "en": "e.g. Darfur, Haiti, Khan Younis"},
    "places.search_button": {"de": "Suchen", "en": "Search"},
    "places.search_hint": {"de": "Länder mit UN-Hilfsplan, ihre Provinzen und Kreise. Die Suche wird nicht gespeichert.",
                           "en": "Countries with a UN response plan, their provinces and districts. Searches are not stored."},
    "places.hits": {"de": "Treffer für „{q}“", "en": "Results for “{q}”"},
    "places.none": {"de": "Kein Ort gefunden. Zu „{q}“ liegen keine Zahlen vor, oder der Name ist in den Quellen anders geschrieben (meist Englisch, z. B. „North Darfur“).",
                    "en": "No place found. There are no figures for “{q}”, or the sources spell it differently (usually in English, e.g. “North Darfur”)."},
    "places.countries": {"de": "Alle Länder", "en": "All countries"},
    "places.countries_note": {"de": "Länder, für die HDX HAPI Zahlen liefert; in der Regel die mit einem humanitären Hilfsplan der UN.",
                              "en": "Countries for which HDX HAPI provides figures; as a rule those with a UN humanitarian response plan."},
    "places.empty": {"de": "Noch keine Orte geladen.", "en": "No places loaded yet."},
    "places.is_crisis": {"de": "Krisenseite", "en": "crisis page"},
    "places.level0": {"de": "Land", "en": "Country"},
    "places.level1": {"de": "Gebiet", "en": "Area"},
    "places.level2": {"de": "Kreis", "en": "District"},
    "places.page_title": {"de": "Lage in Zahlen", "en": "Situation in figures"},
    "places.page_desc": {"de": "Gewalt, Hunger, Vertreibung und Hilfe in {name}: offene Daten mit Quelle und Stand.",
                         "en": "Violence, hunger, displacement and aid in {name}: open data with source and date."},
    "places.crisis_link": {"de": "zur Krisenseite {name}", "en": "to the crisis page {name}"},
    "places.report_title": {"de": "Bericht", "en": "Report"},
    "places.report_made": {"de": "Geschrieben am {date} aus dem Faktenblatt dieses Ortes.", "en": "Written on {date} from this place's fact sheet."},
    "places.report_outdated": {"de": "Seitdem gibt es neuere Zahlen; der nächste Bericht folgt mit dem Wochenlauf am Montag.",
                               "en": "Newer figures have come in since; the next report follows with the weekly run on Monday."},
    "places.report_pending": {"de": "Der Bericht zu diesem Ort entsteht mit dem nächsten Wochenlauf (montags). Die Zahlen unten sind aktuell.",
                              "en": "The report for this place will be written in the next weekly run (Mondays). The figures below are up to date."},
    "places.version": {"de": "Stand der Zahlen: {date} (zuletzt geprüft am {checked}).", "en": "Figures as of {date} (last checked on {checked})."},
    "places.version_none": {"de": "Für diesen Ort gibt es noch kein Faktenblatt; es entsteht mit dem nächsten Datenlauf.",
                            "en": "There is no fact sheet for this place yet; it will be created in the next data run."},
    "places.csv": {"de": "Zahlen als CSV", "en": "Figures as CSV"},
    "places.json": {"de": "Faktenblatt als JSON", "en": "Fact sheet as JSON"},
    "places.data_note": {"de": "Für Programme: {api} (offene Schnittstelle, nur lesend).", "en": "For software: {api} (open read-only API)."},
    "home.watchlist": {"de": "IRC Watchlist {year}: Platz {rank}", "en": "IRC Watchlist {year}: rank {rank}"},
    "home.watchlist_note": {"de": "Reihenfolge nach der <a href=\"{url}\" rel=\"noopener noreferrer\">IRC Emergency Watchlist {year}</a>, die Länder nach dem Risiko einer sich verschärfenden humanitären Krise ordnet.", "en": "Ordered by the <a href=\"{url}\" rel=\"noopener noreferrer\">IRC Emergency Watchlist {year}</a>, which ranks countries by the risk of a worsening humanitarian crisis."},
    "places.press_link": {"de": "Zitieren, Lizenzen und Schnittstelle", "en": "Citing, licences and API"},
    "places.no_data": {"de": "Zu diesem Ort liegen bei HDX HAPI noch keine Zahlen vor.", "en": "HDX HAPI has no figures for this place yet."},
    "places.regions_areas": {"de": "Todesopfer nach Gebiet, {since} bis {until}", "en": "Deaths by area, {since} to {until}"},
    "places.regions_districts": {"de": "Todesopfer nach Kreis, {since} bis {until}", "en": "Deaths by district, {since} to {until}"},
    "places.adm2_note": {"de": "Auf Kreisebene liegen die Monate der letzten gut zwölf Monate vor.", "en": "At district level, the last twelve months or so are available."},
    "places.disasters": {"de": "Wetterbedingte Katastrophen", "en": "Weather-related disasters"},
    "places.disasters_note": {"de": "ReliefWeb (UN OCHA), letzte zwölf Monate: Fluten, Stürme, Dürren, Hitze- und Kältewellen, Waldbrände.",
                              "en": "ReliefWeb (UN OCHA), last twelve months: floods, storms, droughts, heat and cold waves, wildfires."},
    "places.children0": {"de": "Gebiete", "en": "Areas"},
    "places.children1": {"de": "Kreise", "en": "Districts"},
    "places.reliefweb": {"de": "Lageberichte zu {name} bei ReliefWeb", "en": "Situation reports on {name} at ReliefWeb"},
    "home.search_title": {"de": "Einen Ort nachschlagen", "en": "Look up a place"},
    "home.hero_title": {"de": "Wie steht es um einen Ort?", "en": "What is happening in a place?"},
    "home.hero_lede": {"de": "Gewalt, Hunger, Vertreibung und Hilfe für jedes Land mit UN-Hilfsplan, seine Provinzen und Kreise. Jede Zahl mit Quelle und Stand, zum Herunterladen.",
                       "en": "Violence, hunger, displacement and aid for every country with a UN response plan, its provinces and districts. Every figure with its source and date, ready to download."},
    "home.crises_title": {"de": "Laufende Krisen", "en": "Current crises"},
    "home.order_note": {"de": "Reihenfolge nach der <a href=\"{url}\" rel=\"noopener noreferrer\">IRC Emergency Watchlist {year}</a>", "en": "Ordered by the <a href=\"{url}\" rel=\"noopener noreferrer\">IRC Emergency Watchlist {year}</a>"},
    "home.bz_title": {"de": "Satellitenbilder vorher und nachher", "en": "Satellite images before and after"},
    "home.bz_text": {"de": "Ort oder Koordinaten eingeben und zwei Aufnahmen mit dem Schieberegler vergleichen: Esri Wayback in hoher Auflösung, Sentinel-2 als Jahresmosaik. Mit Export und Link auf genau diese Ansicht.",
                     "en": "Enter a place or coordinates and compare two images with a slider: high-resolution Esri Wayback and Sentinel-2 annual mosaics. With export and a link to exactly this view."},
    "home.bz_button": {"de": "Bildzeuge öffnen", "en": "Open Visual Aids"},
    "home.assay_title": {"de": "Bilder und Videos prüfen", "en": "Check pictures and videos"},
    "home.assay_text": {"de": "Datei laden und Schritt für Schritt prüfen: Prüfsumme, Metadaten und Koordinaten, Standbilder aus Videos, Rückwärtssuche, Sonnenstand und Schatten. Am Ende steht ein Protokoll, das zeigt, was belegt ist und was nicht. Die Datei wird im Arbeitsspeicher analysiert und sofort gelöscht.",
                       "en": "Load a file and check it step by step: checksum, metadata and coordinates, stills from videos, reverse image search, sun position and shadows. You end up with a record of what the findings show and what they do not. The file is analysed in memory and deleted at once."},
    "home.assay_button": {"de": "Assay öffnen", "en": "Open Assay"},
    "home.press_title": {"de": "Für Journalist:innen", "en": "For journalists"},
    "home.press_text": {"de": "Faktenblatt je Ort mit Stand, frühere Fassungen bleiben abrufbar. Als CSV, JSON oder über die offene Schnittstelle.",
                        "en": "A fact sheet for every place with its date; earlier versions stay available. As CSV, JSON or through the open API."},
    "home.press_cite": {"de": "Zitieren und Lizenzen", "en": "Citing and licences"},
    "home.press_api": {"de": "Schnittstelle /api/v1", "en": "API /api/v1"},

    # ── Klimakrise ──
    "climate.tile_ytd": {"de": "Globale Temperaturabweichung im laufenden Jahr bis {month}", "en": "Global temperature anomaly so far this year, to {month}"},
    "climate.tile_year": {"de": "Globale Temperaturabweichung im Jahr {year}", "en": "Global temperature anomaly in {year}"},
    "climate.tile_co2": {"de": "CO₂ in der Luft (Mauna Loa, Monatsmittel)", "en": "CO₂ in the air (Mauna Loa, monthly mean)"},
    "climate.tile_ice": {"de": "Arktisches Meereis im September, Jahresminimum", "en": "Arctic sea ice in September, annual minimum"},
    "climate.tile_disasters": {"de": "Wetterbedingte Katastrophen in den letzten 12 Monaten", "en": "Weather-related disasters in the last 12 months"},
    "climate.tile_displaced": {"de": "Vertreibungen durch Katastrophen in sechs Monaten", "en": "Displacements by disasters in six months"},
    "climate.vs_base": {"de": "gegenüber {base}", "en": "compared with {base}"},
    "climate.co2_delta": {"de": "{n} ppm mehr als ein Jahr zuvor", "en": "{n} ppm more than a year earlier"},
    "climate.to_detail": {"de": "Alle Zahlen zur Klimakrise", "en": "All figures on the climate crisis"},
    "climate.home_chart": {"de": "Globale Temperaturabweichung je Jahr, letzte 75 Jahre", "en": "Global temperature anomaly per year, last 75 years"},

    "sec.temperature": {"de": "Temperatur", "en": "Temperature"},
    "climate.temp_chart": {"de": "Globale Temperaturabweichung je Jahr seit 1880, gegenüber {base}", "en": "Global temperature anomaly per year since 1880, compared with {base}"},
    "climate.anomaly": {"de": "Abweichung", "en": "Anomaly"},
    "climate.temp_text": {
        "de": "Die letzten zehn Jahre lagen im Mittel {decade} über dem Durchschnitt von {base}, die Jahre 1880 bis 1909 bei {early}. Das wärmste Jahr der Messreihe war {year} mit {warmest}.",
        "en": "The last ten years averaged {decade} above the {base} mean; the years 1880 to 1909 stood at {early}. The warmest year on record was {year} at {warmest}."},
    "climate.temp_note": {
        "de": "NASA GISTEMP v4: Land- und Meeresoberflächentemperatur, weltweit gemittelt, als Abweichung vom Mittel 1951–1980. Den Vergleich mit der vorindustriellen Zeit (1850–1900), auf die sich das 1,5-Grad-Ziel bezieht, zeigt der Abschnitt zu Copernicus. Der jüngste Monat kann noch korrigiert werden.",
        "en": "NASA GISTEMP v4: land and sea surface temperature, averaged worldwide, as an anomaly from the 1951–1980 mean. The comparison with pre-industrial times (1850–1900), the baseline of the 1.5 degree goal, is in the Copernicus section. The latest month may still be revised."},
    "sec.era5": {"de": "Gegenüber vorindustriell (Copernicus)", "en": "Compared with pre-industrial (Copernicus)"},
    "climate.tile_copernicus_ytd": {"de": "Globale Temperatur im laufenden Jahr bis {day}", "en": "Global temperature so far this year, to {day}"},
    "climate.tile_copernicus_year": {"de": "Globale Temperatur im Jahr {year}", "en": "Global temperature in {year}"},
    "climate.era5_text": {
        "de": "Nach Copernicus war {year} mit {warmest} über dem vorindustriellen Mittel ({base}) das wärmste Jahr seit 1940. Über 1,5 °C lag das Jahresmittel in {n} von {total} Jahren.",
        "en": "According to Copernicus, {year} was the warmest year since 1940 at {warmest} above the pre-industrial mean ({base}). The annual mean was above 1.5°C in {n} of {total} years."},
    "climate.era5_day": {"de": "Jüngster Tageswert ({date}): {v}.", "en": "Latest daily value ({date}): {v}."},
    "climate.era5_chart": {"de": "Globale Temperaturabweichung je Jahr seit {year}, gegenüber {base}", "en": "Global temperature anomaly per year since {year}, compared with {base}"},
    "climate.ref15": {"de": "1,5 °C", "en": "1.5°C"},
    "climate.era5_note": {
        "de": "Copernicus Climate Change Service (C3S/ECMWF), Reanalyse ERA5: globale Lufttemperatur in 2 m Höhe, über Climate Pulse täglich veröffentlicht. Copernicus gibt die Werte gegenüber 1991–2020 an; wir rechnen sie wie Copernicus selbst auf 1850–1900 um. Die gestrichelte Linie markiert 1,5 °C. Das Ziel des Pariser Abkommens bezieht sich auf das Mittel über rund 20 Jahre, ein einzelnes Jahr darüber heißt noch nicht, dass es verfehlt ist. Die letzten Tage sind vorläufig.",
        "en": "Copernicus Climate Change Service (C3S/ECMWF), ERA5 reanalysis: global air temperature at 2 m, published daily via Climate Pulse. Copernicus reports values against 1991–2020; like Copernicus itself, we convert them to 1850–1900. The dashed line marks 1.5°C. The Paris Agreement goal refers to the average over about 20 years, so a single year above it does not yet mean the goal is missed. The latest days are provisional."},
    "climate.cmp_title": {"de": "Beide Quellen im Vergleich, gegenüber {base}", "en": "Both sources compared, against {base}"},
    "climate.cmp_text": {"de": "In den letzten {n} Jahren unterscheiden sich NASA und Copernicus um höchstens {d}.",
                         "en": "Over the last {n} years NASA and Copernicus differ by at most {d}."},
    "climate.cmp_diff": {"de": "Unterschied", "en": "Difference"},
    "climate.cmp_note": {
        "de": "Die Anbieter verwenden verschiedene Bezugszeiträume. Für den Vergleich ziehen wir von den NASA-Werten (gegenüber {nasa_base}) ihr eigenes Mittel {base} ab; Copernicus misst schon gegenüber {base}. NASA kombiniert Messstationen und Meerestemperatur, Copernicus ist eine Reanalyse aus Beobachtungen und Wettermodell; kleine Unterschiede sind deshalb normal.",
        "en": "The providers use different baselines. For the comparison we subtract the NASA values' own {base} mean (they are reported against {nasa_base}); Copernicus already measures against {base}. NASA combines weather stations and sea temperatures, Copernicus is a reanalysis of observations and a weather model, so small differences are normal."},
    "sec.co2": {"de": "Kohlendioxid", "en": "Carbon dioxide"},
    "climate.co2_chart": {"de": "CO₂-Konzentration am Mauna Loa, Jahresmittel seit {year}", "en": "CO₂ concentration at Mauna Loa, annual mean since {year}"},
    "climate.co2_label": {"de": "CO₂", "en": "CO₂"},
    "climate.co2_note": {
        "de": "NOAA Global Monitoring Laboratory, Messstation Mauna Loa (Hawaii), Teile pro Million (ppm). Die längste direkte Messreihe von CO₂ in der Atmosphäre. Die Achse beginnt bei 300 ppm. Im Jahresverlauf schwankt der Wert um einige ppm, deshalb vergleichen wir mit demselben Monat des Vorjahres.",
        "en": "NOAA Global Monitoring Laboratory, Mauna Loa station (Hawaii), parts per million (ppm). The longest direct record of CO₂ in the atmosphere. The axis starts at 300 ppm. The value swings by a few ppm over the year, so we compare with the same month a year earlier."},
    "sec.seaice": {"de": "Arktisches Meereis", "en": "Arctic sea ice"},
    "climate.ice_chart": {"de": "Ausdehnung des arktischen Meereises im September seit {year}", "en": "Arctic sea ice extent in September since {year}"},
    "climate.ice_label": {"de": "Ausdehnung", "en": "Extent"},
    "climate.ice_text": {
        "de": "Im September {year} bedeckte das Meereis {value}, {pct} weniger als {first_year}. Der niedrigste Wert war {low_year} mit {low}.",
        "en": "In September {year} sea ice covered {value}, {pct} less than in {first_year}. The lowest value was in {low_year} at {low}."},
    "climate.ice_note": {
        "de": "NSIDC Sea Ice Index (Satellitendaten): Fläche mit mindestens 15 % Eisbedeckung im Monatsmittel September, wenn das Eis am kleinsten ist.",
        "en": "NSIDC Sea Ice Index (satellite data): area with at least 15% ice cover, monthly mean for September, when the ice is at its smallest."},
    "sec.disasters": {"de": "Katastrophen", "en": "Disasters"},
    "climate.dis_text": {
        "de": "ReliefWeb verzeichnet für die letzten zwölf Monate {n} wetter- und klimabedingte Katastrophen in {c} Ländern, davon {o} noch als aktuell.",
        "en": "ReliefWeb lists {n} weather- and climate-related disasters in {c} countries over the last twelve months, {o} of them still current."},
    "climate.dis_by_type": {"de": "Nach Art", "en": "By type"},
    "climate.dis_by_country": {"de": "Am häufigsten betroffene Länder", "en": "Countries hit most often"},
    "climate.dis_count": {"de": "Katastrophen", "en": "Disasters"},
    "climate.dis_list": {"de": "Neueste Einträge", "en": "Latest entries"},
    "climate.dis_ongoing": {"de": "aktuell", "en": "current"},
    "climate.dis_map": {"de": "Wo Katastrophen gemeldet wurden", "en": "Where disasters were reported"},
    "climate.dis_map_note": {
        "de": "Jeder Punkt ist eine Katastrophe, eingetragen im Mittelpunkt des hauptbetroffenen Landes, nicht am genauen Ort. Kräftige Punkte: noch aktuell. Umrisse: Natural Earth.",
        "en": "Each dot is one disaster, placed at the centre of the main country affected, not at the exact location. Solid dots: still current. Outlines: Natural Earth."},
    "climate.dis_note": {
        "de": "ReliefWeb (UN OCHA) legt eine Katastrophe an, wenn humanitäre Organisationen darüber berichten. Gezählt sind Fluten, Sturzfluten, Sturmfluten, tropische und andere Stürme, Dürren, Hitze- und Kältewellen und Waldbrände. Wetterbedingt heißt nicht, dass jede einzelne Katastrophe auf den Klimawandel zurückgeht; die Häufung solcher Ereignisse untersucht die Attributionsforschung.",
        "en": "ReliefWeb (UN OCHA) creates a disaster entry when humanitarian organisations report on it. Counted are floods, flash floods, storm surges, tropical and other storms, droughts, heat and cold waves and wildfires. Weather-related does not mean every single disaster is caused by climate change; attribution research studies how often such events occur."},
    "climate.dis_none": {"de": "Noch keine Katastrophen geladen (dafür braucht es eine freigegebene RELIEFWEB_APPNAME).", "en": "No disasters loaded yet (this needs an approved RELIEFWEB_APPNAME)."},
    "climate.disp_chart": {"de": "Vertreibungen durch wetterbedingte Katastrophen nach Land, {since} bis {until}", "en": "Displacements by weather-related disasters by country, {since} to {until}"},
    "climate.disp_note": {
        "de": "IDMC (Internal Displacement Monitoring Centre), Internal Displacement Updates. Gezählt werden Vertreibungen, nicht Personen: Wer zweimal fliehen muss, zählt doppelt. Vorsorgliche Evakuierungen sind eingeschlossen.",
        "en": "IDMC (Internal Displacement Monitoring Centre), Internal Displacement Updates. Displacements are counted, not people: someone who has to flee twice counts twice. Pre-emptive evacuations are included."},
    "climate.disp_label": {"de": "Vertreibungen", "en": "Displacements"},
    "dis.flood": {"de": "Flut", "en": "Flood"},
    "dis.storm": {"de": "Sturm", "en": "Storm"},
    "dis.drought": {"de": "Dürre", "en": "Drought"},
    "dis.heat": {"de": "Hitzewelle", "en": "Heat wave"},
    "dis.fire": {"de": "Waldbrand", "en": "Wildfire"},
    "dis.cold": {"de": "Kältewelle", "en": "Cold wave"},
    "climate.data_note": {"de": "Temperatur, CO₂, Meereis und Vertreibungen; die Katastrophen stehen mit Link bei ReliefWeb.", "en": "Temperature, CO₂, sea ice and displacement; the disasters are listed with links at ReliefWeb."},


    "footer.ai": {
        "de": "Die wöchentliche Einordnung entsteht mit KI aus den Zahlen der Seite und ist gekennzeichnet.",
        "en": "The weekly summary is written by AI from the figures on the page and is labelled as such."},
    "footer.data": {"de": "Daten: HDX HAPI (UN OCHA) mit ACLED, IPC, IOM, UNHCR und FTS; Gesundheitsministerium Gaza und UN OCHA über Tech for Palestine; ReliefWeb; Deutscher Bundestag (DIP); NASA GISTEMP, Copernicus ERA5, NOAA GML, NSIDC und IDMC.",
                    "en": "Data: HDX HAPI (UN OCHA) with ACLED, IPC, IOM, UNHCR and FTS; Gaza Ministry of Health and UN OCHA via Tech for Palestine; ReliefWeb; German Bundestag (DIP); NASA GISTEMP, Copernicus ERA5, NOAA GML, NSIDC and IDMC."},

    "err.404": {"de": "Diese Seite gibt es nicht.", "en": "This page does not exist."},
    "err.home": {"de": "Zur Übersicht", "en": "Go to the overview"},
}

PLURALS = {
    "event": {"de": ("Ereignis", "Ereignisse"), "en": ("event", "events")},
    "death": {"de": ("gemeldetes Todesopfer", "gemeldete Todesopfer"), "en": ("reported death", "reported deaths")},
}


def text(key: str, lang: str, **kw) -> Markup:
    entry = CATALOG.get(key)
    if entry is None:                       # unknown: show the part after the prefix (e.g. a new ACLED type)
        return Markup(escape(key.split(".", 1)[-1]))  # nosemgrep: explicit-unescape-with-markup
    # Our own texts from CATALOG; Markup.format() escapes the values that are filled in
    tmpl = Markup(entry.get(lang) or entry.get(DEFAULT, key))  # nosemgrep: explicit-unescape-with-markup
    return tmpl.format(**kw) if kw else tmpl


# Indicator names from the HAPI collector (stored in German) for the tables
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


# ── Numbers and dates ──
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
    """Register helper functions as template globals (the language comes from the request in the context)."""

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
