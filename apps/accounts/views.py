from contextlib import suppress

from django.conf import settings
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.serializers import (
    EmailVerificationSerializer,
    LoginSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    RegistrationSerializer,
)
from apps.accounts.services.authentication import (
    AuthenticationError,
    LoginThrottledError,
    authenticate_customer,
)
from apps.accounts.services.email_verification import verify_email_token
from apps.accounts.services.password_reset import (
    PasswordResetError,
    confirm_password_reset,
    request_password_reset,
)
from apps.accounts.services.registration import (
    RegistrationEmailDeliveryError,
    RegistrationError,
    register_customer,
)
from apps.accounts.services.tokens import (
    RefreshTokenError,
    issue_token_pair,
    revoke_refresh_token,
    rotate_refresh_token,
)


def has_trusted_cookie_request(request):
    """Check the Origin and custom CSRF header for cookie-setting requests."""
    origin = request.headers.get("Origin")
    csrf_header = request.headers.get("X-Refresh-CSRF")

    return origin in settings.REFRESH_TOKEN_ALLOWED_ORIGINS and csrf_header == "1"


class EmailVerificationView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "email_verification"

    def post(self, request):
        serializer = EmailVerificationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        verified = verify_email_token(serializer.validated_data["token"])

        if not verified:
            return Response(
                {"detail": "Invalid or expired verification token."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {"detail": "Email address verified successfully."},
            status=status.HTTP_200_OK,
        )


class RegistrationView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "registration"

    def post(self, request):
        serializer = RegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            user = register_customer(**serializer.validated_data)

        except RegistrationEmailDeliveryError as exc:
            return Response(
                {
                    "detail": str(exc),
                    "email": serializer.validated_data["email"],
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        except RegistrationError as exc:
            return Response(
                {"detail": exc.args[0]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "detail": (
                    "Registration successful. " "Check your email for a verification message."
                ),
                "email": user.email,
            },
            status=status.HTTP_201_CREATED,
        )


class PasswordResetRequestView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "password_reset"

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        request_password_reset(
            serializer.validated_data["email"],
        )

        # Deliberately identical for existing and nonexistent accounts.
        return Response(
            {
                "detail": (
                    "If an account exists with that email address, "
                    "password-reset instructions will be sent."
                )
            },
            status=status.HTTP_200_OK,
        )


class PasswordResetConfirmView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "password_reset_confirm"

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            confirm_password_reset(
                token=serializer.validated_data["token"],
                new_password=serializer.validated_data["new_password"],
            )
        except PasswordResetError as exc:
            return Response(
                {"detail": exc.args[0]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {"detail": "Your password has been reset successfully."},
            status=status.HTTP_200_OK,
        )


class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        if not has_trusted_cookie_request(request):
            return Response(
                {"detail": "Invalid request origin."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        ip_address = request.META.get("REMOTE_ADDR", "")

        try:
            user = authenticate_customer(
                email=serializer.validated_data["email"],
                password=serializer.validated_data["password"],
                ip_address=ip_address,
            )

        except LoginThrottledError:
            return Response(
                {"detail": "Invalid email or password."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        except AuthenticationError:
            return Response(
                {"detail": "Invalid email or password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        token_pair = issue_token_pair(user)

        response = Response(
            {
                "access": token_pair.access_token,
                "token_type": "Bearer",
                "expires_in": token_pair.access_expires_in,
            },
            status=status.HTTP_200_OK,
        )

        response.set_cookie(
            key=settings.REFRESH_TOKEN_COOKIE_NAME,
            value=token_pair.refresh_token,
            max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
            path=settings.REFRESH_TOKEN_COOKIE_PATH,
            secure=settings.REFRESH_TOKEN_COOKIE_SECURE,
            httponly=settings.REFRESH_TOKEN_COOKIE_HTTPONLY,
            samesite=settings.REFRESH_TOKEN_COOKIE_SAMESITE,
        )

        return response


class RefreshTokenView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "refresh"

    def post(self, request):
        # Explicit CSRF protection for this cookie-authenticated endpoint.
        if not has_trusted_cookie_request(request):
            return Response(
                {"detail": "Invalid request origin."},
                status=status.HTTP_403_FORBIDDEN,
            )

        raw_token = request.COOKIES.get(settings.REFRESH_TOKEN_COOKIE_NAME)

        if not raw_token:
            return Response(
                {"detail": "Authentication session is invalid or expired."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        try:
            token_pair = rotate_refresh_token(raw_token)
        except RefreshTokenError:
            response = Response(
                {"detail": "Authentication session is invalid or expired."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
            self._clear_refresh_cookie(response)
            return response

        response = Response(
            {
                "access": token_pair.access_token,
                "token_type": "Bearer",
                "expires_in": token_pair.access_expires_in,
            },
            status=status.HTTP_200_OK,
        )

        self._set_refresh_cookie(response, token_pair.refresh_token)
        return response

    @staticmethod
    def _set_refresh_cookie(response, refresh_token):
        response.set_cookie(
            key=settings.REFRESH_TOKEN_COOKIE_NAME,
            value=refresh_token,
            max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
            path=settings.REFRESH_TOKEN_COOKIE_PATH,
            secure=settings.REFRESH_TOKEN_COOKIE_SECURE,
            httponly=settings.REFRESH_TOKEN_COOKIE_HTTPONLY,
            samesite=settings.REFRESH_TOKEN_COOKIE_SAMESITE,
        )

    @staticmethod
    def _clear_refresh_cookie(response):
        response.set_cookie(
            key=settings.REFRESH_TOKEN_COOKIE_NAME,
            value="",
            max_age=0,
            path=settings.REFRESH_TOKEN_COOKIE_PATH,
            secure=settings.REFRESH_TOKEN_COOKIE_SECURE,
            httponly=settings.REFRESH_TOKEN_COOKIE_HTTPONLY,
            samesite=settings.REFRESH_TOKEN_COOKIE_SAMESITE,
        )


class LogoutView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        # Explicit CSRF protection for this cookie-authenticated endpoint.
        if not has_trusted_cookie_request(request):
            return Response(
                {"detail": "Invalid request origin."},
                status=status.HTTP_403_FORBIDDEN,
            )

        raw_token = request.COOKIES.get(settings.REFRESH_TOKEN_COOKIE_NAME)

        if raw_token:
            # Logout remains successful even if the session is
            # already invalid, expired, or revoked.
            with suppress(RefreshTokenError):
                revoke_refresh_token(raw_token)

        response = Response(
            {"detail": "Logged out successfully."},
            status=status.HTTP_200_OK,
        )

        RefreshTokenView._clear_refresh_cookie(response)

        return response
