"""Seed Dr. Shaikh's practice information and the HavenView Optics clinic.

Idempotent: re-running updates the existing rows rather than duplicating
them, then rebuilds the search index.

    python scripts/seed_practice_data.py
"""

import logging
import sys

from sqlalchemy import select

from optometry.db.models.clinic import Clinic
from optometry.db.models.clinic_knowledge import ClinicKnowledge
from optometry.db.models.practice_knowledge import PracticeKnowledge
from optometry.db.session import SessionLocal
from optometry.knowledge.embeddings import get_embedder
from optometry.knowledge.indexing import (
    reindex_clinic_knowledge,
    reindex_practice_knowledge,
)

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("seed")

# Information true at every location, so it is stored once.
# One fact per topic: a topic that lists five services retrieves poorly
# for a question about any one of them. The title names the question the
# topic answers and is embedded with the content.
PRACTICE_KNOWLEDGE = (
    (
        "credentials",
        "The optometrist's qualifications",
        (
            "Dr. Shahina Shaikh is a Doctor of Optometry (OD) who graduated from "
            "the University of Waterloo, with training in primary eye care, "
            "ocular disease management, contact lenses, pediatrics and low "
            "vision rehabilitation."
        ),
    ),
    (
        "experience",
        "The optometrist's experience",
        (
            "Dr. Shaikh has over 20 years of clinical and community outreach "
            "experience, including volunteering at eye camps in rural and "
            "underserved areas providing screenings and treatment."
        ),
    ),
    (
        "service_eye_exam",
        "Comprehensive eye exams",
        (
            "Dr. Shaikh provides comprehensive eye exams for general eye health "
            "and vision."
        ),
    ),
    (
        "service_diabetic",
        "Diabetic eye exams",
        "Dr. Shaikh provides diabetic eye exams for patients living with diabetes.",
    ),
    (
        "service_children",
        "Children's eye care",
        (
            "Dr. Shaikh provides pre-school vision screening for young children "
            "and kids."
        ),
    ),
    (
        "service_laser",
        "Laser vision correction",
        (
            "Dr. Shaikh provides co-management and follow-up care for laser "
            "vision correction surgery."
        ),
    ),
    (
        "service_disease",
        "Eye disease management and referrals",
        (
            "Dr. Shaikh manages eye disease and refers patients to an "
            "ophthalmologist when needed."
        ),
    ),
    (
        "ohip_by_age",
        "OHIP coverage by age",
        (
            "OHIP covers eye exams for patients 19 and under and for patients "
            "65 and older."
        ),
    ),
    (
        "ohip_by_condition",
        "OHIP coverage for adults aged 20 to 64",
        (
            "Patients aged 20 to 64 are covered if they have an eligible "
            "medical condition affecting the eyes. Diabetes qualifies at any age."
        ),
    ),
    (
        "private_insurance",
        "Private and workplace insurance",
        (
            "Other insurance plans are accepted, including Green Shield. "
            "Coverage is confirmed at check-in."
        ),
    ),
    (
        "walk_ins",
        "Booking and walk-ins",
        (
            "Patients can book an appointment in advance or walk in without an "
            "appointment."
        ),
    ),
    (
        "cancellation",
        "Cancelling or rescheduling an appointment",
        (
            "There is no cancellation fee. Because missed appointments are "
            "common, at least 24 hours of notice is appreciated when cancelling "
            "or rescheduling."
        ),
    ),
    (
        "contact",
        "Phone, email and fax",
        (
            "For general inquiries call +1 (647) 201-4030 or email "
            "drshaikh.eye@hotmail.com. The fax number is +1 (416) 981-7303."
        ),
    ),
)

# coarse topics from the first seed, replaced by the finer ones above
SUPERSEDED_TOPICS = (
    "about_optometrist",
    "services",
    "insurance_coverage",
    "appointment_policy",
)

CLINIC_NAME = "HavenView Optics"

CLINIC_DETAILS = {
    "phone": "+1 416-293-5388",
    "address_line1": "4865 Sheppard Ave E",
    "address_line2": "Unit 4",
    "city": "Scarborough",
    "province": "ON",
    "postal_code": "M1S 3A6",
    "country": "CA",
}

# Only hours are clinic-specific; everything else is practice-wide.
CLINIC_KNOWLEDGE = {
    # the indexer prefixes "Opening hours:" when it embeds this
    "hours_info": (
        "Dr. Shaikh sees patients at HavenView Optics in Scarborough on "
        "Thursdays from 5:30 PM to 8:00 PM and on Sundays from 11:00 AM to "
        "5:00 PM."
    ),
}


def main() -> int:
    embedder = get_embedder()

    with SessionLocal() as session:
        # practice-wide topics, keyed by topic so reruns update in place
        # remove the coarse topics this seed replaces
        for topic in SUPERSEDED_TOPICS:
            stale = session.get(PracticeKnowledge, topic)

            if stale is not None:
                session.delete(stale)
                logger.info("Removed superseded topic: %s", topic)

        # practice-wide topics, keyed by topic so reruns update in place
        for topic, title, content in PRACTICE_KNOWLEDGE:
            record = session.get(PracticeKnowledge, topic)

            if record is None:
                session.add(
                    PracticeKnowledge(
                        topic=topic,
                        title=title,
                        content=content,
                    )
                )
                logger.info("Added practice topic: %s", topic)
            else:
                record.title = title
                record.content = content
                logger.info("Updated practice topic: %s", topic)
        # the clinic, matched on its name
        clinic = session.execute(
            select(Clinic).where(Clinic.name == CLINIC_NAME)
        ).scalar_one_or_none()

        if clinic is None:
            clinic = Clinic(name=CLINIC_NAME, **CLINIC_DETAILS)
            session.add(clinic)
            logger.info("Added clinic: %s", CLINIC_NAME)
        else:
            for field, value in CLINIC_DETAILS.items():
                setattr(clinic, field, value)
            logger.info("Updated clinic: %s", CLINIC_NAME)

        session.flush()

        knowledge = session.get(ClinicKnowledge, clinic.id)

        if knowledge is None:
            knowledge = ClinicKnowledge(clinic_id=clinic.id)
            session.add(knowledge)

        for field, value in CLINIC_KNOWLEDGE.items():
            setattr(knowledge, field, value)

        session.commit()

        # rebuild both halves of the index
        practice_count = reindex_practice_knowledge(session, embedder=embedder)
        clinic_count = reindex_clinic_knowledge(
            session,
            embedder=embedder,
            clinic_id=clinic.id,
        )
        session.commit()

    logger.info("")
    logger.info("Indexed %s practice fragment(s).", practice_count)
    logger.info("Indexed %s fragment(s) for %s.", clinic_count, CLINIC_NAME)

    return 0


if __name__ == "__main__":
    sys.exit(main())
