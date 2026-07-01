"""
Shared date/time parsing utilities.

Centralizes date coercion logic used by analytics, reports, and other modules.
"""

from datetime import date, datetime, time

from django.utils import timezone
from rest_framework import exceptions


def coerce_datetime(value: str | None, *, end: bool = False):
    """
    Parse a date or datetime string into a timezone-aware datetime.

    Args:
        value: A date string (e.g. '2026-01-15') or ISO datetime string.
        end: If True and only a date is given, returns end of that day (23:59:59).

    Returns:
        A timezone-aware datetime, or None if value is empty.

    Raises:
        ValidationError: If the value cannot be parsed.
    """
    if not value:
        return None

    normalized = value.strip().replace("Z", "+00:00")
    try:
        if "T" in normalized or " " in normalized:
            parsed = datetime.fromisoformat(normalized)
        else:
            parsed_date = date.fromisoformat(normalized)
            parsed = datetime.combine(parsed_date, time.max if end else time.min)
    except ValueError as exc:
        raise exceptions.ValidationError({"detail": f"Invalid date value: {value}"}) from exc

    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, timezone.get_current_timezone())

    return parsed


def resolve_date_window(request, *, default_start=None, default_end=None):
    """
    Extract and validate start_date/end_date query params from a request.

    Args:
        request: The DRF request object.
        default_start: Default start datetime if not provided.
        default_end: Default end datetime if not provided.

    Returns:
        Tuple of (start_datetime, end_datetime).

    Raises:
        ValidationError: If start_date is after end_date.
    """
    start = coerce_datetime(request.query_params.get("start_date")) or default_start
    end = coerce_datetime(request.query_params.get("end_date"), end=True) or default_end

    if start and end and start > end:
        raise exceptions.ValidationError({"detail": "start_date cannot be after end_date."})

    return start, end
