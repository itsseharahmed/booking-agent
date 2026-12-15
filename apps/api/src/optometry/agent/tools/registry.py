"""LangChain tool registry."""

from langchain_core.tools import BaseTool

from optometry.agent.tools.appointment_search import find_available_appointments
from optometry.agent.tools.availability import check_appointment_availability
from optometry.agent.tools.clinic_knowledge import get_clinic_knowledge
from optometry.agent.tools.clinics import list_active_clinics
from optometry.agent.tools.knowledge_search import search_clinic_knowledge
from optometry.agent.tools.optometrists import list_active_optometrists
from optometry.agent.tools.planning import propose_booking
from optometry.agent.tools.services import (
    describe_service,
    list_active_services,
)


# registers read-only tools available to the agent. Cancelling is not
# among them: patients cancel on the My appointments page, where they can
# see the appointment, and the assistant points them there.
def get_read_only_tools() -> list[BaseTool]:
    return [
        list_active_clinics,
        list_active_optometrists,
        list_active_services,
        find_available_appointments,
        check_appointment_availability,
        propose_booking,
        get_clinic_knowledge,
        search_clinic_knowledge,
        describe_service,
    ]