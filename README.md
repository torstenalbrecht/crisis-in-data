# Crisis in Data

Wars and humanitarian crises in numbers, in English: **Gaza/West Bank**, **Sudan**, **DR Congo**,
**Myanmar**, **Yemen** and **Ukraine**, plus the **climate crisis**. For each crisis: reported deaths,
hunger, displacement, needs and aid funding, as charts from open data; for the climate: global
temperature, CO₂, sea ice and weather-related disasters. Plus new reports from the UN and
aid organisations and proceedings in the Bundestag. The site shows figures and charts only, with no assessment.
The place search (`/suche`) also covers every other country with a UN response plan, its provinces and districts.
Each place has a fact sheet with an as-of date (CSV/JSON; earlier versions are kept) and an
open, read-only API under `/api/v1` (docs: `/presse`).

- **Live:** <https://crisisindata.org> (old `/en/…` addresses redirect)
- **Methodology** (sources, processing, use of AI, limits): <https://crisisindata.org/methodik>
- **Licence:** [GNU AGPL-3.0](LICENSE). Anyone running the code as a service must publish their changes too.
- **Content licence:** our own texts, charts and fact sheets on crisisindata.org are [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); the figures stay under the terms of their sources.
- **Security issues:** please report confidentially as described in [SECURITY.md](SECURITY.md), not as an issue.
- **Contributing:** [CONTRIBUTING.md](CONTRIBUTING.md)

## Sources

| Source | Content | Access (`.env`) |
|---|---|---|
| HDX HAPI (UN OCHA) | Violence (ACLED, monthly per area), IPC phases, internally displaced people (IOM), refugees (UNHCR), people in need (HNO), funding of UN appeals (FTS) | `HAPI_APP_IDENTIFIER` |
| Tech for Palestine | Daily casualty figures for the Gaza Strip (Ministry of Health) and the West Bank (UN OCHA) | – |
| ReliefWeb v2 | New situation reports from the UN and aid organisations | `RELIEFWEB_APPNAME` (apply at ReliefWeb) |
| Bundestag (DIP) | Printed papers, questions, plenary minutes relating to one of the crises | `DIP_API_KEY` |
| ACLED (optional) | Individual events for a map, only with API access | `ACLED_EMAIL`, `ACLED_PASSWORD` |
| NASA GISTEMP, Copernicus ERA5, NOAA GML, NSIDC | Climate: global temperature (NASA and Copernicus), CO₂ at Mauna Loa, Arctic sea ice | – |
| ReliefWeb v2 (disasters) | Climate: floods, droughts, storms, heat, wildfires, cold worldwide | `RELIEFWEB_APPNAME` |
| IDMC (optional) | Climate: displacement by disasters, last 180 days | `IDMC_CLIENT_ID` |
| Anthropic Claude | Optional, off by default (`AI_TEXTS=false`): weekly assessment and place reports | `ANTHROPIC_API_KEY`, `AI_TEXTS=true` |

Crises, country codes, search terms and URLs are defined centrally in `app/conflicts.py`; the colour as a CSS class in
`app/static/site.css`, the map outline in `assets/build.mjs`. Which ones are shown is controlled by
`CONFLICTS_ENABLED` in `.env` (empty = all). The climate crisis isn't a country and therefore lives in `app/climate.py`
(page `/lage/klima`, data `app/collectors/climate_collector.py`); turn it off with `CLIMATE_ENABLED=false`.

## Structure

```
Sources ──(daily: scripts/run_data.py)──> PostgreSQL ──> website (FastAPI, charts rendered server-side as SVG)
                                              └──(Mondays: app/pipeline/brief.py, Claude)──> assessment DE/EN
```

- `app/collectors/`: HDX HAPI, casualty figures, ReliefWeb, DIP, ACLED. Indicators go into `humanitarian_indicators`
  (one value per conflict, dataset, indicator, area and period), reports and documents into `posts`.
- `app/lage_data.py` + `app/admin_points.py`: district map. ACLED figures per district from HDX HAPI (last three months),
  district centroids from geoBoundaries in `app/refdata/admin/` (regenerate: `python scripts/build_admin_points.py`).
- `app/data.py`: queries per page (time series, tiles). `app/charts.py`: columns, lines, bars, IPC bars as
  HTML + inline SVG, without JavaScript, with an expandable value table.
- `app/pipeline/brief.py`: weekly assessment. Claude only gets the figures on the page; they are stored with the text
  (`briefs.facts`), so every statement remains verifiable.
- `app/i18n.py`: the site is English only, without a prefix; `/en/…` redirects (301). The German texts stay in the catalogue so a second language can be switched back on (`LANGS`).
- `app/health.py`: checks whether every source delivers and reports outages via ntfy, Telegram or Signal (`app/notify.py`).
- `assets/`: fonts, Leaflet and map outlines from npm, copied to `app/static/vendor/` during the Docker build. The site loads
  nothing from third parties.

Pages: `/`, `/lage/<slug>` (gaza, sudan, kongo, myanmar, jemen, ukraine), `/bildzeuge` (Visual Aids, German name Bildzeuge: satellite images before and after, runs in the browser; the only page that contacts third parties: Esri, EOX, Photon, Nominatim, Overpass), `/assay/` (Assay: checks a picture or video step by step and keeps a record; separate service in `assay/`, see [assay/README.md](assay/README.md)), `/redact` (Redact: removes metadata from a picture and covers faces or text, entirely in the browser), `/check` (number check: which source gives a figure quoted in an article, for which period, and what it counts; also as `/api/v1/check?q=`), `/methodik`, `/kontakt`, `/impressum`, `/datenschutz`. The site is in English only; old `/en/...` addresses redirect.
Data: `/lage/<conflict>/daten.csv` (all indicators except ACLED), feed `/feed/einordnung.rss?lang=de|en&region=<slug>`.

## Running locally

```bash
cp .env.example .env            # POSTGRES_PASSWORD + DATABASE_URL, HAPI_APP_IDENTIFIER, locally ADMIN_ALLOW_OPEN=1
docker compose build app
docker compose up -d db
docker compose run --rm app alembic upgrade head
docker compose up -d app        # http://localhost:3016
make data                       # fetch all sources (a few minutes)
make brief                      # assessment (only with AI_TEXTS=true and ANTHROPIC_API_KEY)
```

Tests: `make test` (SQLite, without Docker). The Postgres tests run with `TEST_PG_URL` and in CI.

## Operation

```bash
git clone <repo> /data/sites/crisisindata && cd /data/sites/crisisindata
cp .env.example .env && chmod 600 .env
docker compose build app && docker compose up -d db
docker compose run --rm app alembic upgrade head && docker compose up -d app
sudo ./deploy/install-timers.sh        # jobs from deploy/jobs.conf: data (daily), health (brief/reports only if re-enabled there)
```

Status: `systemctl list-timers 'cid-job-*'`, `/admin/health`. Updates: `make deploy` (backs up the database before
migrations). Backups: `deploy/backup-db.sh`. Optional: onion service (`docker compose --profile tor up -d tor`) and
Signal for notifications (`--profile signal`).

## Legal (summary)

- Only published, aggregated data; no social media, no personal data.
- ACLED figures according to its terms of use, with attribution; not included in the CSV download.
- AI-generated texts are labelled in accordance with Art. 50 of the EU AI Act.
