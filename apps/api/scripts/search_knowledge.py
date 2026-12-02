"""Query the clinic knowledge index from the command line.

Uses the real embedding model, so results match what the agent will see.

    python scripts/search_knowledge.py "where can I park"
    python scripts/search_knowledge.py "do you take Sun Life" --clinic 1 --limit 3
"""

import argparse
import sys

from sqlalchemy import select

from optometry.db.models.clinic_knowledge_chunk import ClinicKnowledgeChunk
from optometry.db.session import SessionLocal
from optometry.knowledge.embeddings import get_embedder


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", help="the question to search with")
    parser.add_argument(
        "--clinic",
        type=int,
        default=None,
        help="restrict the search to one clinic",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=5,
        help="how many fragments to show (default 5)",
    )
    args = parser.parse_args()

    query = get_embedder().embed_query(args.question)
    distance = ClinicKnowledgeChunk.embedding.cosine_distance(query)

    statement = select(
        ClinicKnowledgeChunk.clinic_id,
        ClinicKnowledgeChunk.source_field,
        ClinicKnowledgeChunk.content,
        distance.label("distance"),
    ).order_by(distance)

    if args.clinic is not None:
        statement = statement.where(ClinicKnowledgeChunk.clinic_id == args.clinic)

    with SessionLocal() as session:
        rows = list(session.execute(statement.limit(args.limit)).all())

    if not rows:
        print("No indexed fragments found.")
        print("Add clinic knowledge, then run scripts/reindex_knowledge.py --all")
        return 1

    print(f'Question: "{args.question}"')
    print()

    for clinic_id, source_field, content, value in rows:
        print(f"  {float(value):.4f}  clinic {clinic_id}  {source_field}")
        print(f"          {content}")
        print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
