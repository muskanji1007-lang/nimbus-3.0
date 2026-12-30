from dataclasses import dataclass
import json
import logging
import re
from time import perf_counter

from django.conf import settings
from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone

from ...models import PaymentAttempt, Registration, RegistrationAccessGrant
from ..access import get_active_registration_access_grant
from .provider import (
    PaymentProviderConfigurationError,
    PaymentProviderError,
    PaymentProviderValidationError,
    get_razorpay_provider,
)

logger = logging.getLogger("apps.registrations")

IDEMPOTENCY_KEY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{16,64}$")
BEARER_TOKEN_PATTERN = re.compile(r"^Bearer ([A-Za-z0-9_-]{40,128})$")


class PaymentOrderServiceError(Exception):
    def __init__(
        self,
        detail,
        status_code,
        *,
        error_code=None,
        attempt_status=None,
    ):
        self.detail = detail
        self.status_code = status_code
        self.error_code = error_code
        self.attempt_status = attempt_status
        super().__init__(detail)


@dataclass(frozen=True)
class PaymentOrderResult:
    attempt_id: str
    razorpay_order_id: str
    razorpay_key_id: str
    amount_paise: int
    currency: str
    status: str
    access_expires_at: object
    created: bool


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


def validate_idempotency_key(value):
    if not isinstance(value, str) or not IDEMPOTENCY_KEY_PATTERN.fullmatch(value):
        raise PaymentOrderServiceError(
            "A valid Idempotency-Key header is required "
            "(16-64 characters using A-Z, a-z, 0-9, '.', '_', ':', or '-').",
            400,
            error_code="invalid_idempotency_key",
        )
    return value


def extract_bearer_token(authorization_header):
    if not isinstance(authorization_header, str):
        raise PaymentOrderServiceError(
            "Valid registration access token is required.",
            401,
            error_code="unauthorized",
        )
    match = BEARER_TOKEN_PATTERN.fullmatch(authorization_header)
    if match is None:
        raise PaymentOrderServiceError(
            "Valid registration access token is required.",
            401,
            error_code="unauthorized",
        )
    return match.group(1)


def build_order_receipt(attempt_id):
    return f"n3_{attempt_id.hex}"


def _require_configured_provider():
    try:
        provider = get_razorpay_provider()
    except PaymentProviderConfigurationError:
        raise PaymentOrderServiceError(
            "Payment service is temporarily unavailable.",
            503,
            error_code="payment_configuration_error",
        ) from None
    if provider is None:
        raise PaymentOrderServiceError(
            "Payment service is temporarily unavailable.",
            503,
            error_code="payment_not_configured",
        )
    return provider


def _raise_for_existing_key_attempt(attempt):
    if attempt.status == PaymentAttempt.Status.CREATED:
        raise PaymentOrderServiceError(
            "A payment order request is already in progress. "
            "Please wait before trying again.",
            409,
            error_code="order_in_progress",
            attempt_status=attempt.status,
        )
    if attempt.status == PaymentAttempt.Status.RECONCILIATION_REQUIRED:
        raise PaymentOrderServiceError(
            "Previous payment order outcome is unresolved and requires verification. "
            "Please wait before trying again.",
            409,
            error_code="reconciliation_required",
            attempt_status=attempt.status,
        )
    if attempt.status == PaymentAttempt.Status.PENDING:
        raise PaymentOrderServiceError(
            "A payment attempt is already pending for this registration.",
            409,
            error_code="payment_pending",
            attempt_status=attempt.status,
        )
    if attempt.status == PaymentAttempt.Status.PAID:
        raise PaymentOrderServiceError(
            "Payment has already been completed for this registration.",
            409,
            error_code="already_paid",
            attempt_status=attempt.status,
        )
    raise PaymentOrderServiceError(
        "This idempotency key belongs to a closed payment attempt. "
        "Please use a new Idempotency-Key.",
        409,
        error_code="idempotency_key_conflict",
        attempt_status=attempt.status,
    )


