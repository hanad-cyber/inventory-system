from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from django_ratelimit.decorators import ratelimit
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from inventory.services import log_audit
from .models import ROLE_PERMISSIONS, User, UserRole
from .permissions import RequirePermission
from .serializers import (
    CashierLoginSerializer,
    LoginSerializer,
    UserCreateSerializer,
    UserSerializer,
    UserUpdateSerializer,
)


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


class LoginView(APIView):
    permission_classes = [permissions.AllowAny]

    @method_decorator(ratelimit(key="ip", rate="5/m", method="POST", block=True))
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data["email"].lower().strip()
        password = serializer.validated_data["password"]

        user = authenticate(request, email=email, password=password)
        if user is None or not user.is_active:
            return Response({"detail": "Invalid credentials"}, status=status.HTTP_401_UNAUTHORIZED)

        refresh = RefreshToken.for_user(user)
        refresh._user = user
        response = Response(UserSerializer(user).data)
        _set_auth_cookies(response, refresh)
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

        user = authenticate(request, email=email, password=password)
        
        if user is None:
            return Response({"detail": "Invalid email or password"}, status=status.HTTP_401_UNAUTHORIZED)
            
        if not user.is_active:
            return Response({"detail": "Account is disabled"}, status=status.HTTP_401_UNAUTHORIZED)

        # ── CRITICAL: Role Permission for POS ──
        # Allow Admin, Manager, and Cashier roles to access the POS terminal.
        allowed_pos_roles = {UserRole.ADMIN, UserRole.MANAGER, UserRole.CASHIER}
        if user.role not in allowed_pos_roles:
            return Response(
                {"detail": f"Your role ({user.get_role_display()}) does not have access to the POS terminal."},
                status=status.HTTP_403_FORBIDDEN
            )

        if not user.cashier_pin_hash:
            return Response(
                {"detail": "Cashier PIN is not configured for your account. Please set it in Settings."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from django.contrib.auth.hashers import check_password

        if not check_password(pin, user.cashier_pin_hash):
            return Response({"detail": "Invalid cashier PIN"}, status=status.HTTP_401_UNAUTHORIZED)

        refresh = RefreshToken.for_user(user)
        refresh._user = user
        response = Response({"user": UserSerializer(user).data})
        _set_auth_cookies(response, refresh)
        log_audit(user, "cashier_login", "User", user.id, {"email": user.email})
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
        if request.user.role != UserRole.ADMIN:
            target_role = request.data.get("role")
            if target_role in {UserRole.ADMIN, UserRole.MANAGER}:
                from rest_framework.exceptions import PermissionDenied
                raise PermissionDenied("You do not have permission to create Admin or Manager accounts.")
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        user = self.get_object()
        if request.user.role != UserRole.ADMIN:
            if user.role in {UserRole.ADMIN, UserRole.MANAGER}:
                from rest_framework.exceptions import PermissionDenied
                raise PermissionDenied("You do not have permission to modify Admin or Manager accounts.")
            target_role = request.data.get("role")
            if target_role in {UserRole.ADMIN, UserRole.MANAGER}:
                from rest_framework.exceptions import PermissionDenied
                raise PermissionDenied("You do not have permission to assign Admin or Manager roles.")
        return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        user = self.get_object()
        if request.user.role != UserRole.ADMIN:
            if user.role in {UserRole.ADMIN, UserRole.MANAGER}:
                from rest_framework.exceptions import PermissionDenied
                raise PermissionDenied("You do not have permission to modify Admin or Manager accounts.")
            target_role = request.data.get("role")
            if target_role in {UserRole.ADMIN, UserRole.MANAGER}:
                from rest_framework.exceptions import PermissionDenied
                raise PermissionDenied("You do not have permission to assign Admin or Manager roles.")
        return super().partial_update(request, *args, **kwargs)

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

        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["get"], permission_classes=[permissions.IsAuthenticated])
    def me(self, request):
        return Response(UserSerializer(request.user).data)
