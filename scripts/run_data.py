"""Taeglicher Datenlauf: alle Quellen nacheinander, eine fehlende oder gestoerte Quelle stoppt die anderen nicht.

  HDX HAPI        Gewalt (ACLED monatlich), IPC, Vertreibung, Geflüchtete, Menschen in Not, Finanzierung
  Opferzahlen     Gaza und Westjordanland (Tech for Palestine)
  ACLED           Einzelereignisse fuer die Karte, nur mit ACLED-API-Zugang (ACLED_EMAIL/ACLED_PASSWORD)
  ReliefWeb       neue Berichte (RELIEFWEB_APPNAME)
  Bundestag DIP   neue Dokumente (DIP_API_KEY)
  Klima           Temperatur (NASA), CO2 (NOAA), Meereis (NSIDC), Katastrophen (ReliefWeb), optional IDMC
  Orte            zuletzt: Faktenblaetter aller Orte (neue Fassung nur bei geaenderten Zahlen)

    python scripts/run_data.py [--only hapi,casualties,...]
"""
import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db import SessionLocal

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("run_data")


def hapi(db):
    from app.collectors.hapi_collector import HapiCollector
    return HapiCollector().run(db)


def casualties(db):
    from app.collectors.casualties_collector import CasualtiesCollector
    return CasualtiesCollector().run(db)


def acled(db):
    from app.collectors.acled_collector import AcledCollector
    from app.config import get_settings
    s = get_settings()
    if not (s.acled_email and s.acled_password):
        logger.info("ACLED: kein Zugang eingetragen, Karte bleibt aus.")
        return 0
    return AcledCollector().run(db)


def reliefweb(db):
    from app.collectors.reliefweb_collector import ReliefWebCollector
    from app.pipeline.dedupe import persist_items
    return persist_items(db, ReliefWebCollector().collect())


def dip(db):
    from app.collectors.dip_collector import DIPCollector
    from app.pipeline.dedupe import persist_items
    return persist_items(db, DIPCollector().collect())


def climate(db):
    from app.collectors.climate_collector import ClimateCollector
    from app.config import get_settings
    if not get_settings().climate_enabled:
        logger.info("Klima: abgeschaltet (CLIMATE_ENABLED).")
        return 0
    return ClimateCollector().run(db)


def places(db):
    """Zuletzt: Faktenblaetter aller Orte aus den eben geladenen Zahlen (app/pipeline/place_facts.py)."""
    from app.pipeline.place_facts import refresh
    st = refresh(db)
    return st["new"] + st["changed"]


STAGES = {"hapi": hapi, "casualties": casualties, "acled": acled, "reliefweb": reliefweb, "dip": dip,
          "climate": climate, "places": places}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", default="", help="kommagetrennt, z. B. hapi,casualties")
    a = ap.parse_args(argv)
    wanted = [s.strip() for s in a.only.split(",") if s.strip()] or list(STAGES)
    failed = 0
    for name in wanted:
        logger.info("=== %s ===", name)
        db = SessionLocal()
        try:
            n = STAGES[name](db)
            logger.info("%s: %s Zeilen", name, n)
        except Exception:
            db.rollback()
            failed += 1
            logger.exception("Fehler in %s, fahre fort.", name)
        finally:
            db.close()
    logger.info("Datenlauf abgeschlossen, %d Fehler.", failed)
    return 1 if failed == len(wanted) else 0


if __name__ == "__main__":
    sys.exit(main())
