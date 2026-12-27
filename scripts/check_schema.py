"""Compares the database created by Alembic with the SQLAlchemy models (tables and columns).

    DATABASE_URL=... alembic upgrade head && python scripts/check_schema.py

Exit code 1 if a model expects a table or column that the migrations don't create.
Additional columns/tables in the DB are allowed (e.g. faktenchecks, maintained by SQL).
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
            problems.append(f"Table missing: {name}")
            continue
        cols = {c["name"] for c in insp.get_columns(name)}
        problems += [f"Column missing: {name}.{c.name}" for c in table.columns if c.name not in cols]
    for p in problems:
        print(p)
    print("Schema OK" if not problems else f"{len(problems)} difference(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
