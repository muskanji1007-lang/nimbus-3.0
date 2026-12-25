from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .serializers import (
    RegistrationCreateSerializer,
    RegistrationResponseSerializer,
    RequestOTPSerializer,
    VerificationSessionSerializer,
    VerifyOTPSerializer,
)
from .services.email import EmailDeliveryError
from .services.registration import (
    RegistrationServiceError,
    create_registration,
)
from .services.verification import (
    OTPServiceError,
    request_otp,
    resend_otp,
    verify_otp,
)


class OTPAPIView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]

    @staticmethod
    def service_error_response(error):
        return Response(
            {"detail": error.detail},
            status=error.status_code,
        )

    @staticmethod
    def email_error_response():
        return Response(
            {"detail": "Verification email could not be sent. Please try again later."},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class RequestOTPView(OTPAPIView):
    throttle_scope = "otp_request"

    def post(self, request):
        serializer = RequestOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            challenge = request_otp(serializer.validated_data["email"])
        except OTPServiceError as error:
            return self.service_error_response(error)
        except EmailDeliveryError:
            return self.email_error_response()

        return Response(
            {
                "detail": (
                    "If the address can receive email, "
                    "a verification message has been accepted for delivery."
                ),
                "verification_session_id": str(challenge.session_id),
                "expires_at": challenge.expires_at,
            },
            status=status.HTTP_202_ACCEPTED,
        )


class ResendOTPView(OTPAPIView):
    throttle_scope = "otp_resend"

    def post(self, request):
        serializer = VerificationSessionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            challenge = resend_otp(
                serializer.validated_data["verification_session_id"]
            )
        except OTPServiceError as error:
            return self.service_error_response(error)
        except EmailDeliveryError:
            return self.email_error_response()

        return Response(
            {
                "detail": (
                    "A new verification message has been "
                    "accepted for delivery."
                ),
                "verification_session_id": str(challenge.session_id),
                "expires_at": challenge.expires_at,
            },
            status=status.HTTP_200_OK,
        )


class VerifyOTPView(OTPAPIView):
    throttle_scope = "otp_verify"

    def post(self, request):
        serializer = VerifyOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            challenge = verify_otp(
                serializer.validated_data["verification_session_id"],
                serializer.validated_data["otp"],
            )
        except OTPServiceError as error:
            return self.service_error_response(error)

        return Response(
            {
                "detail": "Email verified successfully.",
                "verified": True,
                "verification_session_id": str(challenge.session_id),
            },
            status=status.HTTP_200_OK,
        )


class CreateRegistrationView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "registration_create"

    def post(self, request):
        serializer = RegistrationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            registration = create_registration(serializer.validated_data)
        except RegistrationServiceError as error:
            return Response(
                {"detail": error.detail},
                status=error.status_code,
            )

        response_status = RegistrationResponseSerializer(registration).data
        return Response(
            {
                "detail": "Registration created successfully.",
                **response_status,
            },
            status=status.HTTP_201_CREATED,
        )
