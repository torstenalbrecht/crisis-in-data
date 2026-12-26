[English](README.md) · **Deutsch**

# Crisis in Data

Kriege und humanitäre Krisen in Zahlen, auf Englisch: **Gaza/Westjordanland**, **Sudan**, **DR Kongo**,
**Myanmar**, **Jemen** und **Ukraine**, dazu die **Klimakrise**. Je Krise gemeldete Todesopfer,
Hunger, Vertreibung, Bedarf und Finanzierung der Hilfe, als Diagramme aus offenen Daten; für das Klima globale
Temperatur, CO₂, Meereis und wetterbedingte Katastrophen. Dazu neue Berichte von UN und
Hilfswerken und Vorgänge im Bundestag. Die Seite zeigt nur Zahlen und Grafiken, ohne Einordnung oder Bewertung.
Über die Ortssuche (`/suche`) gibt es Zahlen auch zu allen anderen Ländern mit UN-Hilfsplan, ihren Provinzen und
Kreisen. Jeder Ort hat ein Faktenblatt mit Stand (CSV/JSON, frühere Fassungen bleiben erhalten) und eine offene,
nur lesende Schnittstelle unter `/api/v1` (Doku: `/presse`).

- **Live:** <https://crisisindata.org> (alte `/en/…`-Adressen leiten um)
- **Methodik** (Quellen, Verarbeitung, KI-Einsatz, Grenzen): <https://crisisindata.org/methodik>
- **Lizenz:** [GNU AGPL-3.0](LICENSE). Wer den Code als Dienst betreibt, muss seine Änderungen ebenfalls veröffentlichen.
- **Inhalte:** Eigene Texte, Diagramme und Faktenblätter auf crisisindata.org stehen unter [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.de); die Zahlen bleiben unter den Bedingungen ihrer Quellen.
- **Sicherheitslücken:** bitte vertraulich nach [SECURITY.md](SECURITY.md), nicht als Issue.
- **Mitmachen:** [CONTRIBUTING.md](CONTRIBUTING.md)

## Quellen

| Quelle | Inhalt | Zugang (`.env`) |
|---|---|---|
| HDX HAPI (UN OCHA) | Gewalt (ACLED, monatlich je Gebiet), IPC-Phasen, Binnenvertriebene (IOM), Geflüchtete (UNHCR), Menschen in Not (HNO), Finanzierung der UN-Aufrufe (FTS) | `HAPI_APP_IDENTIFIER` |
| Tech for Palestine | Tägliche Opferzahlen Gazastreifen (Gesundheitsministerium) und Westjordanland (UN OCHA) | – |
| ReliefWeb v2 | Neue Lageberichte von UN und Hilfswerken | `RELIEFWEB_APPNAME` (bei ReliefWeb beantragen) |
| Bundestag (DIP) | Drucksachen, Anfragen, Plenarprotokolle mit Bezug zu einer der Krisen | `DIP_API_KEY` |
| ACLED (optional) | Einzelereignisse für eine Karte, nur mit API-Zugang | `ACLED_EMAIL`, `ACLED_PASSWORD` |
| NASA GISTEMP, Copernicus ERA5, NOAA GML, NSIDC | Klima: globale Temperatur (NASA und Copernicus), CO₂ am Mauna Loa, arktisches Meereis | – |
| ReliefWeb v2 (Katastrophen) | Klima: Fluten, Dürren, Stürme, Hitze, Waldbrände, Kälte weltweit | `RELIEFWEB_APPNAME` |
| IDMC (optional) | Klima: Vertreibungen durch Katastrophen, letzte 180 Tage | `IDMC_CLIENT_ID` |
| Anthropic Claude | Optional, standardmäßig aus (`AI_TEXTS=false`): wöchentliche Einordnung und Ortsberichte | `ANTHROPIC_API_KEY`, `AI_TEXTS=true` |

Krisen, Ländercodes, Suchbegriffe und URL stehen zentral in `app/conflicts.py`; die Farbe als CSS-Klasse in
`app/static/site.css`, der Kartenumriss in `assets/build.mjs`. Welche angezeigt werden, regelt
`CONFLICTS_ENABLED` in der `.env` (leer = alle). Die Klimakrise ist kein Land und steht deshalb in `app/climate.py`
(Seite `/lage/klima`, Daten `app/collectors/climate_collector.py`); abschalten mit `CLIMATE_ENABLED=false`.

## Aufbau

