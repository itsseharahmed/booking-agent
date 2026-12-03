"""Seed Dr. Shaikh's practice information and the HavenView Optics clinic.

Safe by default: existing rows are left exactly as they are, so running
this after an administrator has edited anything in the admin pages cannot
overwrite their work. Only missing rows are created.

    python scripts/seed_practice_data.py            # add what is missing
    python scripts/seed_practice_data.py --force    # reset to this file

--force overwrites administrator edits, recreates topics they deleted,
reactivates services they deactivated, and deactivates services they
added. Use it to establish the canonical content, not as maintenance.
"""

import argparse
import logging
import sys

from sqlalchemy import select

from optometry.db.models.appointment_service import AppointmentService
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
            "Other insurance plans are accepted, including Green Shield, SunLife, Blue Cross etc . "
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
            "There is no cancellation fee. However, at least 24 hours of notice is appreciated when cancelling "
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

# coarse topics from the first seed, replaced by the finer ones above,
# plus the per-service topics now derived from the bookable catalogue
SUPERSEDED_TOPICS = (
    "about_optometrist",
    "services",
    "insurance_coverage",
    "appointment_policy",
    "service_eye_exam",
    "service_diabetic",
    "service_children",
    "service_laser",
    "service_disease",
)

# The bookable catalogue, which is also the source of every service
# answer the assistant gives. summary is the one-line version used when
# listing them all; description is given only when a patient asks about
# that service.
SERVICES = (
    (
        "Comprehensive Eye Exam",
        "A full assessment of your vision and overall eye health.",
        (
            "A comprehensive eye exam checks your vision and the health of "
            "your eyes. It covers your prescription, eye coordination and "
            "focusing, and an assessment of the internal and external "
            "health of the eye, including screening for conditions that "
            "have no early symptoms."
        ),
    ),
    (
        "Diabetic Eye Exam",
        "Eye screening for patients living with diabetes.",
        (
            "A diabetic eye exam looks for changes in the retina and blood "
            "vessels caused by diabetes, which can develop before any "
            "change in vision is noticed. Patients with diabetes are "
            "covered by OHIP for this exam at any age."
        ),
    ),
    (
        "Pre-School Vision Screening",
        "A vision check for young children before they start school.",
        (
            "Pre-school vision screening checks a young child's sight, eye "
            "alignment and focusing before they start school, when vision "
            "problems are most treatable and a child is unlikely to report "
            "them."
        ),
    ),
    (
        "Laser Vision Correction Co-Management",
        "Assessment and follow-up care around laser eye surgery.",
        (
            "Co-management covers the assessment beforehand and the "
            "follow-up visits afterwards for laser vision correction. "
            "Dr. Shaikh works alongside the surgical centre and handles "
            "the care that happens outside the procedure itself."
        ),
    ),
    (
        "Eye Disease Management and Referral",
        "Ongoing care for eye disease, with referral when needed.",
        (
            "Eye disease management covers monitoring and treatment of "
            "conditions affecting the eye, and referral to an "
            "ophthalmologist when a condition needs surgical or "
            "specialist care."
        ),
    ),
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--force",
        action="store_true",
        help="overwrite existing rows, discarding administrator edits",
    )
    args = parser.parse_args()
    force = bool(args.force)

    embedder = get_embedder()
    skipped = 0

    with SessionLocal() as session:
        # the coarse topics this seed replaced; removing them discards
        # content, so it only happens on an explicit reset
        if force:
            for topic in SUPERSEDED_TOPICS:
                stale = session.get(PracticeKnowledge, topic)

                if stale is not None:
                    session.delete(stale)
                    logger.info("Removed superseded topic: %s", topic)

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

            elif force:
                record.title = title
                record.content = content
                logger.info("Overwrote practice topic: %s", topic)

            else:
                skipped += 1

        # the bookable catalogue, matched on service name
        wanted = {name for name, _, _ in SERVICES}

        for name, summary, description in SERVICES:
            service = session.execute(
                select(AppointmentService).where(AppointmentService.name == name)
            ).scalar_one_or_none()

            if service is None:
                session.add(
                    AppointmentService(
                        name=name,
                        summary=summary,
                        description=description,
                        is_active=True,
                    )
                )
                logger.info("Added service: %s", name)

            elif force:
                service.summary = summary
                service.description = description
                service.is_active = True
                logger.info("Overwrote service: %s", name)

            else:
                skipped += 1

        # Any other active service may be a testing leftover or one an
        # administrator added, and this cannot tell them apart, so it
        # only runs on an explicit reset. Deactivate rather than delete:
        # existing appointments reference these rows.
        if force:
            leftovers = session.execute(
                select(AppointmentService).where(
                    AppointmentService.is_active.is_(True),
                    AppointmentService.name.notin_(wanted),
                )
            ).scalars()

            for service in leftovers:
                service.is_active = False
                logger.info("Deactivated service not in this file: %s", service.name)

        # the clinic, matched on its name
        clinic = session.execute(
            select(Clinic).where(Clinic.name == CLINIC_NAME)
        ).scalar_one_or_none()

        if clinic is None:
            clinic = Clinic(name=CLINIC_NAME, **CLINIC_DETAILS)
            session.add(clinic)
            logger.info("Added clinic: %s", CLINIC_NAME)

        elif force:
            for field, value in CLINIC_DETAILS.items():
                setattr(clinic, field, value)
            logger.info("Overwrote clinic: %s", CLINIC_NAME)

        else:
            skipped += 1

        session.flush()

        knowledge = session.get(ClinicKnowledge, clinic.id)

        if knowledge is None:
            knowledge = ClinicKnowledge(clinic_id=clinic.id)
            session.add(knowledge)

            for field, value in CLINIC_KNOWLEDGE.items():
                setattr(knowledge, field, value)

            logger.info("Added clinic knowledge for %s", CLINIC_NAME)

        elif force:
            for field, value in CLINIC_KNOWLEDGE.items():
                setattr(knowledge, field, value)

            logger.info("Overwrote clinic knowledge for %s", CLINIC_NAME)

        else:
            skipped += 1

        session.commit()

        # rebuild both halves of the index; this is always safe because
        # every fragment is derived from the rows above
        practice_count = reindex_practice_knowledge(session, embedder=embedder)
        clinic_count = reindex_clinic_knowledge(
            session,
            embedder=embedder,
            clinic_id=clinic.id,
        )
        session.commit()

    logger.info("")

    if skipped and not force:
        logger.info(
            "Left %s existing record(s) untouched. Re-run with --force to "
            "reset them to the content in this file.",
            skipped,
        )

    logger.info("Indexed %s practice fragment(s).", practice_count)
    logger.info("Indexed %s fragment(s) for %s.", clinic_count, CLINIC_NAME)

    return 0


if __name__ == "__main__":
    sys.exit(main())
