from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.serializers import RegistrationSerializer
from apps.accounts.services.registration import (
    RegistrationEmailDeliveryError,
    RegistrationError,
    register_customer,
)


class RegistrationView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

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
