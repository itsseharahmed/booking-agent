"""Shared helpers for keeping the knowledge index in step with writes."""

import logging

from sqlalchemy.orm import Session

from optometry.knowledge.embeddings import Embedder, get_embedder
from optometry.knowledge.indexing import reindex_practice_knowledge

logger = logging.getLogger(__name__)


# provides the embedder used to refresh the search index
def get_knowledge_embedder() -> Embedder:
    return get_embedder()


# rebuilds the practice fragments without failing the write that preceded it
def refresh_practice_index(db: Session, embedder: Embedder) -> None:
    """Re-embed the practice-wide fragments after a committed write.

    The practice fragments cover both the practice topics and the active
    services, so any write to either has to come through here or the
    assistant keeps answering from the previous wording. A failure here
    is logged rather than raised: the caller's write is already
    committed, and refusing the response would tell the admin their edit
    did not save when it did.
    """
    try:
        reindex_practice_knowledge(db, embedder=embedder)
        db.commit()

    except Exception:
        db.rollback()
        logger.exception("Failed to reindex practice knowledge")
