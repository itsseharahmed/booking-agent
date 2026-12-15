"""Tests for the LangChain tool registry."""

from optometry.agent.tools.registry import get_read_only_tools


# checks registered tool names
def test_read_only_tool_registry() -> None:
    tools = get_read_only_tools()

    assert len(tools) == 9
    assert {tool.name for tool in tools} == {
        "list_active_clinics",
        "list_active_optometrists",
        "list_active_services",
        "find_available_appointments",
        "check_appointment_availability",
        "propose_booking",
        "get_clinic_knowledge",
        "search_clinic_knowledge",
        "describe_service",
    }


# checks the knowledge search tool describes what it can answer
def test_knowledge_search_tool_is_documented() -> None:
    tool = next(
        candidate
        for candidate in get_read_only_tools()
        if candidate.name == "search_clinic_knowledge"
    )

    description = (tool.description or "").lower()

    for topic in ("hours", "insurance", "services", "location"):
        assert topic in description


# checks write tools are not exposed
def test_write_tools_not_registered() -> None:
    names = {tool.name for tool in get_read_only_tools()}

    assert "book_appointment" not in names
    assert "cancel_appointment" not in names


# patients cancel on My appointments; the assistant cannot propose it
def test_cancellation_is_not_offered_to_the_assistant() -> None:
    names = {tool.name for tool in get_read_only_tools()}

    assert "propose_cancellation" not in names