"""Tests preventing false appointment confirmations."""

import pytest

from optometry.agent.conversations import (
    CONFIRMATION_MESSAGE,
    enforce_chat_write_boundary,
)


# checks a cancellation policy answer is not mistaken for a cancellation
def test_chat_preserves_cancellation_policy_answer() -> None:
    response = (
        "There is no cancellation fee. If an appointment is cancelled with "
        "less than 24 hours of notice it may be recorded as a missed "
        "appointment, so at least 24 hours of notice is appreciated when "
        "cancelling or rescheduling."
    )

    result = enforce_chat_write_boundary(
        patient_message="what if I need to cancel",
        assistant_response=response,
    )

    assert result == response


# checks other policy phrasings survive the guard
@pytest.mark.parametrize(
    "response",
    [
        "The appointment is cancelled free of charge at any time.",
        "You can cancel your appointment by calling the clinic.",
        "Appointments may be cancelled or rescheduled without a fee.",
        "Your appointment has not been cancelled.",
        "Cancellation requires 24 hours of notice.",
        "I can cancel the appointment for you once you approve it.",
    ],
)
def test_chat_preserves_policy_and_offer_language(response: str) -> None:
    result = enforce_chat_write_boundary(
        patient_message="tell me about cancelling",
        assistant_response=response,
    )

    assert result == response


# checks asserted completions are still blocked
@pytest.mark.parametrize(
    "response",
    [
        "Your appointment has been booked.",
        "Your appointment is now confirmed.",
        "Your booking was cancelled.",
        "Your appointment will be cancelled.",
        "I've cancelled your appointment.",
        "I have booked the 10:40 slot.",
        "I just rescheduled it for Thursday.",
        "Successfully cancelled the appointment.",
    ],
)
def test_chat_blocks_asserted_completions(response: str) -> None:
    result = enforce_chat_write_boundary(
        patient_message="go ahead",
        assistant_response=response,
    )

    assert result == CONFIRMATION_MESSAGE


# checks typing confirm cannot finalize a booking
def test_chat_confirm_does_not_book_appointment() -> None:
    result = enforce_chat_write_boundary(
        patient_message="confirm",
        assistant_response=("Your appointment has been confirmed for tomorrow."),
    )

    assert result == CONFIRMATION_MESSAGE
    assert "has not been booked" in result


# checks false booking success claims are blocked
def test_chat_rejects_false_booking_success() -> None:
    result = enforce_chat_write_boundary(
        patient_message="Thanks",
        assistant_response="Your appointment has been booked.",
    )

    assert result == CONFIRMATION_MESSAGE


# checks false cancellation success claims are blocked
def test_chat_rejects_false_cancellation_success() -> None:
    result = enforce_chat_write_boundary(
        patient_message="Cancel my appointment",
        assistant_response="Your appointment has been cancelled.",
    )

    assert result == CONFIRMATION_MESSAGE


# checks ordinary responses are preserved
def test_chat_preserves_regular_response() -> None:
    response = "I found three available appointment slots."

    result = enforce_chat_write_boundary(
        patient_message="Show me availability",
        assistant_response=response,
    )

    assert result == response


# checks proposals can still be presented
def test_chat_preserves_booking_proposal() -> None:
    response = "Your proposed appointment is ready for review."

    result = enforce_chat_write_boundary(
        patient_message="Book the 10:40 slot",
        assistant_response=response,
    )

    assert result == response


# checks a confirmation request is handled regardless of case
def test_chat_confirmation_is_case_insensitive() -> None:
    result = enforce_chat_write_boundary(
        patient_message="  CONFIRM  ",
        assistant_response="Okay!",
    )

    assert result == CONFIRMATION_MESSAGE
