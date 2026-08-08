from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.hashers import make_password
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from django_ratelimit.decorators import ratelimit
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from inventory.services import log_audit
from .models import ROLE_PERMISSIONS, User, UserRole
from .permissions import RequirePermission
from .pin_security import verify_cashier_terminal_pin
from .pos_sessions import (
    clear_pos_session_cookie,
    create_pos_session,
    revoke_pos_session_from_request,
    set_pos_session_cookie,
)
from .serializers import (
    CashierLoginSerializer,
    LoginSerializer,
    SelfSecurityUpdateSerializer,
    UserCreateSerializer,
    UserSerializer,
    UserUpdateSerializer,
    PasswordResetSerializer,
    CashierPinResetSerializer,
)


def _verify_login(email, password, request):
    """Only disclose inactivity after a correct password was supplied."""
    user = User.objects.filter(email__iexact=email.strip()).first()
    if user and user.check_password(password):
        return user
    return None


def _revoke_user_refresh_tokens(user):
    """Invalidate every renewable JWT session for a security-changed account."""
    for token in OutstandingToken.objects.filter(user=user).iterator():
        BlacklistedToken.objects.get_or_create(token=token)


def _can_manage(actor, target):
    return actor.role == UserRole.ADMIN or (actor.role == UserRole.MANAGER and target.role in {UserRole.CLERK, UserRole.CASHIER})


def _set_auth_cookies(response, refresh):
    user = getattr(refresh, "_user", None)
    if user is not None:
        refresh["role"] = user.role
        refresh["permissions"] = ROLE_PERMISSIONS.get(user.role, [])
    access = refresh.access_token
    response.set_cookie(
        settings.JWT_COOKIE_ACCESS,
        str(access),
        httponly=settings.JWT_COOKIE_HTTPONLY,
        secure=settings.JWT_COOKIE_SECURE,
        samesite=settings.JWT_COOKIE_SAMESITE,
        max_age=int(access.lifetime.total_seconds()),
    )
    response.set_cookie(
        settings.JWT_COOKIE_REFRESH,
        str(refresh),
        httponly=settings.JWT_COOKIE_HTTPONLY,
        secure=settings.JWT_COOKIE_SECURE,
        samesite=settings.JWT_COOKIE_SAMESITE,
        max_age=int(refresh.lifetime.total_seconds()),
    )


def _clear_auth_cookies(response):
    response.delete_cookie(settings.JWT_COOKIE_ACCESS)
    response.delete_cookie(settings.JWT_COOKIE_REFRESH)
    clear_pos_session_cookie(response)


class LoginView(APIView):
    permission_classes = [permissions.AllowAny]

    @method_decorator(ratelimit(key="ip", rate="5/m", method="POST", block=True))
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data["email"].lower().strip()
        password = serializer.validated_data["password"]

        user = _verify_login(email, password, request)
        if user is None:
            return Response({"detail": "Invalid email or password."}, status=status.HTTP_401_UNAUTHORIZED)
        if not user.is_active:
            return Response({"detail": "Account inactive. Contact your manager or administrator."}, status=status.HTTP_403_FORBIDDEN)

        # A standard workspace login must never unlock a cash register.
        # Clear any stale terminal cookie as well, which matters on a shared PC.
        if user.role == UserRole.CASHIER:
            revoke_pos_session_from_request(request)
            response = Response(
                {"detail": "Cashiers must use cashier terminal login with their PIN."},
                status=status.HTTP_403_FORBIDDEN,
            )
            _clear_auth_cookies(response)
            return response

        revoke_pos_session_from_request(request)

        refresh = RefreshToken.for_user(user)
        refresh._user = user
        response = Response(UserSerializer(user).data)
        _set_auth_cookies(response, refresh)
        clear_pos_session_cookie(response)
        log_audit(user, "user_login", "User", user.id, {"email": user.email})
        return response