def _raise_for_active_other_attempt(attempt):
    if attempt.status == PaymentAttempt.Status.ORDER_CREATED:
        raise PaymentOrderServiceError(
            "An active payment order already exists for this registration.",
            409,
            error_code="active_order_exists",
            attempt_status=attempt.status,
        )
    if attempt.status == PaymentAttempt.Status.RECONCILIATION_REQUIRED:
        raise PaymentOrderServiceError(
            "Previous payment order outcome is unresolved and requires verification. "
            "Please wait before trying again.",
            409,
            error_code="reconciliation_required",
            attempt_status=attempt.status,
        )
    if attempt.status == PaymentAttempt.Status.CREATED:
        raise PaymentOrderServiceError(
            "A payment order request is already in progress. "
            "Please wait before trying again.",
            409,
            error_code="order_in_progress",
            attempt_status=attempt.status,
        )
    if attempt.status == PaymentAttempt.Status.PENDING:
        raise PaymentOrderServiceError(
            "A payment attempt is already pending for this registration.",
            409,
            error_code="payment_pending",
            attempt_status=attempt.status,
        )
    raise PaymentOrderServiceError(
        "Payment has already been completed for this registration.",
        409,
        error_code="already_paid",
        attempt_status=attempt.status,
    )


def _build_result(attempt, *, key_id, access_expires_at, created):
    return PaymentOrderResult(
        attempt_id=str(attempt.attempt_id),
        razorpay_order_id=attempt.provider_order_id,
        razorpay_key_id=key_id,
        amount_paise=attempt.amount_paise,
        currency=attempt.currency,
        status=attempt.status,
        access_expires_at=access_expires_at,
        created=created,
    )


def _handle_existing_attempt(attempt, *, provider, access_expires_at):
    if attempt.status != PaymentAttempt.Status.ORDER_CREATED:
        _raise_for_existing_key_attempt(attempt)

    if attempt.mode != provider.mode:
        raise PaymentOrderServiceError(
            "Existing payment order does not match the active payment configuration.",
            409,
            error_code="mode_mismatch",
        )
    if (
        attempt.amount_paise != settings.NIMBUS_REGISTRATION_FEE_PAISE
        or attempt.currency != settings.NIMBUS_PAYMENT_CURRENCY
    ):
        raise PaymentOrderServiceError(
            "Existing payment order does not match the active payment configuration.",
            409,
            error_code="snapshot_mismatch",
        )
    if not attempt.provider_order_id:
        raise PaymentOrderServiceError(
            "Previous payment order outcome is unresolved and requires verification. "
            "Please wait before trying again.",
            409,
            error_code="reconciliation_required",
            attempt_status=PaymentAttempt.Status.RECONCILIATION_REQUIRED,
        )
    return _build_result(
        attempt,
        key_id=provider.key_id,
        access_expires_at=access_expires_at,
        created=False,
    )


def _record_attempt_failure(attempt_id, *, ambiguous, error_code):
    target_status = (
        PaymentAttempt.Status.RECONCILIATION_REQUIRED
        if ambiguous
        else PaymentAttempt.Status.FAILED
    )
    with transaction.atomic():
        locked = PaymentAttempt.objects.select_for_update().get(pk=attempt_id)
        if locked.status == PaymentAttempt.Status.CREATED:
            locked.status = target_status
            locked.last_error_code = error_code[:64]
            locked.save(
                update_fields=("status", "last_error_code", "updated_at")
            )
    return target_status


