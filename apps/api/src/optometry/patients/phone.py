"""Phone numbers for patients the front desk books.

Numbers are stored as ten digits with no punctuation, so "416-555-0100",
"(416) 555 0100" and "+1 416 555 0100" all find the same patient.
"""

import re

_NON_DIGITS = re.compile(r"\D")


class InvalidPhoneError(ValueError):
    """Raised when a value is not a ten-digit North American number."""


# strips punctuation and the country code; raises if not ten digits
def normalize_phone(value: str) -> str:
    digits = _NON_DIGITS.sub("", value)

    # a leading 1 is the North American country code, not part of the number
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]

    if len(digits) != 10:
        raise InvalidPhoneError("Enter a 10-digit phone number.")

    return digits


# only the digits, for searching by part of a number
def phone_digits(value: str) -> str:
    return _NON_DIGITS.sub("", value)
