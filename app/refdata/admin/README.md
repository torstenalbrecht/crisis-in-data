# Centroids of administrative areas

Generated with `python scripts/build_admin_points.py` from **geoBoundaries** (gbOpen, simplified boundaries),
<https://www.geoboundaries.org>. For each country the file states the licence of the source data (`license`, `provider`):
CC BY 4.0, CC BY 3.0 IGO, ODbL 1.0 (OpenStreetMap) or public domain. The files only contain names and centroids, no
boundaries. For content under ODbL: share under the same licence and name the source.

New crisis: enter the ISO3 code in `app/conflicts.py`, then run `python scripts/build_admin_points.py <ISO3>`.
`python -m app.admin_points` shows district names from HDX HAPI that couldn't be matched; missing spellings belong in
`ALIASES` in `app/admin_points.py`.
