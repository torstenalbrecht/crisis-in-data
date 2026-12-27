import re
from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # env_ignore_empty: empty lines from .env.example (e.g. TELEGRAM_API_ID=) count as not set -> default value
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    database_url: str

    dip_api_key: Optional[str] = None
    dip_lookback_days: int = 3

    # Weekly analysis (Anthropic Claude, Batch API)
    anthropic_api_key: Optional[str] = None
    brief_model: str = "claude-sonnet-5-5"

    # Additional search terms (comma-separated). The terms per conflict are in app/conflicts.py.
    filter_keywords: str = ""

    # Public social profiles (footer links with rel="me", authorship meta tag for Mastodon)
    mastodon_profile_url: str = ""
    fediverse_creator: str = ""
    bluesky_handle: Optional[str] = None
    # Bluesky domain verification: DID from bsky.app -> Settings -> Handle -> "I have my own domain"
    bluesky_did: str = ""

    # PGP: public key (ASCII armor) and fingerprint for /kontakt and /pgp.asc
    pgp_key_file: str = "app/static/pgp-public.asc"
    pgp_fingerprint: str = ""

    # Public contact (page /kontakt). Signal link: Settings -> Profile -> Username
    # -> Share link, e.g. https://signal.me/#eu/XXXX  (does not reveal the phone number)
    signal_url: str = ""
    signal_username: str = ""
    contact_email: str = "kontakt@crisisindata.org"
    # GlobaLeaks: anonymous whistleblower drop box (own instance). Empty = not shown anywhere.
    # Public source code repo (methodology page, footer). Empty = no link.
    source_repo_url: str = ""
    globaleaks_url: str = ""            # https://hinweise.crisisindata.org
    globaleaks_onion: str = ""          # http://<56 characters>.onion (onion address of the GlobaLeaks instance)

    site_url: str = "https://crisisindata.org"
    site_name: str = "Crisis in Data"

    # ── Konfliktmonitor ─────────────────────────────────────────────────────
    conflicts_enabled: str = ""   # codes from app/conflicts.py, comma-separated; empty = all
    # ReliefWeb API v2: the appname has to be requested from and approved by ReliefWeb
    reliefweb_appname: str = ""
    reliefweb_lookback_days: int = 3
    reliefweb_max_reports: int = 200        # per conflict and run
    # ACLED (myACLED account, OAuth)
    acled_email: str = ""
    acled_password: str = ""
    acled_lookback_days: int = 14           # ACLED adds data later -> reload the period
    acled_max_pages: int = 20
    # Countries for HDX HAPI besides the crises: "auto" = all with a UN response plan, "" = none, or "AFG,SOM,..."
    hapi_countries: str = "auto"
    # AI texts (weekly analysis per crisis, reports on places). Off: the site only shows figures and charts,
    # the jobs "brief" and "reports" do nothing, feed and API return no texts.
    ai_texts: bool = False
    # Reports on all places, weekly by batch (only places with changed figures); at most this many per run
    report_model: str = "claude-haiku-5-5"
    report_batch_max: int = 5000
    # Pass on ACLED figures via API and downloads too? Only with permission from ACLED (terms of use).
    api_include_acled: bool = False
    # Climate crisis (page /lage/klima): global measurement series (NASA, NOAA, NSIDC) and disasters (ReliefWeb)
    climate_enabled: bool = True
    climate_disaster_days: int = 365        # how far back disasters are loaded
    # IDMC (displacement by disasters): free client_id, see app/collectors/climate_collector.py
    idmc_client_id: str = ""
    # HDX HAPI: app_identifier = Base64("application:email"), see app/collectors/hapi_collector.py
    hapi_app_identifier: str = ""
    hapi_base_url: str = "https://hapi.humdata.org/api/v2"
    hapi_datasets: str = "conflict-events,food-security,idps,humanitarian-needs,refugees,funding"
    dip_max_pages: int = 10
    # Assay (checking pictures and videos): the app forwards /assay/ to this service. Empty = /assay returns 404.
    # Set to the gateway in docker-compose.yml: http://assay-gateway:8080
    assay_upstream: str = ""

    @property
    def signal_link(self) -> str:
        """Only allow real Signal links (https://signal.me/... or https://signal.group/...)."""
        u = (self.signal_url or "").strip()
        return u if re.match(r"^https://signal\.(me|group)/#?[\w/.:=+%~-]+$", u) else ""

    @property
    def globaleaks_link(self) -> str:
        """Only https addresses without special characters that could break out of the href attribute."""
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
