import json
import logging
from time import perf_counter
from uuid import UUID, uuid4

from django.db import DatabaseError
from rest_framework import status
from rest_framework.exceptions import APIException, Throttled
from rest_framework.exceptions import ValidationError as DRFValidationError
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

logger = logging.getLogger(__name__)


def _request_id_from(request):
    candidate = request.headers.get("X-Request-ID", "")
    try:
        parsed = UUID(candidate)
    except (AttributeError, TypeError, ValueError):
        return str(uuid4())

    if str(parsed) != candidate.lower():
        return str(uuid4())
    return str(parsed)


def _log_event(level, event, request_id, **fields):
    message = json.dumps(
        {
            "event": event,
            "request_id": request_id,
            **fields,
        },
        separators=(",", ":"),
    )
    getattr(logger, level)(message)


def _exception_category(error):
    if isinstance(error, DatabaseError):
        return "database_error"
    if isinstance(error, Throttled):
        return "rate_limited"
    if isinstance(error, DRFValidationError):
        return "validation_error"
    if isinstance(error, APIException):
        return "api_error"
    return "unhandled_error"


class OTPAPIView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]

    def initial(self, request, *args, **kwargs):
        self.request_id = _request_id_from(request)
        self.request_started_at = perf_counter()
        _log_event(
            "info",
            "otp.request_received",
            self.request_id,
            operation=self.throttle_scope,
        )
        return super().initial(request, *args, **kwargs)

    def validate_serializer(self, serializer):
        validation_started_at = perf_counter()
        try:
            serializer.is_valid(raise_exception=True)
        except DRFValidationError:
            _log_event(
                "warning",
                "otp.validation_completed",
                self.request_id,
                outcome="invalid",
                elapsed_ms=round(
                    (perf_counter() - validation_started_at) * 1000
                ),
            )
            raise

        _log_event(
            "info",
            "otp.validation_completed",
            self.request_id,
            outcome="valid",
            elapsed_ms=round(
                (perf_counter() - validation_started_at) * 1000
            ),
        )

    def handle_exception(self, exc):
        category = _exception_category(exc)
        level = (
            "error"
            if category in {"database_error", "unhandled_error"}
            else "warning"
        )
        fields: dict[str, str | int] = {"error_category": category}
        request_started_at = getattr(self, "request_started_at", None)
        if request_started_at is not None:
            fields["request_elapsed_ms"] = round(
                (perf_counter() - request_started_at) * 1000
            )
        event = (
            "otp.database_failed"
            if isinstance(exc, DatabaseError)
            else "otp.request_exception"
        )
        if isinstance(exc, DatabaseError):
            fields["operation"] = self.throttle_scope
        _log_event(
            level,
            event,
            getattr(self, "request_id", None) or str(uuid4()),
            **fields,
        )
        return super().handle_exception(exc)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(
            request,
            response,
            *args,
            **kwargs,
        )
        request_id = getattr(self, "request_id", None)
        request_started_at = getattr(self, "request_started_at", None)
        if request_id is not None and request_started_at is not None:
            _log_event(
                "info",
                "otp.request_completed",
                request_id,
                http_status=response.status_code,
                elapsed_ms=round(
                    (perf_counter() - request_started_at) * 1000
                ),
            )
        return response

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
        self.validate_serializer(serializer)

        try:
            challenge = request_otp(
                serializer.validated_data["email"],
                request_id=self.request_id,
            )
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
        self.validate_serializer(serializer)

        try:
            challenge = resend_otp(
                serializer.validated_data["verification_session_id"],
                request_id=self.request_id,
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
        self.validate_serializer(serializer)

        try:
            challenge = verify_otp(
                serializer.validated_data["verification_session_id"],
                serializer.validated_data["otp"],
                request_id=self.request_id,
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

    def initial(self, request, *args, **kwargs):
        self.request_id = _request_id_from(request)
        self.request_started_at = perf_counter()
        _log_event(
            "info",
            "registration.request_received",
            self.request_id,
            operation=self.throttle_scope,
        )
        return super().initial(request, *args, **kwargs)

    def handle_exception(self, exc):
        category = _exception_category(exc)
        level = (
            "error"
            if category in {"database_error", "unhandled_error"}
            else "warning"
        )
        request_started_at = getattr(self, "request_started_at", None)
        fields: dict[str, str | int] = {"error_category": category}
        if request_started_at is not None:
            fields["request_elapsed_ms"] = round(
                (perf_counter() - request_started_at) * 1000
            )
        _log_event(
            level,
            "registration.request_exception",
            getattr(self, "request_id", None) or str(uuid4()),
            **fields,
        )
        return super().handle_exception(exc)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(
            request,
            response,
            *args,
            **kwargs,
        )
        request_id = getattr(self, "request_id", None)
        request_started_at = getattr(self, "request_started_at", None)
        if request_id is not None and request_started_at is not None:
            _log_event(
                "info",
                "registration.request_completed",
                request_id,
                http_status=response.status_code,
                elapsed_ms=round(
                    (perf_counter() - request_started_at) * 1000
                ),
            )
        return response

    def post(self, request):
        serializer = RegistrationCreateSerializer(data=request.data)
        validation_started_at = perf_counter()
        try:
            serializer.is_valid(raise_exception=True)
        except DRFValidationError:
            _log_event(
                "warning",
                "registration.validation_completed",
                self.request_id,
                outcome="invalid",
                elapsed_ms=round(
                    (perf_counter() - validation_started_at) * 1000
                ),
            )
            raise

        _log_event(
            "info",
            "registration.validation_completed",
            self.request_id,
            outcome="valid",
            elapsed_ms=round(
                (perf_counter() - validation_started_at) * 1000
            ),
        )

        service_started_at = perf_counter()
        try:
            registration = create_registration(serializer.validated_data)
        except RegistrationServiceError as error:
            _log_event(
                "warning",
                "registration.service_completed",
                self.request_id,
                outcome="rejected",
                error_category="registration_rejected",
                http_status=error.status_code,
                elapsed_ms=round(
                    (perf_counter() - service_started_at) * 1000
                ),
            )
            return Response(
                {"detail": error.detail},
                status=error.status_code,
            )

        _log_event(
            "info",
            "registration.service_completed",
            self.request_id,
            outcome="created",
            http_status=status.HTTP_201_CREATED,
            elapsed_ms=round((perf_counter() - service_started_at) * 1000),
        )
        response_status = RegistrationResponseSerializer(registration).data
        return Response(
            {
                "detail": "Registration created successfully.",
                **response_status,
            },
            status=status.HTTP_201_CREATED,
        )
