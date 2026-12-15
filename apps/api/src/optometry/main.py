from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from optometry.api import appointments, auth, patients
from optometry.api.admin_account import router as admin_account_router
from optometry.api.admin_appointments import router as admin_appointments_router
from optometry.api.admin_audit import router as admin_audit_router
from optometry.api.admin_auth import router as admin_auth_router
from optometry.api.admin_clinic_knowledge import router as admin_clinic_knowledge_router
from optometry.api.admin_invites import router as admin_invites_router
from optometry.api.admin_patients import router as admin_patients_router
from optometry.api.admin_practice_knowledge import (
    router as admin_practice_knowledge_router,
)
from optometry.api.agent_chat import router as agent_chat_router
from optometry.api.agent_confirmations import router as agent_confirmations_router
from optometry.api.availability import router as availability_router
from optometry.api.clinic_knowledge import router as clinic_knowledge_router
from optometry.api.clinics import router as clinics_router
from optometry.api.llm import router as llm_router
from optometry.api.optometrists import router as optometrists_router
from optometry.api.schedules import router as schedules_router
from optometry.api.services import router as services_router
from optometry.api.system import router as system_router
from optometry.core.config import (
    get_cors_allowed_origins,
    get_reminder_interval_seconds,
    get_reminders_enabled,
)
from optometry.core.logging import configure_logging
from optometry.notifications.reminders import ReminderWorker, RunOnce


# starts the reminder timer with the app, when it is switched on, and
# stops it cleanly on shutdown
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    worker: ReminderWorker | None = None

    if get_reminders_enabled():
        worker = ReminderWorker(
            interval_seconds=get_reminder_interval_seconds(),
            run_once=RunOnce(),
        )
        worker.start()

    try:
        yield
    finally:
        if worker is not None:
            worker.stop()


# builds the api application.
def create_app() -> FastAPI:
    # nothing else configures logging, so the app's own loggers would
    # otherwise be silent below WARNING
    configure_logging()

    app = FastAPI(
        title="Optometry Booking Agent",
        version="0.1.0",
        description="API for multi-location optometry bookings",
        lifespan=lifespan,
    )

    # browsers may call the api directly only from configured origins
    origins = get_cors_allowed_origins()

    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            # the refresh token travels in an httpOnly cookie, so the
            # browser only sends it when credentials are allowed. This
            # forbids a wildcard origin, which is why origins is an
            # explicit list rather than "*".
            allow_credentials=True,
            allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type"],
            max_age=600,
        )

    # register routers
    app.include_router(system_router)
    app.include_router(clinics_router)
    app.include_router(optometrists_router)
    app.include_router(schedules_router)
    app.include_router(services_router)
    app.include_router(availability_router)
    app.include_router(appointments.router)
    app.include_router(auth.router)
    app.include_router(patients.router)
    app.include_router(admin_auth_router)
    app.include_router(admin_account_router)
    app.include_router(admin_invites_router)
    app.include_router(admin_patients_router)
    app.include_router(admin_appointments_router)
    app.include_router(admin_audit_router)
    app.include_router(llm_router)
    app.include_router(agent_confirmations_router)
    app.include_router(agent_chat_router)
    app.include_router(admin_clinic_knowledge_router)
    app.include_router(admin_practice_knowledge_router)
    app.include_router(clinic_knowledge_router)

    return app


app = create_app()
