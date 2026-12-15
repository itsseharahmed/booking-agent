"""The prompt must not let the assistant settle on one clinic.

It used to offer only the first clinic a tool returned. These checks
keep the instructions that send it to the all-clinic search.
"""

from optometry.agent.graph import SYSTEM_PROMPT
from optometry.agent.tools.registry import get_read_only_tools


def test_the_prompt_forbids_choosing_a_clinic_for_the_patient() -> None:
    assert "Never choose a clinic for the" in SYSTEM_PROMPT
    assert "never assume the first clinic" in SYSTEM_PROMPT


def test_the_prompt_sends_searches_to_every_clinic() -> None:
    assert "call find_available_appointments" in SYSTEM_PROMPT
    assert "every clinic" in SYSTEM_PROMPT
    assert "clinics_searched" in SYSTEM_PROMPT


def test_every_tool_the_prompt_names_is_registered() -> None:
    names = {tool.name for tool in get_read_only_tools()}

    for name in (
        "find_available_appointments",
        "check_appointment_availability",
        "list_active_clinics",
        "propose_booking",
    ):
        assert name in names
        assert name in SYSTEM_PROMPT