class CashierLoginView(APIView):
    permission_classes = [permissions.AllowAny]

    @method_decorator(ratelimit(key="ip", rate="5/m", method="POST", block=True))
    def post(self, request):
        serializer = CashierLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data["email"].lower().strip()
        password = serializer.validated_data["password"]
        pin = serializer.validated_data["pin"]

        user = _verify_login(email, password, request)
        if user is None:
            return Response({"detail": "Invalid email or password."}, status=status.HTTP_401_UNAUTHORIZED)
        if not user.is_active:
            return Response({"detail": "Account inactive. Contact your manager or administrator."}, status=status.HTTP_403_FORBIDDEN)

        # ── CRITICAL: Role Permission for POS ──
        # The POS terminal is deliberately cashier-only. Managers approve
        # exceptions through their separate manager workflow.
        if user.role != UserRole.CASHIER:
            return Response(
                {"detail": "Only cashier accounts can sign in to a POS terminal."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if not user.cashier_pin_hash:
            return Response(
                {"detail": "Cashier PIN is not configured for your account. Please set it in Settings."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        pin_verification = verify_cashier_terminal_pin(user, pin)
        if pin_verification.locked:
            return Response(
                {"detail": "Cashier PIN is temporarily locked. Try again later or contact an administrator."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        if not pin_verification.valid:
            return Response({"detail": "Incorrect cashier PIN."}, status=status.HTTP_401_UNAUTHORIZED)

        # Replace any terminal unlock already held by this browser. This is
        # essential on a shared register and prevents session fixation.
        revoke_pos_session_from_request(request)
        pos_session_token = create_pos_session(user)
        refresh = RefreshToken.for_user(user)
        refresh._user = user
        response = Response({"user": UserSerializer(user).data})
        _set_auth_cookies(response, refresh)
        set_pos_session_cookie(response, pos_session_token)
        log_audit(user, "pos_session_started", "User", user.id, {"email": user.email})
        return response


class PosLockView(APIView):
    """Lock only the current POS terminal, leaving normal account access intact."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        revoke_pos_session_from_request(request)
        response = Response({"detail": "POS terminal locked"})
        clear_pos_session_cookie(response)
        log_audit(request.user, "pos_session_locked", "User", request.user.id, {"email": request.user.email})
        return response


class CsrfView(APIView):
    permission_classes = [permissions.AllowAny]

    @method_decorator(ensure_csrf_cookie)
    def get(self, request):
        return Response({"detail": "CSRF cookie set"})


class RefreshView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        token_value = request.COOKIES.get(settings.JWT_COOKIE_REFRESH) or request.data.get("refresh")
        if not token_value:
            return Response({"detail": "Refresh token missing"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            refresh = RefreshToken(token_value)
            user = get_user_model().objects.get(id=refresh["user_id"])
            if not user.is_active:
                return Response({"detail": "Invalid refresh token"}, status=status.HTTP_401_UNAUTHORIZED)
            new_refresh = RefreshToken.for_user(user)
            new_refresh._user = user

            if settings.SIMPLE_JWT.get("BLACKLIST_AFTER_ROTATION"):
                try:
                    refresh.blacklist()
                except Exception:
                    return Response(
                        {"detail": "Could not rotate refresh token safely. Please log in again."},
                        status=status.HTTP_401_UNAUTHORIZED,
                    )

            response = Response({"detail": "Token refreshed"})
            _set_auth_cookies(response, new_refresh)
            return response
        except Exception:
            return Response({"detail": "Invalid refresh token"}, status=status.HTTP_401_UNAUTHORIZED)


class LogoutView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        user = request.user
        revoke_pos_session_from_request(request)
        token_value = request.COOKIES.get(settings.JWT_COOKIE_REFRESH) or request.data.get("refresh")
        if token_value:
            try:
                RefreshToken(token_value).blacklist()
            except Exception:
                pass
        response = Response({"detail": "Logged out"})
        _clear_auth_cookies(response)
        log_audit(user, "user_logout", "User", user.id, {"email": user.email})
        return response


class MeView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)


class SelfSecurityUpdateView(APIView):
    """Allow a user to rotate only their own password and manager PIN."""

    permission_classes = [permissions.IsAuthenticated]

    def _update_security(self, request):
        serializer = SelfSecurityUpdateSerializer(data=request.data, context={"user": request.user})
        serializer.is_valid(raise_exception=True)
        password_changed = "new_password" in serializer.validated_data
        approval_pin_changed = "approval_pin" in serializer.validated_data

        with transaction.atomic():
            user = serializer.save()
            log_audit(
                user,
                "user_security_updated",
                "User",
                user.id,
                {
                    "password_changed": password_changed,
                    "approval_pin_changed": approval_pin_changed,
                },
            )

        return Response(UserSerializer(user).data)

    def post(self, request):
        return self._update_security(request)

    def patch(self, request):
        return self._update_security(request)


class UserViewSet(viewsets.ModelViewSet):
    queryset = User.objects.all().order_by("-created_at")
    permission_classes = [RequirePermission]
    required_permission = "manage_users"
    search_fields = ["email", "username", "first_name", "last_name", "role"]
    ordering_fields = ["created_at", "email", "role"]

    def get_serializer_class(self):
        if self.action == "create":
            return UserCreateSerializer
        if self.action in {"update", "partial_update"}:
            return UserUpdateSerializer
        return UserSerializer

    def get_permissions(self):
        if self.action == "me":
            return [permissions.IsAuthenticated()]
        return super().get_permissions()

    def create(self, request, *args, **kwargs):
        target_role = request.data.get("role")
        if request.user.role == UserRole.MANAGER and target_role not in {UserRole.CLERK, UserRole.CASHIER}:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Managers can create Clerk and Cashier accounts only.")
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        user = self.get_object()
        was_active = user.is_active
        if request.user.role != UserRole.ADMIN:
            if not _can_manage(request.user, user):
                from rest_framework.exceptions import PermissionDenied
                raise PermissionDenied("You do not have permission to modify Admin or Manager accounts.")
            target_role = request.data.get("role")
            if target_role in {UserRole.ADMIN, UserRole.MANAGER}:
                from rest_framework.exceptions import PermissionDenied
                raise PermissionDenied("You do not have permission to assign Admin or Manager roles.")
        response = super().update(request, *args, **kwargs)
        user.refresh_from_db(fields=["is_active", "role"])
        if "is_active" in request.data and user.is_active != was_active:
            if not user.is_active:
                _revoke_user_refresh_tokens(user)
            log_audit(request.user, "user_activated" if user.is_active else "user_deactivated", "User", user.id, {"target_role": user.role})
        return response

    def partial_update(self, request, *args, **kwargs):
        kwargs["partial"] = True
        return self.update(request, *args, **kwargs)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        user = self.get_object()

        if request.user.id == user.id:
            return Response(
                {"detail": "You cannot delete your own account from this screen."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if request.user.role != UserRole.ADMIN:
            if user.role in {UserRole.ADMIN, UserRole.MANAGER}:
                from rest_framework.exceptions import PermissionDenied
                raise PermissionDenied("You do not have permission to delete Admin or Manager accounts.")

        user.is_active = False
        user.save(update_fields=["is_active", "updated_at"])
        _revoke_user_refresh_tokens(user)
        log_audit(request.user, "user_deactivated", "User", user.id, {"target_role": user.role})

        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["get"], permission_classes=[permissions.IsAuthenticated])
    def me(self, request):
        return Response(UserSerializer(request.user).data)

    @action(detail=True, methods=["post"], url_path="reset-password")
    def reset_password(self, request, pk=None):
        target = self.get_object()
        if not _can_manage(request.user, target):
            return Response({"detail": "You do not have permission to reset this password."}, status=status.HTTP_403_FORBIDDEN)
        serializer = PasswordResetSerializer(data=request.data, context={"user": target})
        serializer.is_valid(raise_exception=True)
        target.set_password(serializer.validated_data["password"])
        target.save()
        _revoke_user_refresh_tokens(target)
        log_audit(request.user, "user_password_reset", "User", target.id, {"target_role": target.role})
        return Response(UserSerializer(target).data)

    @action(detail=True, methods=["post"], url_path="reset-cashier-pin")
    def reset_cashier_pin(self, request, pk=None):
        target = self.get_object()
        if target.role != UserRole.CASHIER or not _can_manage(request.user, target):
            return Response({"detail": "You do not have permission to reset this cashier PIN."}, status=status.HTTP_403_FORBIDDEN)
        serializer = CashierPinResetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        target.cashier_pin_hash = make_password(serializer.validated_data["pin"])
        target.save()
        log_audit(request.user, "cashier_pin_reset", "User", target.id, {"target_role": target.role})
        return Response(UserSerializer(target).data)
