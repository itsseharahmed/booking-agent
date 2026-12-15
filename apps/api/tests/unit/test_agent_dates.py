"""The assistant looks dates up instead of calculating them, and the
availability tool refuses a date that is not the weekday the patient
asked for."""

from datetime import UTC, date, datetime
from unittest.mock import MagicMock, patch

from langchain_core.messages import AIMessage, HumanMessage

from optometry.agent.graph import build_read_only_graph, date_context
from optometry.agent.tools.availability import (
    check_appointment_availability,
    fetch_appointment_availability,
    next_weekday,
)

# Tuesday 15 December 2026, 6:00 PM in Toronto
NOW = datetime(2026, 12, 15, 23, 0, tzinfo=UTC)


# --- the date list in the prompt -------------------------------------------


def test_the_prompt_lists_two_weeks_with_their_weekdays() -> None:
    context = date_context(date(2026, 12, 15))

    assert "Today is Tuesday 15 December 2026 (2026-12-15)" in context
    assert "- Tuesday 15 December 2026 = 2026-12-15 (today)" in context
    assert "- Wednesday 16 December 2026 = 2026-12-16 (tomorrow)" in context
    # the date the assistant got wrong: this Saturday is the 19th
    assert "- Saturday 19 December 2026 = 2026-12-19" in context
    assert "- Monday 28 December 2026 = 2026-12-28" in context
    assert "2026-12-29" not in context


def test_the_list_crosses_months_and_years() -> None:
    context = date_context(date(2026, 12, 28))

    assert "- Friday 1 January 2027 = 2027-01-01" in context


def test_the_model_is_sent_the_date_list() -> None:
    model = MagicMock()
    bound_model = MagicMock()
    model.bind_tools.return_value = bound_model
    bound_model.invoke.return_value = AIMessage(content="Hello")

    build_read_only_graph(model).invoke(
        {"messages": [HumanMessage(content="this saturday at 12pm")]}
    )

    system_prompt = bound_model.invoke.call_args.args[0][0].content

    assert "Upcoming dates (look dates up here; never calculate them):" in system_prompt
    assert "Never calculate a date or a weekday." in system_prompt
    assert "requested_weekday" in system_prompt


# --- the weekday check in the availability tool ----------------------------


def check(appointment_date: date, requested_weekday: str | None):
    with patch(
        "optometry.agent.tools.availability.get_availability",
        return_value=("95.00", []),
    ) as mock_availability:
        result = fetch_appointment_availability(
            db=MagicMock(),
            clinic_id=1,
            optometrist_id=2,
            service_id=3,
            appointment_date=appointment_date,
            now=NOW,
            requested_weekday=requested_weekday,
        )

    return result, mock_availability


def test_a_date_on_the_wrong_weekday_is_refused_with_the_right_date() -> None:
    # what happened: "this Saturday" checked as Thursday the 17th
    result, mock_availability = check(date(2026, 12, 17), "Saturday")

    assert result["status_code"] == 422
    assert result["suggested_date"] == "2026-12-19"
    assert "2026-12-17 is a Thursday, not a Saturday" in result["error"]
    assert "Saturday 19 December" in result["error"]
    # nothing was looked up for the wrong day
    mock_availability.assert_not_called()


def test_a_date_on_the_right_weekday_is_checked() -> None:
    with patch(
        "optometry.agent.tools.availability.booking_names",
        return_value={},
    ):
        result, mock_availability = check(date(2026, 12, 19), "Saturday")

    assert "error" not in result
    assert result["weekday"] == "Saturday"
    mock_availability.assert_called_once()


def test_without_a_weekday_nothing_is_checked() -> None:
    with patch(
        "optometry.agent.tools.availability.booking_names",
        return_value={},
    ):
        result, mock_availability = check(date(2026, 12, 17), None)

    assert "error" not in result
    mock_availability.assert_called_once()


def test_next_weekday_counts_today() -> None:
    tuesday = date(2026, 12, 15)

    assert next_weekday(tuesday, "Tuesday") == tuesday
    assert next_weekday(tuesday, "Saturday") == date(2026, 12, 19)
    assert next_weekday(tuesday, "Monday") == date(2026, 12, 21)


def test_the_tool_offers_the_weekday_to_the_model() -> None:
    schema = check_appointment_availability.args

    assert "requested_weekday" in schema
    assert (
        "requested_weekday"
        not in check_appointment_availability.tool_call_schema.model_json_schema().get(
            "required", []
        )
    )
