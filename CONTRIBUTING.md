# Mitmachen

Danke für dein Interesse. Crisis in Data wird von einer Person nebenbei betrieben. Beiträge sind willkommen, aber
nicht jeder Vorschlag kann umgesetzt werden.

## Was besonders hilft

- **Fehlerberichte** mit Schritten zum Nachvollziehen. Sicherheitslücken bitte nicht hier melden, sondern nach
  [SECURITY.md](SECURITY.md).
- **Neue offene Datenquellen** zu den beobachteten Krisen (etwa weitere HDX-Datensätze), möglichst mit Link zur
  Dokumentation der Schnittstelle und zu den Nutzungsbedingungen.
- **Bessere Diagramme und Auswertungen** mit einem Test, der zeigt, was vorher falsch lief.
- **Barrierefreiheit** und Darstellung auf kleinen Bildschirmen.

## Grundsätze für Beiträge

- **Nur offene, veröffentlichte Daten.** Keine sozialen Medien, keine Scraper, keine Leaks, keine Daten über
  Privatpersonen. Siehe die [Methodik](https://crisisindata.org/methodik).
- **Keine Geheimnisse.** Vor jedem Commit `gitleaks git --staged` oder `make secrets` ausführen.
- **Tests:** `pytest -q` muss durchlaufen. Neue Funktionen bringen eigene Tests mit.
- Code und Kommentare sind deutsch, Bezeichner im Code meist englisch, wie im Bestand.

## Lokal starten

```
cp .env.example .env              # Werte eintragen
docker compose up -d db
docker compose run --rm app alembic upgrade head
docker compose up app             # http://localhost:3016
docker compose run --rm app python scripts/run_data.py
```

Mit `make test` laufen die Tests ohne Datenbank (SQLite im Speicher).

## Lizenz

Mit einem Beitrag stimmst du zu, dass er unter der [GNU AGPL-3.0](LICENSE) veröffentlicht wird.
