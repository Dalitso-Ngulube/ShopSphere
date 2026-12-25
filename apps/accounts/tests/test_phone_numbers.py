import pytest

from apps.accounts.phone_numbers import normalize_phone_number


def test_normalizes_zambian_local_number():
    assert normalize_phone_number("0971234567") == "+260971234567"


def test_normalizes_zambian_international_number():
    assert normalize_phone_number("+260971234567") == "+260971234567"


def test_accepts_valid_international_number():
    assert normalize_phone_number("+447911123456") == "+447911123456"


@pytest.mark.parametrize(
    "value",
    [
        "",
        "   ",
        "123",
        "not-a-phone-number",
    ],
)
def test_rejects_invalid_phone_numbers(value):
    with pytest.raises(ValueError):
        normalize_phone_number(value)


def test_rejects_non_string_value():
    with pytest.raises(ValueError):
        normalize_phone_number(None)


def test_rejects_phone_number_with_extension():
    with pytest.raises(ValueError):
        normalize_phone_number("+260971234567 ext. 123")
