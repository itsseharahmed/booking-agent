"""The availability tool must name the weekday rather than leave it implied."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from unittest.mock import MagicMock, patch

from optometry.agent.tools.availability import fetch_appointment_availability


class Slot:
    def __init__(self, start: datetime, end: datetime) -> None:
        self.start = start
        self.end = end


def call(appointment_date: date) -> dict[str, Any]:
    slot = Slot(
        datetime(2026, 12, 10, 22, 30, tzinfo=UTC),
        datetime(2026, 12, 10, 22, 50, tzinfo=UTC),
    )

    with patch(
        "optometry.agent.tools.availability.get_availability",
        return_value=(Decimal("120.00"), [slot]),
    ):
        return fetch_appointment_availability(
            db=MagicMock(),  # type: ignore[arg-type]
            clinic_id=1,
            optometrist_id=1,
            service_id=1,
            appointment_date=appointment_date,
            now=datetime(2026, 12, 8, 12, 0, tzinfo=UTC),
        )


# checks the weekday comes from the date rather than from the model
def test_weekday_accompanies_the_date() -> None:
    result = call(date(2026, 12, 10))

    assert result["appointment_date"] == "2026-12-10"
    # 10 Dec 2026 is a Thursday; the model previously called it Friday
    assert result["weekday"] == "Thursday"


# checks the weekday is correct across a whole week, not just one date
def test_weekday_is_correct_for_every_day() -> None:
    expected = {
        7: "Monday",
        8: "Tuesday",
        9: "Wednesday",
        10: "Thursday",
        11: "Friday",
        12: "Saturday",
        13: "Sunday",
    }

    for day, name in expected.items():
        assert call(date(2026, 12, day))["weekday"] == name


# checks a failed lookup still reports the error rather than a weekday
def test_error_response_has_no_weekday() -> None:
    from fastapi import HTTPException

    with patch(
        "optometry.agent.tools.availability.get_availability",
        side_effect=HTTPException(status_code=404, detail="Clinic not found"),
    ):
        result = fetch_appointment_availability(
            db=MagicMock(),  # type: ignore[arg-type]
            clinic_id=999,
            optometrist_id=1,
            service_id=1,
            appointment_date=date(2026, 12, 10),
            now=datetime(2026, 12, 8, 12, 0, tzinfo=UTC),
        )

    assert "error" in result
    assert "weekday" not in result
