import re
from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # env_ignore_empty: leere Zeilen aus .env.example (z. B. TELEGRAM_API_ID=) gelten als nicht gesetzt -> Standardwert
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    database_url: str

    dip_api_key: Optional[str] = None
    dip_lookback_days: int = 3

    # Woechentliche Einordnung (Anthropic Claude, Batch API)
    anthropic_api_key: Optional[str] = None
    brief_model: str = "claude-sonnet-5-5"

    # Zusaetzliche Suchbegriffe (kommagetrennt). Die Begriffe je Konflikt stehen in app/conflicts.py.
    filter_keywords: str = ""

    # Oeffentliche Social-Profile (Footer-Links mit rel="me", Autorenschaft-Meta fuer Mastodon)
    mastodon_profile_url: str = ""
    fediverse_creator: str = ""
    bluesky_handle: Optional[str] = None
    # Bluesky-Domain-Verifizierung: DID aus bsky.app -> Einstellungen -> Handle -> "Ich habe meine eigene Domain"
    bluesky_did: str = ""

    # PGP: oeffentlicher Schluessel (ASCII-armor) und Fingerabdruck fuer /kontakt und /pgp.asc
    pgp_key_file: str = "app/static/pgp-public.asc"
    pgp_fingerprint: str = ""

    # Oeffentlicher Kontakt (Seite /kontakt). Signal-Link: Einstellungen -> Profil -> Benutzername
    # -> Link teilen, z.B. https://signal.me/#eu/XXXX  (verraet die Rufnummer nicht)
    signal_url: str = ""
    signal_username: str = ""
    contact_email: str = "kontakt@crisisindata.org"
    # GlobaLeaks: anonymer Hinweisgeber-Briefkasten (eigene Instanz). Leer = nirgends angezeigt.
    # Oeffentliches Quellcode-Repo (Methodik-Seite, Footer). Leer = kein Link.
    source_repo_url: str = ""
    globaleaks_url: str = ""            # https://hinweise.crisisindata.org
    globaleaks_onion: str = ""          # http://<56 Zeichen>.onion (Onion-Adresse der GlobaLeaks-Instanz)

    site_url: str = "https://crisisindata.org"
    site_name: str = "Crisis in Data"

    # ── Konfliktmonitor ─────────────────────────────────────────────────────
    conflicts_enabled: str = ""   # Kuerzel aus app/conflicts.py, kommagetrennt; leer = alle
    # ReliefWeb API v2: appname muss bei ReliefWeb beantragt und freigegeben sein
    reliefweb_appname: str = ""
    reliefweb_lookback_days: int = 3
    reliefweb_max_reports: int = 200        # je Konflikt und Lauf
    # ACLED (myACLED-Konto, OAuth)
    acled_email: str = ""
    acled_password: str = ""
    acled_lookback_days: int = 14           # ACLED ergaenzt nachtraeglich -> Zeitraum neu laden
    acled_max_pages: int = 20
    # Laender fuer HDX HAPI ausser den Krisen: "auto" = alle mit UN-Hilfsplan, "" = keine, oder "AFG,SOM,..."
    hapi_countries: str = "auto"
    # KI-Texte (woechentliche Einordnung je Krise, Berichte zu Orten). Aus: die Seite zeigt nur Zahlen und Grafiken,
    # die Jobs "brief" und "reports" tun nichts, Feed und API liefern keine Texte.
    ai_texts: bool = False
    # Berichte zu allen Orten, woechentlich per Batch (nur Orte mit geaenderten Zahlen); hoechstens so viele je Lauf
    report_model: str = "claude-haiku-5-5"
    report_batch_max: int = 5000
    # ACLED-Zahlen auch ueber API und Downloads weitergeben? Nur mit Erlaubnis von ACLED (Nutzungsbedingungen).
    api_include_acled: bool = False
    # Klimakrise (Seite /lage/klima): globale Messreihen (NASA, NOAA, NSIDC) und Katastrophen (ReliefWeb)
    climate_enabled: bool = True
    climate_disaster_days: int = 365        # wie weit zurueck Katastrophen geladen werden
    # IDMC (Vertreibung durch Katastrophen): kostenlose client_id, siehe app/collectors/climate_collector.py
    idmc_client_id: str = ""
    # HDX HAPI: app_identifier = Base64("anwendung:email"), siehe app/collectors/hapi_collector.py
    hapi_app_identifier: str = ""
    hapi_base_url: str = "https://hapi.humdata.org/api/v2"
    hapi_datasets: str = "conflict-events,food-security,idps,humanitarian-needs,refugees,funding"
    dip_max_pages: int = 10

    @property
    def signal_link(self) -> str:
        """Nur echte Signal-Links zulassen (https://signal.me/... bzw. https://signal.group/...)."""
        u = (self.signal_url or "").strip()
        return u if re.match(r"^https://signal\.(me|group)/#?[\w/.:=+%~-]+$", u) else ""

    @property
    def globaleaks_link(self) -> str:
        """Nur https-Adressen ohne Sonderzeichen, die aus dem href-Attribut ausbrechen koennten."""
        u = (self.globaleaks_url or "").strip()
        return u if re.match(r"^https://[a-z0-9.-]+(:\d+)?(/[\w/.#?=&%~-]*)?$", u, re.I) else ""

    @property
    def globaleaks_onion_link(self) -> str:
        u = (self.globaleaks_onion or "").strip().lower()
        return u if re.match(r"^http://[a-z2-7]{56}\.onion(/[\w/.#?=&%~-]*)?$", u) else ""

    @property
    def pgp_fingerprint_ok(self) -> str:
        f = re.sub(r"\s+", "", self.pgp_fingerprint or "").upper()
        return f if re.match(r"^[0-9A-F]{40}$", f) else ""

    @property
    def mastodon_link(self) -> str:
        u = (self.mastodon_profile_url or "").strip()
        return u if re.match(r"^https://[\w.-]+/@[\w.-]+$", u) else ""

    @property
    def fediverse_creator_ok(self) -> str:
        c = (self.fediverse_creator or "").strip()
        return c if re.match(r"^@[\w.-]+@[\w.-]+\.[a-z]{2,}$", c, re.I) else ""

    @property
    def bluesky_link(self) -> str:
        h = (self.bluesky_handle or "").strip().lstrip("@")
        return f"https://bsky.app/profile/{h}" if re.match(r"^[\w.-]+\.[a-z]{2,}$", h, re.I) else ""

    @property
    def bluesky_did_ok(self) -> str:
        d = (self.bluesky_did or "").strip()
        return d if re.match(r"^did:(plc|web):[\w.:%-]+$", d) else ""

    @property
    def filter_keyword_list(self) -> list:
        return [k.strip().lower() for k in self.filter_keywords.split(",") if k.strip()]

    @property
    def hapi_dataset_list(self) -> list:
        return [d.strip() for d in self.hapi_datasets.split(",") if d.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
