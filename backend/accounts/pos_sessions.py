"""Server-backed POS terminal session helpers.

Normal account authentication is deliberately separate from a cashier's terminal
unlock.  The browser only receives a high-entropy opaque token; the database
stores an HMAC digest so a database leak cannot be replayed as a POS session.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F
from django.http import HttpRequest, HttpResponse
from django.utils import timezone

from .models import PosSession, UserRole
from .pin_security import verify_manager_approval_pin as verify_manager_approval_pin_with_lockout


def _token_digest(token: str) -> str:
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


@transaction.atomic
def create_pos_session(user) -> str:
    """Create and return an opaque POS token, replacing any prior terminal unlock."""

    # A cashier account represents one person. Serializing session creation on
    # that account prevents two concurrent logins from leaving two registers
    # unlocked under the same cashier identity.
    user = type(user).objects.select_for_update().get(pk=user.pk)
    now = timezone.now()
    PosSession.objects.filter(user=user, revoked_at__isnull=True).update(revoked_at=now)
    # The token has 384 bits of randomness. A collision is practically
    # impossible, but retrying keeps the unique database constraint definitive.
    for _ in range(3):
        token = secrets.token_urlsafe(48)
        try:
            PosSession.objects.create(
                user=user,
                token_digest=_token_digest(token),
                user_session_version=user.pos_session_version,
                last_activity_at=now,
                expires_at=now + timedelta(seconds=settings.POS_SESSION_MAX_AGE_SECONDS),
            )
            return token
        except IntegrityError:
            # A duplicate digest is the only expected error here. Do not hide
            # genuine database failures behind a retry loop.
            continue

    raise RuntimeError("Unable to create a unique POS session.")


def set_pos_session_cookie(response: HttpResponse, token: str) -> None:
    response.set_cookie(
        settings.POS_SESSION_COOKIE,
        token,
        max_age=settings.POS_SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=settings.JWT_COOKIE_SECURE,
        samesite=settings.JWT_COOKIE_SAMESITE,
        path=settings.POS_SESSION_COOKIE_PATH,
    )


def clear_pos_session_cookie(response: HttpResponse) -> None:
    response.delete_cookie(
        settings.POS_SESSION_COOKIE,
        path=settings.POS_SESSION_COOKIE_PATH,
        samesite=settings.JWT_COOKIE_SAMESITE,
    )


def revoke_pos_session_from_request(request: HttpRequest) -> None:
    """Revoke the browser's current terminal session, if it has one."""

    token = request.COOKIES.get(settings.POS_SESSION_COOKIE)
    if not token:
        return

    PosSession.objects.filter(
        token_digest=_token_digest(token),
        revoked_at__isnull=True,
    ).update(revoked_at=timezone.now())


def revoke_user_pos_sessions(user) -> None:
    """Immediately invalidate every terminal session for a changed account."""

    now = timezone.now()
    PosSession.objects.filter(user=user, revoked_at__isnull=True).update(revoked_at=now)
    # The version check makes a stale session fail even if a concurrent request
    # read it immediately before the revocation update.
    type(user).objects.filter(pk=user.pk).update(pos_session_version=F("pos_session_version") + 1)


def get_active_pos_session(request: HttpRequest, *, touch: bool = True):
    """Return ``(session, error_message)`` for the current POS terminal request."""

    token = request.COOKIES.get(settings.POS_SESSION_COOKIE)
    if not token:
        return None, "POS is locked. Sign in with your cashier PIN to continue."

    session = PosSession.objects.filter(token_digest=_token_digest(token)).first()
    if session is None:
        return None, "POS terminal session is invalid. Sign in with your cashier PIN again."

    user = request.user
    now = timezone.now()
    expired_by_idle_timeout = session.last_activity_at <= now - timedelta(
        seconds=settings.POS_SESSION_IDLE_TIMEOUT_SECONDS
    )

    if (
        session.user_id != user.id
        or session.revoked_at is not None
        or session.expires_at <= now
        or expired_by_idle_timeout
        or not user.is_active
        or user.role != UserRole.CASHIER
        or session.user_session_version != user.pos_session_version
    ):
        if session.revoked_at is None:
            PosSession.objects.filter(pk=session.pk, revoked_at__isnull=True).update(revoked_at=now)
        return None, "POS terminal session has expired or is no longer valid. Sign in with your cashier PIN again."

    if touch:
        PosSession.objects.filter(pk=session.pk, revoked_at__isnull=True).update(last_activity_at=now)
        session.last_activity_at = now
    return session, None


def verify_manager_approval_pin(manager, pin: str) -> bool:
    """Verify a manager PIN without exposing lockout state to the cashier."""

    return verify_manager_approval_pin_with_lockout(manager, pin).valid
