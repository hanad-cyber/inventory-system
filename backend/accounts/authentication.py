from django.conf import settings
from rest_framework.authentication import CSRFCheck
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed


def _enforce_csrf(request):
    check = CSRFCheck(lambda req: None)
    check.process_request(request)
    reason = check.process_view(request, None, (), {})
    if reason:
        raise AuthenticationFailed("CSRF verification failed")


class CookieJWTAuthentication(JWTAuthentication):
    def authenticate(self, request):
        header = self.get_header(request)
        raw_token = None
        token_from_cookie = False
        if header is not None:
            raw_token = self.get_raw_token(header)

        if raw_token is None:
            raw_token = request.COOKIES.get(settings.JWT_COOKIE_ACCESS)
            token_from_cookie = raw_token is not None

        if raw_token is None:
            return None

        if token_from_cookie and request.method not in {"GET", "HEAD", "OPTIONS", "TRACE"}:
            _enforce_csrf(request)

        validated_token = self.get_validated_token(raw_token)
        user = self.get_user(validated_token)
        if not user.is_active:
            raise AuthenticationFailed("User is inactive")
        return user, validated_token
