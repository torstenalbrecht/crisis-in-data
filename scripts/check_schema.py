"""Vergleicht die per Alembic angelegte Datenbank mit den SQLAlchemy-Modellen (Tabellen und Spalten).

    DATABASE_URL=... alembic upgrade head && python scripts/check_schema.py

Exit-Code 1, wenn ein Modell eine Tabelle oder Spalte erwartet, die die Migrationen nicht anlegen.
Zusaetzliche Spalten/Tabellen in der DB sind erlaubt (z. B. faktenchecks, per SQL gepflegt).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import inspect  # noqa: E402

from app import models  # noqa: E402,F401
from app.db import Base, engine  # noqa: E402


def main() -> int:
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    problems = []
    for name, table in sorted(Base.metadata.tables.items()):
        if name not in tables:
            problems.append(f"Tabelle fehlt: {name}")
            continue
        cols = {c["name"] for c in insp.get_columns(name)}
        problems += [f"Spalte fehlt: {name}.{c.name}" for c in table.columns if c.name not in cols]
    for p in problems:
        print(p)
    print("Schema OK" if not problems else f"{len(problems)} Abweichung(en)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
