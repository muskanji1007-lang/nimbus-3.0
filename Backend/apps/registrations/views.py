import json
import hmac
import logging
from datetime import timedelta
from time import perf_counter
from uuid import UUID, uuid4

from django.conf import settings
from django.db import DatabaseError
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException, Throttled
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .models import EmailVerificationChallenge, RegistrationAccessGrant
from .serializers import (
    IssueRegistrationAccessSerializer,
    RegistrationCreateSerializer,
    RegistrationResponseSerializer,
    RequestOTPSerializer,
    VerificationSessionSerializer,
    VerifyOTPSerializer,
    VerifyPaymentSerializer,
)
from .services.access import (
    RegistrationAccessServiceError,
    get_registration_status_for_grant,
    issue_access_grant_from_verified_otp,
)
from .services.email import EmailDeliveryError
from .services.payments import (
    PaymentOrderServiceError,
    PaymentVerificationServiceError,
    create_or_get_payment_order,
    extract_bearer_token,
    process_razorpay_webhook,
    verify_checkout_payment,
)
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


def _trusted_registration_server_request(request):
    expected = getattr(settings, "REGISTRATION_ACCESS_SERVER_TOKEN", "")
    supplied = request.headers.get("X-Registration-Access-Token", "")
    return bool(expected) and hmac.compare_digest(supplied, expected)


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
    otp_purpose = EmailVerificationChallenge.Purpose.SIGNUP

    def post(self, request):
        serializer = RequestOTPSerializer(data=request.data)
        self.validate_serializer(serializer)

        try:
            challenge = request_otp(
                serializer.validated_data["email"],
                purpose=self.otp_purpose,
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
    otp_purpose = EmailVerificationChallenge.Purpose.SIGNUP

    def post(self, request):
        serializer = VerificationSessionSerializer(data=request.data)
        self.validate_serializer(serializer)

        try:
            challenge = resend_otp(
                serializer.validated_data["verification_session_id"],
                purpose=self.otp_purpose,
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
    otp_purpose = EmailVerificationChallenge.Purpose.SIGNUP

    def post(self, request):
        serializer = VerifyOTPSerializer(data=request.data)
        self.validate_serializer(serializer)

        try:
            challenge = verify_otp(
                serializer.validated_data["verification_session_id"],
                serializer.validated_data["otp"],
                purpose=self.otp_purpose,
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
        if not _trusted_registration_server_request(request):
            return Response(
                {"detail": "Registration service authentication required."},
                status=status.HTTP_403_FORBIDDEN,
            )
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
            registration, access_token, access_token_expires_at = create_registration(
                serializer.validated_data
            )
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
                "registration_access_token": access_token,
                "expires_at": access_token_expires_at,
            },
            status=status.HTTP_201_CREATED,
        )


class RequestAccessOTPView(RequestOTPView):
    throttle_scope = "registration_access_otp_request"
    otp_purpose = EmailVerificationChallenge.Purpose.ACCESS_RECOVERY


class ResendAccessOTPView(ResendOTPView):
    throttle_scope = "registration_access_otp_resend"
    otp_purpose = EmailVerificationChallenge.Purpose.ACCESS_RECOVERY


class VerifyAccessOTPView(VerifyOTPView):
    throttle_scope = "registration_access_otp_verify"
    otp_purpose = EmailVerificationChallenge.Purpose.ACCESS_RECOVERY


class IssueRegistrationAccessView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "registration_access_grant"

    def initial(self, request, *args, **kwargs):
        self.request_id = _request_id_from(request)
        self.request_started_at = perf_counter()
        _log_event(
            "info",
            "registration_access.request_received",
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
            "registration_access.request_exception",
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
                "registration_access.request_completed",
                request_id,
                http_status=response.status_code,
                elapsed_ms=round(
                    (perf_counter() - request_started_at) * 1000
                ),
            )
        return response

    def post(self, request):
        if not _trusted_registration_server_request(request):
            return Response(
                {"detail": "Registration service authentication required."},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = IssueRegistrationAccessSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except DRFValidationError:
            raise

        try:
            grant, access_token = issue_access_grant_from_verified_otp(
                serializer.validated_data["verification_session_id"],
            )
        except RegistrationAccessServiceError as error:
            return Response(
                {"detail": error.detail},
                status=error.status_code,
            )

        expires_at = (
            grant.expires_at
            if grant is not None
            else timezone.now()
            + timedelta(
                seconds=settings.REGISTRATION_ACCESS_GRANT_EXPIRY_SECONDS
            )
        )

        return Response(
            {
                "detail": "Registration access request processed.",
                "registration_access_token": access_token,
                "expires_at": expires_at,
                "scope": RegistrationAccessGrant.Scope.REGISTRATION_PAYMENT,
            },
            status=status.HTTP_200_OK,
        )


class CreatePaymentOrderView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "payment_order_create"

    def initial(self, request, *args, **kwargs):
        self.request_id = _request_id_from(request)
        self.request_started_at = perf_counter()
        _log_event(
            "info",
            "payment_order.request_received",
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
            "payment_order.request_exception",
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
                "payment_order.request_completed",
                request_id,
                http_status=response.status_code,
                elapsed_ms=round(
                    (perf_counter() - request_started_at) * 1000
                ),
            )
        return response

    @staticmethod
    def _error_response(error):
        payload = {"detail": error.detail}
        if error.attempt_status is not None:
            payload["status"] = error.attempt_status
        if error.error_code is not None:
            payload["error_code"] = error.error_code
        response = Response(payload, status=error.status_code)
        if error.status_code == status.HTTP_401_UNAUTHORIZED:
            response["WWW-Authenticate"] = "Bearer"
        return response

    def post(self, request, registration_id):
        if request.data is not None and not isinstance(request.data, dict):
            return Response(
                {"detail": "Request body must be a JSON object."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            access_token = extract_bearer_token(
                request.headers.get("Authorization")
            )
            result = create_or_get_payment_order(
                registration_id=registration_id,
                access_token=access_token,
                idempotency_key=request.headers.get("Idempotency-Key"),
                request_id=self.request_id,
            )
        except PaymentOrderServiceError as error:
            return self._error_response(error)

        return Response(
            {
                "attempt_id": result.attempt_id,
                "razorpay_order_id": result.razorpay_order_id,
                "razorpay_key_id": result.razorpay_key_id,
                "amount_paise": result.amount_paise,
                "currency": result.currency,
                "status": result.status,
                "access_expires_at": result.access_expires_at,
            },
            status=(
                status.HTTP_201_CREATED
                if result.created
                else status.HTTP_200_OK
            ),
        )


class VerifyPaymentView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "payment_verify"

    def initial(self, request, *args, **kwargs):
        self.request_id = _request_id_from(request)
        self.request_started_at = perf_counter()
        _log_event(
            "info",
            "payment_verify.request_received",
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
            "payment_verify.request_exception",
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
                "payment_verify.request_completed",
                request_id,
                http_status=response.status_code,
                elapsed_ms=round(
                    (perf_counter() - request_started_at) * 1000
                ),
            )
        return response

    @staticmethod
    def _error_response(error):
        payload = {"detail": error.detail}
        if error.error_code is not None:
            payload["error_code"] = error.error_code
        response = Response(payload, status=error.status_code)
        if error.status_code == status.HTTP_401_UNAUTHORIZED:
            response["WWW-Authenticate"] = "Bearer"
        return response

    def post(self, request):
        try:
            access_token = extract_bearer_token(
                request.headers.get("Authorization")
            )
        except PaymentOrderServiceError as error:
            response = Response(
                {"detail": error.detail, "error_code": error.error_code},
                status=error.status_code,
            )
            if error.status_code == status.HTTP_401_UNAUTHORIZED:
                response["WWW-Authenticate"] = "Bearer"
            return response

        serializer = VerifyPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            result = verify_checkout_payment(
                access_token=access_token,
                razorpay_order_id=serializer.validated_data["razorpay_order_id"],
                razorpay_payment_id=serializer.validated_data["razorpay_payment_id"],
                razorpay_signature=serializer.validated_data["razorpay_signature"],
                request_id=self.request_id,
            )
        except PaymentVerificationServiceError as error:
            return self._error_response(error)

        base_payload = {
            "attempt_id": result.attempt_id,
            "transaction_id": result.transaction_id,
            "razorpay_order_id": result.razorpay_order_id,
            "razorpay_payment_id": result.razorpay_payment_id,
            "amount_paise": result.amount_paise,
            "currency": result.currency,
            "payment_status": result.payment_status,
            "accepted": result.accepted,
            "registration_status": result.registration_status,
        }

        if result.outcome in {"captured_accepted", "already_accepted"}:
            return Response(base_payload, status=status.HTTP_200_OK)

        if result.outcome == "duplicate_capture":
            return Response(
                {
                    **base_payload,
                    "duplicate_capture": True,
                    "error_code": "duplicate_capture",
                    "detail": (
                        "A payment has already been accepted for this registration. "
                        "This additional capture has been recorded for review."
                    ),
                },
                status=status.HTTP_409_CONFLICT,
            )

        if result.outcome == "registration_cancelled":
            return Response(
                {
                    **base_payload,
                    "error_code": "registration_cancelled",
                    "detail": (
                        "This registration is cancelled. "
                        "The payment has been recorded for review."
                    ),
                },
                status=status.HTTP_409_CONFLICT,
            )

        if result.outcome == "capture_requires_reconciliation":
            return Response(
                {
                    **base_payload,
                    "error_code": "capture_requires_reconciliation",
                    "detail": (
                        "This captured payment requires manual reconciliation "
                        "and has not been accepted."
                    ),
                },
                status=status.HTTP_409_CONFLICT,
            )

        if result.outcome == "failed":
            return Response(
                {
                    **base_payload,
                    "error_code": "payment_failed",
                    "detail": "Payment failed and cannot confirm registration.",
                },
                status=status.HTTP_409_CONFLICT,
            )

        return Response(
            {
                **base_payload,
                "error_code": "payment_not_captured",
                "detail": "Payment is not captured yet and cannot confirm registration.",
            },
            status=status.HTTP_409_CONFLICT,
        )


class RazorpayWebhookView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    parser_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "payment_webhook"

    def initial(self, request, *args, **kwargs):
        self.request_id = _request_id_from(request)
        self.request_started_at = perf_counter()
        _log_event(
            "info",
            "payment_webhook.request_received",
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
            "payment_webhook.request_exception",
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
                "payment_webhook.request_completed",
                request_id,
                http_status=response.status_code,
                elapsed_ms=round(
                    (perf_counter() - request_started_at) * 1000
                ),
            )
        return response

    def post(self, request):
        raw_body = request.body
        try:
            result = process_razorpay_webhook(
                raw_body=raw_body,
                signature=request.headers.get("X-Razorpay-Signature"),
                provider_event_id=request.headers.get("X-Razorpay-Event-Id"),
                request_id=self.request_id,
            )
        except PaymentVerificationServiceError as error:
            payload = {"detail": error.detail}
            if error.error_code is not None:
                payload["error_code"] = error.error_code
            return Response(payload, status=error.status_code)

        return Response(
            {
                "status": result.status,
                "event_id": result.event_id,
                "processing_status": result.processing_status,
            },
            status=status.HTTP_200_OK,
        )


class RegistrationRecoveryStatusView(APIView):
    """Return the registration ID and status for an authenticated recovery grant.

    Restricted to the trusted Next.js server via the existing server-to-server
    header.  The registration is looked up exclusively through the Bearer grant
    token; email, student number, and all other PII fields are never accepted
    as lookup inputs.
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "registration_recovery_status"

    def initial(self, request, *args, **kwargs):
        self.request_id = _request_id_from(request)
        self.request_started_at = perf_counter()
        _log_event(
            "info",
            "recovery_status.request_received",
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
            "recovery_status.request_exception",
            getattr(self, "request_id", None) or str(uuid4()),
            **fields,
        )
        return super().handle_exception(exc)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        request_id = getattr(self, "request_id", None)
        request_started_at = getattr(self, "request_started_at", None)
        if request_id is not None and request_started_at is not None:
            _log_event(
                "info",
                "recovery_status.request_completed",
                request_id,
                http_status=response.status_code,
                elapsed_ms=round(
                    (perf_counter() - request_started_at) * 1000
                ),
            )
        return response

    def get(self, request):
        if not _trusted_registration_server_request(request):
            return Response(
                {"detail": "Registration service authentication required."},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            access_token = extract_bearer_token(
                request.headers.get("Authorization")
            )
        except PaymentOrderServiceError:
            return Response(
                {"detail": "Valid registration access token is required."},
                status=status.HTTP_401_UNAUTHORIZED,
                headers={"WWW-Authenticate": "Bearer"},
            )

        result = get_registration_status_for_grant(access_token)
        if result is None:
            return Response(
                {"detail": "Valid registration access token is required."},
                status=status.HTTP_401_UNAUTHORIZED,
                headers={"WWW-Authenticate": "Bearer"},
            )

        registration_id, reg_status = result

        _log_event(
            "info",
            "recovery_status.resolved",
            self.request_id,
            registration_status=reg_status,
        )

        return Response(
            {
                "registration_id": registration_id,
                "status": reg_status,
            },
            status=status.HTTP_200_OK,
        )
