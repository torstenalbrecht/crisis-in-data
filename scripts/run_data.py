"""Daily data run: all sources one after another, a missing or broken source does not stop the others.

  HDX HAPI        violence (ACLED monthly), IPC, displacement, refugees, people in need, funding
  Casualties      Gaza and West Bank (Tech for Palestine)
  ACLED           single events for the map, only with ACLED API access (ACLED_EMAIL/ACLED_PASSWORD)
  ReliefWeb       new reports (RELIEFWEB_APPNAME)
  Bundestag DIP   new documents (DIP_API_KEY)
  Climate         temperature (NASA), CO2 (NOAA), sea ice (NSIDC), disasters (ReliefWeb), optionally IDMC
  Places          last: fact sheets of all places (new version only if figures have changed)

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
        logger.info("ACLED: no access configured, the map stays off.")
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
        logger.info("Climate: switched off (CLIMATE_ENABLED).")
        return 0
    return ClimateCollector().run(db)


def places(db):
    """Last: fact sheets of all places from the figures just loaded (app/pipeline/place_facts.py)."""
    from app.pipeline.place_facts import refresh
    st = refresh(db)
    return st["new"] + st["changed"]


STAGES = {"hapi": hapi, "casualties": casualties, "acled": acled, "reliefweb": reliefweb, "dip": dip,
          "climate": climate, "places": places}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", default="", help="comma-separated, e.g. hapi,casualties")
    a = ap.parse_args(argv)
    wanted = [s.strip() for s in a.only.split(",") if s.strip()] or list(STAGES)
    failed = 0
    for name in wanted:
        logger.info("=== %s ===", name)
        db = SessionLocal()
        try:
            n = STAGES[name](db)
            logger.info("%s: %s rows", name, n)
        except Exception:
            db.rollback()
            failed += 1
            logger.exception("Error in %s, continuing.", name)
        finally:
            db.close()
    logger.info("Data run finished, %d errors.", failed)
    return 1 if failed == len(wanted) else 0


if __name__ == "__main__":
    sys.exit(main())