```
Quellen ──(täglich: scripts/run_data.py)──> PostgreSQL ──> Website (FastAPI, Diagramme serverseitig als SVG)
                                               └──(montags: app/pipeline/brief.py, Claude)──> Einordnung DE/EN
```

- `app/collectors/`: HDX HAPI, Opferzahlen, ReliefWeb, DIP, ACLED. Kennzahlen landen in `humanitarian_indicators`
  (ein Wert je Konflikt, Datensatz, Kennzahl, Gebiet und Zeitraum), Berichte und Dokumente in `posts`.
- `app/lage_data.py` + `app/admin_points.py`: Bezirkskarte. ACLED-Zahlen je Kreis aus HDX HAPI (letzte drei Monate),
  Kreismittelpunkte aus geoBoundaries in `app/refdata/admin/` (neu erzeugen: `python scripts/build_admin_points.py`).
- `app/data.py`: Abfragen je Seite (Zeitreihen, Kacheln). `app/charts.py`: Säulen, Linien, Balken, IPC-Balken als
  HTML + Inline-SVG, ohne JavaScript, mit Wertetabelle zum Aufklappen.
- `app/pipeline/brief.py`: wöchentliche Einordnung. Claude bekommt nur die Zahlen der Seite; sie werden mit dem Text
  gespeichert (`briefs.facts`), damit jede Aussage nachprüfbar bleibt.
- `app/i18n.py`: Die Seite ist nur noch englisch, ohne Präfix; `/en/…` leitet um (301). Die deutschen Texte bleiben im Katalog, damit sich eine zweite Sprache wieder einschalten lässt (`LANGS`).
- `app/health.py`: prüft, ob jede Quelle liefert, und meldet Ausfälle über ntfy, Telegram oder Signal (`app/notify.py`).
- `assets/`: Schriften, Leaflet und Kartenumrisse aus npm, beim Docker-Build nach `app/static/vendor/`. Die Seite lädt
  nichts von Dritten.

Seiten: `/`, `/lage/<slug>` (gaza, sudan, kongo, myanmar, jemen, ukraine), `/bildzeuge` (Satellitenbilder vorher und nachher, läuft im Browser; die einzige Seite, die Dritte anfragt: Esri, EOX, Photon, Nominatim, Overpass), `/assay/` (Assay: prüft ein Bild oder Video Schritt für Schritt und führt ein Protokoll; eigener Dienst in `assay/`, siehe [assay/README.md](assay/README.md)), `/methodik`, `/kontakt`, `/impressum`, `/datenschutz`. Die Seite ist nur noch englisch; alte `/en/...`-Adressen leiten weiter.
Daten: `/lage/<konflikt>/daten.csv` (alle Kennzahlen außer ACLED), Feed `/feed/einordnung.rss?lang=de|en&region=<slug>`.

## Lokal starten

```bash
cp .env.example .env            # POSTGRES_PASSWORD + DATABASE_URL, HAPI_APP_IDENTIFIER, lokal ADMIN_ALLOW_OPEN=1
docker compose build app
docker compose up -d db
docker compose run --rm app alembic upgrade head
docker compose up -d app        # http://localhost:3016
make data                       # alle Quellen abrufen (einige Minuten)
make brief                      # Einordnung (nur mit AI_TEXTS=true und ANTHROPIC_API_KEY)
```

Tests: `make test` (SQLite, ohne Docker). Die Postgres-Tests laufen mit `TEST_PG_URL` und in der CI.

## Betrieb

```bash
git clone <repo> /data/sites/crisisindata && cd /data/sites/crisisindata
cp .env.example .env && chmod 600 .env
docker compose build app && docker compose up -d db
docker compose run --rm app alembic upgrade head && docker compose up -d app
sudo ./deploy/install-timers.sh        # Jobs aus deploy/jobs.conf: data (täglich), health (brief/reports nur, wenn dort wieder aktiviert)
```

Status: `systemctl list-timers 'cid-job-*'`, `/admin/health`. Updates: `make deploy` (sichert vor Migrationen die
Datenbank). Backups: `deploy/backup-db.sh`. Optional: Onion-Dienst (`docker compose --profile tor up -d tor`) und
Signal für Meldungen (`--profile signal`).

## Rechtliches (Kurzfassung)

- Nur veröffentlichte, zusammengefasste Daten; keine sozialen Medien, keine personenbezogenen Daten.
- ACLED-Zahlen nach dessen Nutzungsbedingungen mit Quellenangabe; im CSV-Download nicht enthalten.
- KI-generierte Texte sind nach Art. 50 EU AI Act gekennzeichnet.
