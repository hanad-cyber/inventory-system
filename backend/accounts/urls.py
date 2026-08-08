from django.urls import path, re_path

from .views import (
    CashierLoginView,
    CsrfView,
    LoginView,
    LogoutView,
    MeView,
    PosLockView,
    RefreshView,
    SelfSecurityUpdateView,
    UserViewSet,
)

user_list = UserViewSet.as_view({"get": "list", "post": "create"})
user_detail = UserViewSet.as_view(
    {"get": "retrieve", "put": "update", "patch": "partial_update", "delete": "destroy"}
)
user_reset_password = UserViewSet.as_view({"post": "reset_password"})
user_reset_cashier_pin = UserViewSet.as_view({"post": "reset_cashier_pin"})

urlpatterns = [
    path("auth/csrf", CsrfView.as_view(), name="auth-csrf"),
    path("auth/login", LoginView.as_view(), name="auth-login"),
    path("auth/cashier-login", CashierLoginView.as_view(), name="auth-cashier-login"),
    path("auth/pos/lock", PosLockView.as_view(), name="auth-pos-lock"),
    path("auth/refresh", RefreshView.as_view(), name="auth-refresh"),
    path("auth/logout", LogoutView.as_view(), name="auth-logout"),
    path("auth/me", MeView.as_view(), name="auth-me"),
    path("auth/me/security", SelfSecurityUpdateView.as_view(), name="auth-me-security"),
    re_path(r"^users/?$", user_list, name="users-list"),
    re_path(r"^users/(?P<pk>[^/.]+)/reset-password/?$", user_reset_password, name="users-reset-password"),
    re_path(r"^users/(?P<pk>[^/.]+)/reset-cashier-pin/?$", user_reset_cashier_pin, name="users-reset-cashier-pin"),
    re_path(r"^users/(?P<pk>[^/.]+)/?$", user_detail, name="users-detail"),
]
