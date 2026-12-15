"""Prompt rules the assistant depends on.

It used to offer only the first clinic a tool returned, and to ask
patients for an appointment number they are never shown. These checks
keep the instructions that fixed both.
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


def test_the_prompt_sends_cancellations_to_my_appointments() -> None:
    assert "[My appointments](/appointments)" in SYSTEM_PROMPT
    assert "Never ask for an appointment number" in SYSTEM_PROMPT
    assert "propose_cancellation" not in SYSTEM_PROMPT
    assert "Obtain the appointment ID" not in SYSTEM_PROMPT