"""INSERT ... ON CONFLICT DO UPDATE fuer Postgres (Betrieb) und SQLite (Tests)."""
from sqlalchemy.orm import Session

CHUNK = 500


def upsert(db: Session, model, rows: list, index_elements: list, update_cols) -> int:
    """Fuegt rows ein bzw. aktualisiert update_cols bei Konflikt auf index_elements. Liefert die Zeilenzahl."""
    if not rows:
        return 0
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:  # pragma: no cover
        raise NotImplementedError(f"Upsert fuer {dialect} nicht implementiert")
    for i in range(0, len(rows), CHUNK):
        stmt = insert(model).values(rows[i:i + CHUNK])
        if update_cols:
            stmt = stmt.on_conflict_do_update(index_elements=index_elements,
                                              set_={c: stmt.excluded[c] for c in update_cols})
        else:
            stmt = stmt.on_conflict_do_nothing(index_elements=index_elements)
        db.execute(stmt)
    return len(rows)
