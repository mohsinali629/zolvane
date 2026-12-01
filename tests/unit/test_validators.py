"""Unit tests for zolvane.validators."""

import pytest

from zolvane import validators


def test_required() -> None:
    validate = validators.required()
    assert validate(None) == "This field is required"
    assert validate("") == "This field is required"
    assert validate("   ") == "This field is required"
    assert validate([]) == "This field is required"
    assert validate("Ada") is None
    assert validate(0) is None
    assert validators.required(msg="Needed")("") == "Needed"


def test_min_and_max_length() -> None:
    assert validators.min_length(3)("ab") == "Must be at least 3 characters"
    assert validators.min_length(3)("abc") is None
    assert validators.min_length(3)("") is None  # absent passes; required() is separate
    assert validators.min_length(3)(None) is None
    assert validators.max_length(3)("abcd") == "Must be at most 3 characters"
    assert validators.max_length(3)("abc") is None
    assert validators.min_length(2, msg="too short")("a") == "too short"


def test_email() -> None:
    validate = validators.email()
    assert validate("ada@example.com") is None
    assert validate("not-an-email") == "Enter a valid email address"
    assert validate("missing@tld") == "Enter a valid email address"
    assert validate("two words@example.com") == "Enter a valid email address"
    assert validate("") is None
    assert validate(None) is None
    assert validate(42) == "Enter a valid email address"


def test_number_range() -> None:
    validate = validators.number_range(0, 120)
    assert validate(0) is None
    assert validate(120) is None
    assert validate(-1) == "Must be between 0 and 120"
    assert validate(121) == "Must be between 0 and 120"
    assert validate("abc") == "Must be between 0 and 120"
    assert validate(True) == "Must be between 0 and 120"
    assert validate(None) is None
    assert validators.number_range(min=5)(3) == "Must be at least 5"
    assert validators.number_range(max=5)(7) == "Must be at most 5"
    with pytest.raises(ValueError):
        validators.number_range(10, 5)
