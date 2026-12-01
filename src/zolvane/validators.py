"""Field validators for Zolvane forms (Phase 4).

A validator is a callable ``(value) -> str | None``: it returns an error
message when the value is invalid, or ``None`` when it passes. Pass one
to an input's ``validate=`` parameter::

    import zolvane as ui

    name = page.text_input("Name", validate=ui.validators.required())
    email = page.text_input("Email", validate=ui.validators.email())

Validators receive the input's **coerced** value (a ``str`` for text-like
inputs, ``int``/``float`` for number inputs). They run on form submit for
every field of the form, and again on a field's ``change`` event once
that field has been validated, so errors clear as the user fixes them.

Most validators treat an empty value (``None`` or ``""``) as *absent*
and pass it — combine them with :func:`required` when a field is
mandatory. (A single ``validate=`` callable per input is the v1 model;
chain manually if you need several checks in one field.)
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

# A field validator: returns an error message, or None when valid.
Validator = Callable[[Any], str | None]

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _is_absent(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value == "")


def required(msg: str = "This field is required") -> Validator:
    """Fail when the value is missing or blank.

    ``None``, an empty or whitespace-only string, and an empty
    collection all count as missing.
    """

    def validate(value: Any) -> str | None:
        if value is None:
            return msg
        if isinstance(value, str) and not value.strip():
            return msg
        if isinstance(value, (list, tuple, dict, set)) and len(value) == 0:
            return msg
        return None

    return validate


def min_length(n: int, msg: str | None = None) -> Validator:
    """Fail when a string value is shorter than ``n`` characters."""
    message = msg if msg is not None else f"Must be at least {n} characters"

    def validate(value: Any) -> str | None:
        if _is_absent(value):
            return None
        try:
            length = len(value)
        except TypeError:
            return message
        return message if length < n else None

    return validate


def max_length(n: int, msg: str | None = None) -> Validator:
    """Fail when a string value is longer than ``n`` characters."""
    message = msg if msg is not None else f"Must be at most {n} characters"

    def validate(value: Any) -> str | None:
        if _is_absent(value):
            return None
        try:
            length = len(value)
        except TypeError:
            return message
        return message if length > n else None

    return validate


def email(msg: str = "Enter a valid email address") -> Validator:
    """Fail when the value is not a plausible email address.

    This is a deliberately simple shape check (``local@domain.tld``),
    not full RFC 5322 validation.
    """

    def validate(value: Any) -> str | None:
        if _is_absent(value):
            return None
        if not isinstance(value, str) or not _EMAIL_PATTERN.match(value.strip()):
            return msg
        return None

    return validate


def number_range(
    min: float | None = None,
    max: float | None = None,
    msg: str | None = None,
) -> Validator:
    """Fail when a numeric value falls outside ``[min, max]``.

    Either bound may be ``None`` (unbounded on that side). Non-numeric
    values fail. (The parameter names mirror the public API in the
    Phase 4 specification; they shadow the builtins only inside this
    small scope.)
    """
    if min is not None and max is not None and min > max:
        raise ValueError(f"number_range min must not exceed max: {min!r} > {max!r}")
    if msg is not None:
        message = msg
    elif min is not None and max is not None:
        message = f"Must be between {min} and {max}"
    elif min is not None:
        message = f"Must be at least {min}"
    else:
        message = f"Must be at most {max}"

    def validate(value: Any) -> str | None:
        if _is_absent(value):
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return message
        if min is not None and value < min:
            return message
        if max is not None and value > max:
            return message
        return None

    return validate
