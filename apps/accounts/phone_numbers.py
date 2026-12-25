import phonenumbers
from phonenumbers import NumberParseException


def normalize_phone_number(value: str) -> str:
    """
    Validate and normalize a phone number to E.164 format.

    Local numbers are interpreted as Zambian numbers.
    International numbers are interpreted using their country code.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError("A phone number is required.")

    try:
        parsed_number = phonenumbers.parse(value.strip(), "ZM")
    except NumberParseException as exc:
        raise ValueError("Enter a valid phone number.") from exc

    if parsed_number.extension:
        raise ValueError("Phone numbers with extensions are not supported.")

    if not phonenumbers.is_valid_number(parsed_number):
        raise ValueError("Enter a valid phone number.")

    return phonenumbers.format_number(
        parsed_number,
        phonenumbers.PhoneNumberFormat.E164,
    )
