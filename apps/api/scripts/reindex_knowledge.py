"""Rebuild the clinic knowledge vector index.

Run after a failed indexing attempt, after a bulk data import, or after
changing the embedding model.

    python scripts/reindex_knowledge.py            # only stale clinics
    python scripts/reindex_knowledge.py --all      # every clinic
"""

import argparse
import logging
import sys

from sqlalchemy import select

from optometry.db.models.clinic_knowledge import ClinicKnowledge
from optometry.db.session import SessionLocal
from optometry.knowledge.embeddings import get_embedder
from optometry.knowledge.indexing import (
    find_stale_clinics,
    reindex_clinic_knowledge,
    reindex_practice_knowledge,
)

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("reindex")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--all",
        action="store_true",
        help="reindex every clinic, not only the stale ones",
    )
    args = parser.parse_args()

    embedder = get_embedder()

    with SessionLocal() as session:
        # practice-wide fragments are cheap and always refreshed
        practice = reindex_practice_knowledge(session, embedder=embedder)
        session.commit()

        logger.info("Practice-wide: %s fragment(s)", practice)

        if args.all:
            clinic_ids = list(
                session.execute(
                    select(ClinicKnowledge.clinic_id).order_by(
                        ClinicKnowledge.clinic_id
                    )
                ).scalars()
            )
        else:
            clinic_ids = find_stale_clinics(session)

        if not clinic_ids:
            logger.info("No clinics need reindexing.")
            return 0

        logger.info("Reindexing %s clinic(s)...", len(clinic_ids))

        total = 0

        for clinic_id in clinic_ids:
            stored = reindex_clinic_knowledge(
                session,
                embedder=embedder,
                clinic_id=clinic_id,
            )
            session.commit()

            total += stored
            logger.info("  clinic %s: %s fragment(s)", clinic_id, stored)

        logger.info("Stored %s fragment(s) in total.", total)

    return 0


if __name__ == "__main__":
    sys.exit(main())