def create_or_get_payment_order(
    *,
    registration_id,
    access_token,
    idempotency_key,
    request_id=None,
):
    """Authorize, reserve, and create (or idempotently replay) a Razorpay order.

    No database transaction is held open across the external Razorpay API call.
    """
    validated_key = validate_idempotency_key(idempotency_key)
    now = timezone.now()

    with transaction.atomic():
        grant = get_active_registration_access_grant(access_token, now=now)
        if grant is None:
            raise PaymentOrderServiceError(
                "Valid registration access token is required.",
                401,
                error_code="unauthorized",
            )
        if grant.registration.registration_id != registration_id:
            raise PaymentOrderServiceError(
                "You do not have access to this registration.",
                403,
                error_code="forbidden",
            )

        registration = Registration.objects.select_for_update().get(
            pk=grant.registration_id
        )
        locked_grant = (
            RegistrationAccessGrant.objects.select_for_update()
            .filter(
                pk=grant.pk,
                scope=RegistrationAccessGrant.Scope.REGISTRATION_PAYMENT,
                revoked_at__isnull=True,
                expires_at__gt=now,
            )
            .first()
        )
        if locked_grant is None:
            raise PaymentOrderServiceError(
                "Valid registration access token is required.",
                401,
                error_code="unauthorized",
            )
        locked_grant.last_used_at = now
        locked_grant.save(update_fields=("last_used_at",))

        if registration.status != Registration.Status.AWAITING_PAYMENT:
            raise PaymentOrderServiceError(
                "Payment order cannot be created for this registration status.",
                409,
                error_code="invalid_registration_status",
            )

        existing = (
            PaymentAttempt.objects.select_for_update()
            .filter(
                registration=registration,
                idempotency_key=validated_key,
            )
            .first()
        )
        if existing is not None:
            if existing.status == PaymentAttempt.Status.ORDER_CREATED:
                provider = _require_configured_provider()
                replay = _handle_existing_attempt(
                    existing,
                    provider=provider,
                    access_expires_at=locked_grant.expires_at,
                )
                _log_event(
                    "info",
                    "payment_order.idempotent_replay",
                    request_id,
                    attempt_id=str(existing.attempt_id),
                    outcome="replayed",
                )
                return replay
            _raise_for_existing_key_attempt(existing)

        active = (
            PaymentAttempt.objects.select_for_update()
            .filter(
                registration=registration,
                status__in=PaymentAttempt.ACTIVE_STATUSES,
            )
            .first()
        )
        if active is not None:
            _raise_for_active_other_attempt(active)

        provider = _require_configured_provider()

        try:
            with transaction.atomic():
                attempt = PaymentAttempt.objects.create(
                    registration=registration,
                    amount_paise=settings.NIMBUS_REGISTRATION_FEE_PAISE,
                    currency=settings.NIMBUS_PAYMENT_CURRENCY,
                    mode=provider.mode,
                    status=PaymentAttempt.Status.CREATED,
                    idempotency_key=validated_key,
                )
        except IntegrityError:
            same_key = PaymentAttempt.objects.filter(
                registration=registration,
                idempotency_key=validated_key,
            ).first()
            if same_key is not None:
                if same_key.status == PaymentAttempt.Status.ORDER_CREATED:
                    return _handle_existing_attempt(
                        same_key,
                        provider=provider,
                        access_expires_at=locked_grant.expires_at,
                    )
                _raise_for_existing_key_attempt(same_key)
            other_active = PaymentAttempt.objects.filter(
                registration=registration,
                status__in=PaymentAttempt.ACTIVE_STATUSES,
            ).first()
            if other_active is not None:
                _raise_for_active_other_attempt(other_active)
            raise

        attempt_pk = attempt.pk
        attempt_uuid = attempt.attempt_id
        amount_paise = attempt.amount_paise
        currency = attempt.currency
        access_expires_at = locked_grant.expires_at
        registration_uuid = registration.registration_id

    # Reservation committed. External Razorpay call runs outside DB transaction.
    receipt = build_order_receipt(attempt_uuid)
    provider_started_at = perf_counter()
    try:
        order = provider.create_order(
            amount_paise=amount_paise,
            currency=currency,
            receipt=receipt,
            notes={
                "attempt_id": str(attempt_uuid),
                "registration_id": str(registration_uuid),
            },
        )
    except PaymentProviderError as exc:
        elapsed_ms = round((perf_counter() - provider_started_at) * 1000)
        try:
            recorded_status = _record_attempt_failure(
                attempt_pk,
                ambiguous=exc.ambiguous,
                error_code=exc.error_code,
            )
        except DatabaseError:
            recorded_status = PaymentAttempt.Status.CREATED
            _log_event(
                "error",
                "payment_order.state_persistence_failed",
                request_id,
                attempt_id=str(attempt_uuid),
                error_category="database_error",
                elapsed_ms=elapsed_ms,
            )
        _log_event(
            "warning" if not exc.ambiguous else "error",
            "payment_order.provider_failed",
            request_id,
            attempt_id=str(attempt_uuid),
            error_category=exc.error_code,
            ambiguous=exc.ambiguous,
            attempt_status=recorded_status,
            elapsed_ms=elapsed_ms,
        )
        if exc.ambiguous:
            raise PaymentOrderServiceError(
                exc.detail,
                503,
                error_code=exc.error_code,
                attempt_status=recorded_status,
            ) from None
        if isinstance(exc, PaymentProviderValidationError):
            raise PaymentOrderServiceError(
                "Payment order could not be created. Please try again later.",
                503,
                error_code=exc.error_code,
                attempt_status=recorded_status,
            ) from None
        raise PaymentOrderServiceError(
            exc.detail,
            502,
            error_code=exc.error_code,
            attempt_status=recorded_status,
        ) from None
    except Exception:
        elapsed_ms = round((perf_counter() - provider_started_at) * 1000)
        try:
            recorded_status = _record_attempt_failure(
                attempt_pk,
                ambiguous=True,
                error_code="unknown_outcome",
            )
        except DatabaseError:
            recorded_status = PaymentAttempt.Status.CREATED
        _log_event(
            "error",
            "payment_order.provider_failed",
            request_id,
            attempt_id=str(attempt_uuid),
            error_category="unknown_outcome",
            ambiguous=True,
            attempt_status=recorded_status,
            elapsed_ms=elapsed_ms,
        )
        raise PaymentOrderServiceError(
            "We could not confirm whether your payment order was created. "
            "Please wait before trying again.",
            503,
            error_code="unknown_outcome",
            attempt_status=recorded_status,
        ) from None

    provider_elapsed_ms = round((perf_counter() - provider_started_at) * 1000)
    try:
        with transaction.atomic():
            locked = PaymentAttempt.objects.select_for_update().get(pk=attempt_pk)
            if locked.status != PaymentAttempt.Status.CREATED:
                raise PaymentOrderServiceError(
                    "Payment attempt state changed while creating the order. "
                    "Please check status before retrying.",
                    409,
                    error_code="state_conflict",
                    attempt_status=locked.status,
                )
            locked.provider_order_id = order["id"]
            locked.status = PaymentAttempt.Status.ORDER_CREATED
            locked.last_error_code = ""
            locked.save(
                update_fields=(
                    "provider_order_id",
                    "status",
                    "last_error_code",
                    "updated_at",
                )
            )
    except PaymentOrderServiceError:
        raise
    except DatabaseError:
        _log_event(
            "error",
            "payment_order.persistence_failed",
            request_id,
            attempt_id=str(attempt_uuid),
            error_category="database_error",
            elapsed_ms=provider_elapsed_ms,
        )
        raise PaymentOrderServiceError(
            "Your payment order could not be saved. "
            "Please wait before trying again.",
            503,
            error_code="persistence_failed",
            attempt_status=PaymentAttempt.Status.CREATED,
        ) from None

    _log_event(
        "info",
        "payment_order.created",
        request_id,
        attempt_id=str(attempt_uuid),
        outcome="order_created",
        mode=locked.mode,
        elapsed_ms=provider_elapsed_ms,
    )
    return _build_result(
        locked,
        key_id=provider.key_id,
        access_expires_at=access_expires_at,
        created=True,
    )
