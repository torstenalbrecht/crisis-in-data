# Mittelpunkte der Verwaltungsgebiete

Erzeugt mit `python scripts/build_admin_points.py` aus **geoBoundaries** (gbOpen, vereinfachte Grenzen),
<https://www.geoboundaries.org>. Je Land steht die Lizenz der Ausgangsdaten in der Datei (`license`, `provider`):
CC BY 4.0, CC BY 3.0 IGO, ODbL 1.0 (OpenStreetMap) oder gemeinfrei. Die Dateien enthalten nur Namen und
Mittelpunkte, keine Grenzen. Für Inhalte unter ODbL gilt: Weitergabe unter derselben Lizenz, Quelle nennen.

Neue Krise: ISO3 in `app/conflicts.py` eintragen, dann `python scripts/build_admin_points.py <ISO3>`.
Nicht zugeordnete Kreisnamen aus HDX HAPI zeigt `python -m app.admin_points`; fehlende Schreibweisen
gehören in `ALIASES` in `app/admin_points.py`.
