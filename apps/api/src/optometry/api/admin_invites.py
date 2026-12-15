# owner-only administrator invitations, and their public acceptance.

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from optometry.audit.service import admin_actor, record_event
from optometry.auth.admin_dependencies import require_owner
from optometry.auth.admin_invites import (
    InviteConflictError,
    InviteError,
    UnknownClinicError,
    accept_invite,
    invite_clinic_ids,
    issue_invite,
    list_pending_invites,
    revoke_invite,
)
from optometry.db.models.admin import Admin
from optometry.db.models.admin_invite import AdminInvite
from optometry.db.models.clinic import Clinic
from optometry.db.session import get_db
from optometry.notifications.email import (
    EmailDeliveryError,
    EmailSender,
    get_email_sender,
)
from optometry.notifications.messages import admin_invitation
from optometry.schemas.admin_invites import (
    AdminInviteAccept,
    AdminInviteCreate,
    AdminInviteCreated,
    AdminInviteRead,
)

logger = logging.getLogger(__name__)

# backend paths live under /admin/invites; the frontend page is
# /admin/team, so the dev proxy never swallows it
router = APIRouter(prefix="/admin/invites", tags=["admin-invites"])

# database session dependency used by this module.
DbSession = Annotated[Session, Depends(get_db)]


# "HavenView Optics, Lawrence Optical", for audit summaries
def _clinic_names(db: Session, clinic_ids: list[int]) -> str:
    names = db.scalars(
        select(Clinic.name).where(Clinic.id.in_(clinic_ids)).order_by(Clinic.name)
    )

    return ", ".join(names) or "no clinics"


@router.post(
    "",
    response_model=AdminInviteCreated,
    status_code=status.HTTP_201_CREATED,
)
# invites a staff administrator to manage the given clinics.
def create_invite(
    payload: AdminInviteCreate,
    db: DbSession,
    owner: Annotated[Admin, Depends(require_owner)],
    email_sender: Annotated[EmailSender, Depends(get_email_sender)],
) -> AdminInviteCreated:
    try:
        invite, raw_token = issue_invite(
            db,
            email=str(payload.email),
            clinic_ids=payload.clinic_ids,
            invited_by=owner,
        )
    except InviteConflictError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnknownClinicError as exc:
        db.rollback()
        raise HTTPException(
            status_code=422,
            detail=f"Unknown clinic ids: {exc.clinic_ids}",
        ) from exc

    # read everything before commit so the response never needs a reload
    created = AdminInviteRead(
        id=invite.id,
        email=invite.email,
        clinic_ids=invite_clinic_ids(db, invite.id),
        expires_at=invite.expires_at,
        created_at=invite.created_at,
    )

    record_event(
        db,
        actor=admin_actor(owner),
        action="invite.created",
        entity_type="invite",
        entity_id=invite.id,
        summary=(
            f"Invited {created.email} to manage {_clinic_names(db, created.clinic_ids)}"
        ),
        details={"email": created.email, "clinic_ids": created.clinic_ids},
    )

    db.commit()

    # the invitation stands even if the email fails, so the owner is
    # told and can send it again rather than seeing a false error
    try:
        email_sender.send(
            admin_invitation(
                to=created.email,
                raw_token=raw_token,
                invited_by=owner.email,
            )
        )
    except EmailDeliveryError:
        logger.exception("Could not send invitation %s", created.id)
        email_sent = False
    else:
        logger.info("Invitation %s sent by admin %s", created.id, owner.id)
        email_sent = True

    return AdminInviteCreated(**created.model_dump(), email_sent=email_sent)


@router.get(
    "",
    response_model=list[AdminInviteRead],
    dependencies=[Depends(require_owner)],
)
# lists invitations that can still be accepted.
def get_pending_invites(db: DbSession) -> list[AdminInviteRead]:
    return [
        AdminInviteRead(
            id=invite.id,
            email=invite.email,
            clinic_ids=invite_clinic_ids(db, invite.id),
            expires_at=invite.expires_at,
            created_at=invite.created_at,
        )
        for invite in list_pending_invites(db)
    ]


@router.delete(
    "/{invite_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
# withdraws a pending invitation so its link stops working.
def delete_invite(
    invite_id: int,
    db: DbSession,
    owner: Annotated[Admin, Depends(require_owner)],
) -> Response:
    if not revoke_invite(db, invite_id):
        raise HTTPException(status_code=404, detail="Invitation not found")

    # revoke_invite just loaded it, so this is answered from the session
    invite = db.get(AdminInvite, invite_id)
    email = invite.email if invite is not None else f"invite #{invite_id}"

    record_event(
        db,
        actor=admin_actor(owner),
        action="invite.revoked",
        entity_type="invite",
        entity_id=invite_id,
        summary=f"Withdrew the invitation for {email}",
        details={"email": email},
    )

    db.commit()

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/accept", status_code=status.HTTP_204_NO_CONTENT)
# redeems an invitation link and creates the staff account.
def accept(payload: AdminInviteAccept, db: DbSession) -> Response:
    """Public: the token is the credential.

    Not rate limited: the token has 256 bits of entropy, and the
    password is only hashed after the token checks out, so a flood of
    bad links costs one indexed lookup each.
    """
    try:
        admin = accept_invite(db, payload.token, payload.password)
    except InviteError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except InviteConflictError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    # the new admin is the actor: nobody else was signed in
    record_event(
        db,
        actor=admin_actor(admin),
        action="invite.accepted",
        entity_type="admin",
        entity_id=admin.id,
        summary=f"{admin.email} accepted their invitation and joined as staff",
        details={"email": admin.email},
    )

    db.commit()
    logger.info("Invitation accepted; created staff admin %s", admin.id)

    return Response(status_code=status.HTTP_204_NO_CONTENT)
