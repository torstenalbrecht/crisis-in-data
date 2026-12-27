"""INSERT ... ON CONFLICT DO UPDATE for Postgres (production) and SQLite (tests)."""
from sqlalchemy.orm import Session

CHUNK = 500


def upsert(db: Session, model, rows: list, index_elements: list, update_cols) -> int:
    """Inserts rows, or updates update_cols on a conflict on index_elements. Returns the number of rows."""
    if not rows:
        return 0
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:  # pragma: no cover
        raise NotImplementedError(f"Upsert for {dialect} is not implemented")
    for i in range(0, len(rows), CHUNK):
        stmt = insert(model).values(rows[i:i + CHUNK])
        if update_cols:
            stmt = stmt.on_conflict_do_update(index_elements=index_elements,
                                              set_={c: stmt.excluded[c] for c in update_cols})
        else:
            stmt = stmt.on_conflict_do_nothing(index_elements=index_elements)
        db.execute(stmt)
    return len(rows)
