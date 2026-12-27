"""Store reports (ReliefWeb) and Bundestag documents (DIP); the content hash detects duplicates."""
import logging

from sqlalchemy.orm import Session

from app.models import Post
from app.pipeline.filters import matched_keywords, region_of

logger = logging.getLogger(__name__)


def persist_items(db: Session, items: list) -> int:
    if not items:
        return 0
    rows = []
    for item in items:
        keywords = matched_keywords(item)
        rows.append({
            "source": item.source, "source_id": item.source_id,
            "channel_or_account": item.channel_or_account,
            "bundesland": region_of(item),          # conflict code (GAZA/SUDAN) or None
            "author_display_name": item.author_display_name,
            "text": item.text, "url": item.url, "published_at": item.published_at,
            "content_hash": Post.make_content_hash(item.source, item.channel_or_account, item.text),
            "matched_keywords": ",".join(keywords)[:512] if keywords else None,
            "is_filtered_out": len(keywords) == 0,
        })
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    # RETURNING instead of rowcount: with a multi-row INSERT ... ON CONFLICT the driver returns rowcount=-1
    stmt = insert(Post).values(rows).on_conflict_do_nothing(index_elements=["content_hash"]).returning(Post.id)
    inserted = len(db.execute(stmt).fetchall())
    db.commit()
    logger.info("Stored: %d/%d new", inserted, len(rows))
    return inserted
