"""Database-backed verification and lockout for account PIN factors.

The state is kept on the user row and updated while that row is locked.  That
makes the failure limit authoritative across web workers and application
instances, unlike an in-memory cache-based throttle.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password
from django.db import transaction
from django.utils import timezone

from .models import User, UserRole


@dataclass(frozen=True)
class PinVerificationResult:
    valid: bool
    locked: bool = False


def _pin_failure_limit() -> int:
    return int(settings.PIN_FAILURE_LIMIT)


def _pin_lockout_seconds() -> int:
    return int(settings.PIN_LOCKOUT_SECONDS)


def _write_lockout_state(user, *, failures_field: str, locked_until_field: str, failures: int, locked_until) -> None:
    type(user).objects.filter(pk=user.pk).update(
        **{
            failures_field: failures,
            locked_until_field: locked_until,
        }
    )


@transaction.atomic
def _verify_pin(
    user,
    pin: str,
    *,
    required_role: str,
    pin_hash_field: str,
    failures_field: str,
    locked_until_field: str,
) -> PinVerificationResult:
    """Verify one PIN factor and atomically apply its failure policy."""

    try:
        account = User.objects.select_for_update().get(pk=user.pk)
    except User.DoesNotExist:
        return PinVerificationResult(valid=False)

    if not account.is_active or account.role != required_role:
        return PinVerificationResult(valid=False)

    now = timezone.now()
    locked_until = getattr(account, locked_until_field)
    if locked_until and locked_until > now:
        return PinVerificationResult(valid=False, locked=True)

    # A completed lock period starts a fresh failure window.  Do this in the
    # same transaction as the next PIN check so concurrent requests cannot
    # race the counter back into an unlocked state.
    failures = 0 if locked_until else getattr(account, failures_field)
    pin_hash = getattr(account, pin_hash_field)

    if not pin_hash:
        if locked_until or getattr(account, failures_field):
            _write_lockout_state(
                account,
                failures_field=failures_field,
                locked_until_field=locked_until_field,
                failures=0,
                locked_until=None,
            )
        return PinVerificationResult(valid=False)

    if check_password(pin, pin_hash):
        if locked_until or getattr(account, failures_field):
            _write_lockout_state(
                account,
                failures_field=failures_field,
                locked_until_field=locked_until_field,
                failures=0,
                locked_until=None,
            )
        return PinVerificationResult(valid=True)

    failures += 1
    next_locked_until = None
    if failures >= _pin_failure_limit():
        next_locked_until = now + timedelta(seconds=_pin_lockout_seconds())

    _write_lockout_state(
        account,
        failures_field=failures_field,
        locked_until_field=locked_until_field,
        failures=failures,
        locked_until=next_locked_until,
    )
    return PinVerificationResult(valid=False, locked=next_locked_until is not None)


def verify_cashier_terminal_pin(user, pin: str) -> PinVerificationResult:
    """Verify a cashier's terminal PIN under the shared account lockout."""

    return _verify_pin(
        user,
        pin,
        required_role=UserRole.CASHIER,
        pin_hash_field="cashier_pin_hash",
        failures_field="cashier_pin_failed_attempts",
        locked_until_field="cashier_pin_locked_until",
    )


def verify_manager_approval_pin(user, pin: str) -> PinVerificationResult:
    """Verify a manager's discount-approval PIN under the shared lockout."""

    return _verify_pin(
        user,
        pin,
        required_role=UserRole.MANAGER,
        pin_hash_field="approval_pin_hash",
        failures_field="approval_pin_failed_attempts",
        locked_until_field="approval_pin_locked_until",
    )
