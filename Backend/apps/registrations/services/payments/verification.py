from dataclasses import dataclass
import hashlib
import json
import logging
import re
from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone

from ...models import (
    PaymentAttempt,
    PaymentTransaction,
    PaymentWebhookEvent,
    Registration,
    RegistrationAccessGrant,
)
from ..access import get_active_registration_access_grant
from ..confirmation_email import enqueue_confirmation_email_locked
from .provider import (
    ORDER_ID_PATTERN,
    PAYMENT_ID_PATTERN,
    PaymentProviderConfigurationError,
    PaymentProviderError,
    PaymentSignatureVerificationError,
    get_razorpay_provider,
    get_razorpay_webhook_secret,
)

logger = logging.getLogger("apps.registrations")

WEBHOOK_EVENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
SUPPORTED_WEBHOOK_EVENTS = frozenset(
    {
        "payment.captured",
        "payment.failed",
        "payment.authorized",
        "order.paid",
    }
)
WEBHOOK_PROCESSING_LEASE_MIN_SECONDS = 60
WEBHOOK_PROCESSING_LEASE_MARGIN_SECONDS = 30


class PaymentVerificationServiceError(Exception):
    def __init__(
        self,
        detail,
        status_code,
        *,
        error_code=None,
        payload=None,
    ):
        self.detail = detail
        self.status_code = status_code
        self.error_code = error_code
        self.payload = payload or {}
        super().__init__(detail)


@dataclass(frozen=True)
class SettlementResult:
    outcome: str
    attempt_id: str
    transaction_id: str | None
    razorpay_order_id: str
    razorpay_payment_id: str
    amount_paise: int
    currency: str
    payment_status: str
    accepted: bool
    duplicate_capture: bool
    registration_status: str


@dataclass(frozen=True)
class WebhookResult:
    status: str
    event_id: str
    processing_status: str
    outcome: str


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


def _require_configured_provider():
    try:
        provider = get_razorpay_provider()
    except PaymentProviderConfigurationError:
        raise PaymentVerificationServiceError(
            "Payment service is temporarily unavailable.",
            503,
            error_code="payment_configuration_error",
        ) from None
    if provider is None:
        raise PaymentVerificationServiceError(
            "Payment service is temporarily unavailable.",
            503,
            error_code="payment_not_configured",
        )
    return provider


def _require_webhook_secret():
    try:
        return get_razorpay_webhook_secret()
    except PaymentProviderConfigurationError:
        raise PaymentVerificationServiceError(
            "Payment webhook service is temporarily unavailable.",
            503,
            error_code="payment_configuration_error",
        ) from None


def _attempt_can_transition_to(attempt, target_status):
    """Return True if ``attempt`` is allowed to transition to ``target_status``."""
    if attempt.status == target_status:
        return False
    allowed = PaymentAttempt.ALLOWED_STATUS_TRANSITIONS.get(
        attempt.status,
        frozenset(),
    )
    return target_status in allowed


def _displace_competing_active_attempts(
    attempt, *, competing_attempts, request_id, now
):
    """Move all *other* active attempts for the same registration to
    RECONCILIATION_REQUIRED so that settlement can proceed consistently.

    Must be called inside an atomic block while the Registration row is
    already locked (select_for_update).  Returns the list of attempt PKs
    that were transitioned.
    """
    displaced_pks = []
    for competing_attempt in competing_attempts:
        if _attempt_can_transition_to(
            competing_attempt,
            PaymentAttempt.Status.RECONCILIATION_REQUIRED,
        ):
            competing_attempt.status = PaymentAttempt.Status.RECONCILIATION_REQUIRED
            competing_attempt.last_error_code = "competing_capture_accepted"
            competing_attempt.save(
                update_fields=("status", "last_error_code", "updated_at")
            )
            displaced_pks.append(competing_attempt.pk)
            _log_event(
                "warning",
                "payment.competing_attempt_displaced",
                request_id,
                attempt_id=str(attempt.attempt_id),
                competing_attempt_id=str(competing_attempt.attempt_id),
                competing_provider_order_id=competing_attempt.provider_order_id or "",
            )
    return displaced_pks


def _settle_provider_payment_locked(
    *,
    attempt_pk,
    provider_payment,
    provider_mode,
    source,
    request_id=None,
    webhook_event=None,
    webhook_claim_token=None,
):
    """Settle an authoritatively fetched payment under consistent lock order.

    Lock order: Registration -> PaymentAttempt -> PaymentTransaction.
    Caller must run inside ``transaction.atomic()``.
    """
    now = timezone.now()
    if webhook_event is not None and (
        webhook_event.processing_status
        != PaymentWebhookEvent.ProcessingStatus.RECEIVED
        or webhook_event.processing_claim_token != webhook_claim_token
        or webhook_event.processing_lease_expires_at is None
        or webhook_event.processing_lease_expires_at <= now
    ):
        raise PaymentVerificationServiceError(
            "Webhook processing lease was lost.",
            409,
            error_code="lease_lost",
        )
    reg_id = (
        PaymentAttempt.objects.filter(pk=attempt_pk)
        .values_list("registration_id", flat=True)
        .get()
    )
    registration = Registration.objects.select_for_update().get(pk=reg_id)
    attempt = PaymentAttempt.objects.select_for_update().get(pk=attempt_pk)

    payment_id = provider_payment["id"]
    order_id = provider_payment["order_id"]
    amount = provider_payment["amount"]
    currency = provider_payment["currency"]
    provider_status = provider_payment["status"]

    if attempt.provider_order_id != order_id:
        raise PaymentVerificationServiceError(
            "Payment order mismatch.",
            409,
            error_code="order_mismatch",
        )
    if attempt.mode != provider_mode:
        raise PaymentVerificationServiceError(
            "Payment mode mismatch.",
            409,
            error_code="mode_mismatch",
        )
    if amount != attempt.amount_paise:
        _log_event(
            "warning",
            "payment.amount_mismatch",
            request_id,
            attempt_id=str(attempt.attempt_id),
            source=source,
            error_category="amount_mismatch",
        )
        raise PaymentVerificationServiceError(
            "Payment amount does not match the registration order.",
            409,
            error_code="amount_mismatch",
        )
    if currency != attempt.currency:
        _log_event(
            "warning",
            "payment.currency_mismatch",
            request_id,
            attempt_id=str(attempt.attempt_id),
            source=source,
            error_category="currency_mismatch",
        )
        raise PaymentVerificationServiceError(
            "Payment currency does not match the registration order.",
            409,
            error_code="currency_mismatch",
        )

    existing_tx = (
        PaymentTransaction.objects.select_for_update()
        .filter(provider_payment_id=payment_id)
        .first()
    )
    if existing_tx is not None and (
        existing_tx.registration_id != registration.pk
        or existing_tx.payment_attempt_id != attempt.pk
    ):
        _log_event(
            "warning",
            "payment.replay_rejected",
            request_id,
            attempt_id=str(attempt.attempt_id),
            source=source,
            error_category="payment_id_conflict",
        )
        raise PaymentVerificationServiceError(
            "This payment identifier cannot be used for this registration.",
            409,
            error_code="payment_id_conflict",
        )

    accepted_tx = (
        PaymentTransaction.objects.select_for_update()
        .filter(registration=registration, is_accepted=True)
        .first()
    )

    competing_attempts = []
    if (
        provider_status == "captured"
        and not (
            existing_tx is not None
            and existing_tx.is_accepted
            and attempt.status == PaymentAttempt.Status.PAID
        )
        and not (existing_tx is not None and existing_tx.is_duplicate_capture)
        and not (
            accepted_tx is not None
            and accepted_tx.provider_payment_id != payment_id
        )
        and registration.status != Registration.Status.CANCELLED
        and not attempt.manual_reconciliation_required
        and _attempt_can_transition_to(attempt, PaymentAttempt.Status.PAID)
    ):
        competing_attempts = list(
            PaymentAttempt.objects.select_for_update()
            .filter(
                registration_id=attempt.registration_id,
                status__in=PaymentAttempt.ACTIVE_STATUSES,
            )
            .exclude(pk=attempt.pk)
        )

    # All settlement rows, including competing attempts, are now locked. Check
    # the fence with the current time immediately before any settlement write.
    now = timezone.now()
    if webhook_event is not None and (
        webhook_event.processing_status
        != PaymentWebhookEvent.ProcessingStatus.RECEIVED
        or webhook_event.processing_claim_token != webhook_claim_token
        or webhook_event.processing_lease_expires_at is None
        or webhook_event.processing_lease_expires_at <= now
    ):
        raise PaymentVerificationServiceError(
            "Webhook processing lease was lost.",
            409,
            error_code="lease_lost",
        )

    result = None

    if provider_status == "captured":
        if (
            existing_tx is not None
            and existing_tx.is_accepted
            and attempt.status == PaymentAttempt.Status.PAID
        ):
            result = SettlementResult(
                outcome="already_accepted",
                attempt_id=str(attempt.attempt_id),
                transaction_id=str(existing_tx.transaction_id),
                razorpay_order_id=order_id,
                razorpay_payment_id=payment_id,
                amount_paise=existing_tx.amount_paise,
                currency=existing_tx.currency,
                payment_status=existing_tx.status,
                accepted=True,
                duplicate_capture=False,
                registration_status=registration.status,
            )
        elif existing_tx is not None and existing_tx.is_duplicate_capture:
            result = SettlementResult(
                outcome="duplicate_capture",
                attempt_id=str(attempt.attempt_id),
                transaction_id=str(existing_tx.transaction_id),
                razorpay_order_id=order_id,
                razorpay_payment_id=payment_id,
                amount_paise=existing_tx.amount_paise,
                currency=existing_tx.currency,
                payment_status=existing_tx.status,
                accepted=False,
                duplicate_capture=True,
                registration_status=registration.status,
            )
        elif accepted_tx is not None and accepted_tx.provider_payment_id != payment_id:
            if existing_tx is None:
                tx = PaymentTransaction.objects.create(
                    payment_attempt=attempt,
                    registration=registration,
                    amount_paise=attempt.amount_paise,
                    currency=attempt.currency,
                    mode=attempt.mode,
                    status=PaymentTransaction.Status.CAPTURED,
                    provider_payment_id=payment_id,
                    provider_order_id=order_id,
                    provider_status=provider_status,
                    is_accepted=False,
                    is_duplicate_capture=True,
                    last_error_code="duplicate_capture",
                    captured_at=now,
                )
            else:
                existing_tx.status = PaymentTransaction.Status.CAPTURED
                existing_tx.provider_status = provider_status
                existing_tx.is_duplicate_capture = True
                existing_tx.last_error_code = "duplicate_capture"
                existing_tx.captured_at = existing_tx.captured_at or now
                existing_tx.save(
                    update_fields=(
                        "status",
                        "provider_status",
                        "is_duplicate_capture",
                        "last_error_code",
                        "captured_at",
                        "updated_at",
                    )
                )
                tx = existing_tx
            _log_event(
                "error",
                "payment.duplicate_capture_detected",
                request_id,
                attempt_id=str(attempt.attempt_id),
                transaction_id=str(tx.transaction_id),
                source=source,
                error_category="duplicate_capture",
            )
            result = SettlementResult(
                outcome="duplicate_capture",
                attempt_id=str(attempt.attempt_id),
                transaction_id=str(tx.transaction_id),
                razorpay_order_id=order_id,
                razorpay_payment_id=payment_id,
                amount_paise=tx.amount_paise,
                currency=tx.currency,
                payment_status=tx.status,
                accepted=False,
                duplicate_capture=True,
                registration_status=registration.status,
            )
        elif registration.status == Registration.Status.CANCELLED:
            if attempt.status in {
                PaymentAttempt.Status.CANCELLED,
                PaymentAttempt.Status.EXPIRED,
            }:
                attempt.status = PaymentAttempt.Status.RECONCILIATION_REQUIRED
                attempt.manual_reconciliation_required = True
                attempt.last_error_code = "capture_requires_reconciliation"
                attempt.save(
                    update_fields=(
                        "status",
                        "manual_reconciliation_required",
                        "last_error_code",
                        "updated_at",
                    )
                )
            if existing_tx is None:
                tx = PaymentTransaction.objects.create(
                    payment_attempt=attempt,
                    registration=registration,
                    amount_paise=attempt.amount_paise,
                    currency=attempt.currency,
                    mode=attempt.mode,
                    status=PaymentTransaction.Status.CAPTURED,
                    provider_payment_id=payment_id,
                    provider_order_id=order_id,
                    provider_status=provider_status,
                    is_accepted=False,
                    is_duplicate_capture=False,
                    last_error_code="registration_cancelled",
                    captured_at=now,
                )
            else:
                existing_tx.status = PaymentTransaction.Status.CAPTURED
                existing_tx.provider_status = provider_status
                existing_tx.last_error_code = "registration_cancelled"
                existing_tx.captured_at = existing_tx.captured_at or now
                existing_tx.save(
                    update_fields=(
                        "status",
                        "provider_status",
                        "last_error_code",
                        "captured_at",
                        "updated_at",
                    )
                )
                tx = existing_tx
            _log_event(
                "error",
                "payment.capture_on_cancelled_registration",
                request_id,
                attempt_id=str(attempt.attempt_id),
                transaction_id=str(tx.transaction_id),
                source=source,
                error_category="registration_cancelled",
            )
            result = SettlementResult(
                outcome="registration_cancelled",
                attempt_id=str(attempt.attempt_id),
                transaction_id=str(tx.transaction_id),
                razorpay_order_id=order_id,
                razorpay_payment_id=payment_id,
                amount_paise=tx.amount_paise,
                currency=tx.currency,
                payment_status=tx.status,
                accepted=False,
                duplicate_capture=False,
                registration_status=registration.status,
            )
        elif attempt.manual_reconciliation_required or not _attempt_can_transition_to(
            attempt, PaymentAttempt.Status.PAID
        ):
            # Keep authoritative capture evidence, but never accept it unless
            # the attempt can be persisted as paid. Closed attempts are moved
            # to reconciliation through the explicit model transition; no
            # competing attempt is displaced and the registration stays open.
            terminal_local_attempt = attempt.status in {
                PaymentAttempt.Status.CANCELLED,
                PaymentAttempt.Status.EXPIRED,
            }
            if _attempt_can_transition_to(
                attempt, PaymentAttempt.Status.RECONCILIATION_REQUIRED
            ):
                attempt.status = PaymentAttempt.Status.RECONCILIATION_REQUIRED
            if terminal_local_attempt:
                attempt.manual_reconciliation_required = True
            attempt.last_error_code = "capture_requires_reconciliation"
            attempt.save(
                update_fields=(
                    "status",
                    "manual_reconciliation_required",
                    "last_error_code",
                    "updated_at",
                )
            )

            if existing_tx is None:
                tx = PaymentTransaction.objects.create(
                    payment_attempt=attempt,
                    registration=registration,
                    amount_paise=attempt.amount_paise,
                    currency=attempt.currency,
                    mode=attempt.mode,
                    status=PaymentTransaction.Status.CAPTURED,
                    provider_payment_id=payment_id,
                    provider_order_id=order_id,
                    provider_status=provider_status,
                    is_accepted=False,
                    is_duplicate_capture=False,
                    last_error_code="capture_requires_reconciliation",
                    captured_at=now,
                )
            else:
                existing_tx.status = PaymentTransaction.Status.CAPTURED
                existing_tx.provider_status = provider_status
                existing_tx.is_accepted = False
                existing_tx.is_duplicate_capture = False
                existing_tx.last_error_code = "capture_requires_reconciliation"
                existing_tx.captured_at = existing_tx.captured_at or now
                existing_tx.save(
                    update_fields=(
                        "status",
                        "provider_status",
                        "is_accepted",
                        "is_duplicate_capture",
                        "last_error_code",
                        "captured_at",
                        "updated_at",
                    )
                )
                tx = existing_tx

            result = SettlementResult(
                outcome="capture_requires_reconciliation",
                attempt_id=str(attempt.attempt_id),
                transaction_id=str(tx.transaction_id),
                razorpay_order_id=order_id,
                razorpay_payment_id=payment_id,
                amount_paise=tx.amount_paise,
                currency=tx.currency,
                payment_status=tx.status,
                accepted=False,
                duplicate_capture=False,
                registration_status=registration.status,
            )
        else:
            # Displace any other active attempts to RECONCILIATION_REQUIRED so
            # that the full settlement (transaction + attempt + registration) can
            # proceed consistently in one atomic block.
            _displace_competing_active_attempts(
                attempt,
                competing_attempts=competing_attempts,
                request_id=request_id,
                now=now,
            )

            # Persist the state-machine transition before accepting any
            # transaction. A later failure rolls this and displacement back
            # with the surrounding settlement transaction.
            attempt.status = PaymentAttempt.Status.PAID
            attempt.last_error_code = ""
            attempt.save(
                update_fields=("status", "last_error_code", "updated_at")
            )

            if existing_tx is None:
                tx = PaymentTransaction.objects.create(
                    payment_attempt=attempt,
                    registration=registration,
                    amount_paise=attempt.amount_paise,
                    currency=attempt.currency,
                    mode=attempt.mode,
                    status=PaymentTransaction.Status.CAPTURED,
                    provider_payment_id=payment_id,
                    provider_order_id=order_id,
                    provider_status=provider_status,
                    is_accepted=True,
                    is_duplicate_capture=False,
                    last_error_code="",
                    captured_at=now,
                )
            else:
                existing_tx.status = PaymentTransaction.Status.CAPTURED
                existing_tx.provider_status = provider_status
                existing_tx.is_accepted = True
                existing_tx.is_duplicate_capture = False
                existing_tx.last_error_code = ""
                existing_tx.captured_at = existing_tx.captured_at or now
                existing_tx.save(
                    update_fields=(
                        "status",
                        "provider_status",
                        "is_accepted",
                        "is_duplicate_capture",
                        "last_error_code",
                        "captured_at",
                        "updated_at",
                    )
                )
                tx = existing_tx

            if registration.status == Registration.Status.AWAITING_PAYMENT:
                registration.status = Registration.Status.CONFIRMED
                registration.save(update_fields=("status",))

            if registration.status == Registration.Status.CONFIRMED:
                enqueue_confirmation_email_locked(
                    registration=registration,
                    payment_transaction=tx,
                    now=now,
                )

            _log_event(
                "info",
                "payment.capture_accepted",
                request_id,
                attempt_id=str(attempt.attempt_id),
                transaction_id=str(tx.transaction_id),
                source=source,
                outcome="captured_accepted",
            )
            result = SettlementResult(
                outcome="captured_accepted",
                attempt_id=str(attempt.attempt_id),
                transaction_id=str(tx.transaction_id),
                razorpay_order_id=order_id,
                razorpay_payment_id=payment_id,
                amount_paise=tx.amount_paise,
                currency=tx.currency,
                payment_status=tx.status,
                accepted=True,
                duplicate_capture=False,
                registration_status=registration.status,
            )

    elif provider_status == "authorized":
        if existing_tx is not None:
            if existing_tx.status in {
                PaymentTransaction.Status.CAPTURED,
                PaymentTransaction.Status.FAILED,
            }:
                result = SettlementResult(
                    outcome="ignored_out_of_order",
                    attempt_id=str(attempt.attempt_id),
                    transaction_id=str(existing_tx.transaction_id),
                    razorpay_order_id=order_id,
                    razorpay_payment_id=payment_id,
                    amount_paise=existing_tx.amount_paise,
                    currency=existing_tx.currency,
                    payment_status=existing_tx.status,
                    accepted=existing_tx.is_accepted,
                    duplicate_capture=existing_tx.is_duplicate_capture,
                    registration_status=registration.status,
                )
            else:
                result = SettlementResult(
                    outcome="authorized",
                    attempt_id=str(attempt.attempt_id),
                    transaction_id=str(existing_tx.transaction_id),
                    razorpay_order_id=order_id,
                    razorpay_payment_id=payment_id,
                    amount_paise=existing_tx.amount_paise,
                    currency=existing_tx.currency,
                    payment_status=existing_tx.status,
                    accepted=False,
                    duplicate_capture=False,
                    registration_status=registration.status,
                )
        else:
            tx = PaymentTransaction.objects.create(
                payment_attempt=attempt,
                registration=registration,
                amount_paise=attempt.amount_paise,
                currency=attempt.currency,
                mode=attempt.mode,
                status=PaymentTransaction.Status.AUTHORIZED,
                provider_payment_id=payment_id,
                provider_order_id=order_id,
                provider_status=provider_status,
                is_accepted=False,
                is_duplicate_capture=False,
            )
            if attempt.status == PaymentAttempt.Status.ORDER_CREATED:
                attempt.status = PaymentAttempt.Status.PENDING
                attempt.save(update_fields=("status", "updated_at"))
            result = SettlementResult(
                outcome="authorized",
                attempt_id=str(attempt.attempt_id),
                transaction_id=str(tx.transaction_id),
                razorpay_order_id=order_id,
                razorpay_payment_id=payment_id,
                amount_paise=tx.amount_paise,
                currency=tx.currency,
                payment_status=tx.status,
                accepted=False,
                duplicate_capture=False,
                registration_status=registration.status,
            )

    elif provider_status == "failed":
        if existing_tx is not None:
            if existing_tx.status == PaymentTransaction.Status.CAPTURED:
                result = SettlementResult(
                    outcome="ignored_out_of_order",
                    attempt_id=str(attempt.attempt_id),
                    transaction_id=str(existing_tx.transaction_id),
                    razorpay_order_id=order_id,
                    razorpay_payment_id=payment_id,
                    amount_paise=existing_tx.amount_paise,
                    currency=existing_tx.currency,
                    payment_status=existing_tx.status,
                    accepted=existing_tx.is_accepted,
                    duplicate_capture=existing_tx.is_duplicate_capture,
                    registration_status=registration.status,
                )
            elif existing_tx.status == PaymentTransaction.Status.FAILED:
                result = SettlementResult(
                    outcome="failed",
                    attempt_id=str(attempt.attempt_id),
                    transaction_id=str(existing_tx.transaction_id),
                    razorpay_order_id=order_id,
                    razorpay_payment_id=payment_id,
                    amount_paise=existing_tx.amount_paise,
                    currency=existing_tx.currency,
                    payment_status=existing_tx.status,
                    accepted=False,
                    duplicate_capture=False,
                    registration_status=registration.status,
                )
            else:
                existing_tx.status = PaymentTransaction.Status.FAILED
                existing_tx.provider_status = provider_status
                existing_tx.last_error_code = "payment_failed"
                existing_tx.save(
                    update_fields=(
                        "status",
                        "provider_status",
                        "last_error_code",
                        "updated_at",
                    )
                )
                result = SettlementResult(
                    outcome="failed",
                    attempt_id=str(attempt.attempt_id),
                    transaction_id=str(existing_tx.transaction_id),
                    razorpay_order_id=order_id,
                    razorpay_payment_id=payment_id,
                    amount_paise=existing_tx.amount_paise,
                    currency=existing_tx.currency,
                    payment_status=existing_tx.status,
                    accepted=False,
                    duplicate_capture=False,
                    registration_status=registration.status,
                )
        else:
            tx = PaymentTransaction.objects.create(
                payment_attempt=attempt,
                registration=registration,
                amount_paise=attempt.amount_paise,
                currency=attempt.currency,
                mode=attempt.mode,
                status=PaymentTransaction.Status.FAILED,
                provider_payment_id=payment_id,
                provider_order_id=order_id,
                provider_status=provider_status,
                is_accepted=False,
                is_duplicate_capture=False,
                last_error_code="payment_failed",
            )
            # Keep ORDER_CREATED/PENDING attempts open so retries on the same
            # Razorpay order remain verifiable; never downgrade PAID attempts.
            result = SettlementResult(
                outcome="failed",
                attempt_id=str(attempt.attempt_id),
                transaction_id=str(tx.transaction_id),
                razorpay_order_id=order_id,
                razorpay_payment_id=payment_id,
                amount_paise=tx.amount_paise,
                currency=tx.currency,
                payment_status=tx.status,
                accepted=False,
                duplicate_capture=False,
                registration_status=registration.status,
            )

    else:
        result = SettlementResult(
            outcome="not_captured",
            attempt_id=str(attempt.attempt_id),
            transaction_id=(
                str(existing_tx.transaction_id)
                if existing_tx is not None
                else None
            ),
            razorpay_order_id=order_id,
            razorpay_payment_id=payment_id,
            amount_paise=attempt.amount_paise,
            currency=attempt.currency,
            payment_status=provider_status,
            accepted=bool(existing_tx and existing_tx.is_accepted),
            duplicate_capture=bool(
                existing_tx and existing_tx.is_duplicate_capture
            ),
            registration_status=registration.status,
        )

    if webhook_event is not None:
        webhook_event.payment_attempt = attempt
        webhook_event.provider_order_id = order_id
        webhook_event.provider_payment_id = payment_id
        webhook_event.processing_status = (
            PaymentWebhookEvent.ProcessingStatus.PROCESSED
        )
        webhook_event.last_error_code = (
            "duplicate_capture"
            if result.outcome == "duplicate_capture"
            else (
                "registration_cancelled"
                if result.outcome == "registration_cancelled"
                else (
                    "capture_requires_reconciliation"
                    if result.outcome == "capture_requires_reconciliation"
                    else ""
                )
            )
        )
        webhook_event.processed_at = now
        webhook_event.processing_claim_token = None
        webhook_event.processing_lease_expires_at = None
        webhook_event.save(
            update_fields=(
                "payment_attempt",
                "provider_order_id",
                "provider_payment_id",
                "processing_status",
                "last_error_code",
                "processed_at",
                "processing_claim_token",
                "processing_lease_expires_at",
            )
        )

    return result


def verify_checkout_payment(
    *,
    access_token,
    razorpay_order_id,
    razorpay_payment_id,
    razorpay_signature,
    request_id=None,
):
    """Verify Razorpay Checkout callback signature and authoritative payment state.

    No database transaction is held open across the external Razorpay API call.
    """
    now = timezone.now()
    provider = _require_configured_provider()

    with transaction.atomic():
        grant = get_active_registration_access_grant(access_token, now=now)
        if grant is None:
            raise PaymentVerificationServiceError(
                "Valid registration access token is required.",
                401,
                error_code="unauthorized",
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
            raise PaymentVerificationServiceError(
                "Valid registration access token is required.",
                401,
                error_code="unauthorized",
            )
        locked_grant.last_used_at = now
        locked_grant.save(update_fields=("last_used_at",))

        attempt = (
            PaymentAttempt.objects.select_for_update()
            .filter(provider_order_id=razorpay_order_id)
            .first()
        )
        if attempt is None or attempt.registration_id != registration.pk:
            raise PaymentVerificationServiceError(
                "Payment order does not belong to this registration.",
                403,
                error_code="order_not_owned",
            )
        if attempt.mode != provider.mode:
            raise PaymentVerificationServiceError(
                "Payment order does not match the active payment configuration.",
                409,
                error_code="mode_mismatch",
            )

        existing_tx = PaymentTransaction.objects.filter(
            provider_payment_id=razorpay_payment_id
        ).first()
        if existing_tx is not None and (
            existing_tx.registration_id != registration.pk
            or existing_tx.payment_attempt_id != attempt.pk
        ):
            raise PaymentVerificationServiceError(
                "This payment identifier cannot be used for this registration.",
                409,
                error_code="payment_id_conflict",
            )
        attempt_pk = attempt.pk

    try:
        provider.verify_checkout_signature(
            razorpay_order_id=razorpay_order_id,
            razorpay_payment_id=razorpay_payment_id,
            razorpay_signature=razorpay_signature,
        )
    except PaymentSignatureVerificationError:
        _log_event(
            "warning",
            "payment_verify.signature_failed",
            request_id,
            attempt_id=str(attempt.attempt_id),
            error_category="invalid_signature",
        )
        raise PaymentVerificationServiceError(
            "Payment signature verification failed.",
            400,
            error_code="invalid_signature",
        ) from None

    # Fetch authoritative payment state outside any DB transaction.
    try:
        provider_payment = provider.fetch_payment(razorpay_payment_id)
    except PaymentProviderError as exc:
        _log_event(
            "error" if exc.ambiguous else "warning",
            "payment_verify.provider_failed",
            request_id,
            attempt_id=str(attempt.attempt_id),
            error_category=exc.error_code,
            ambiguous=exc.ambiguous,
        )
        raise PaymentVerificationServiceError(
            exc.detail,
            503 if exc.ambiguous else 502,
            error_code=exc.error_code,
        ) from None

    if provider_payment["order_id"] != razorpay_order_id:
        _log_event(
            "warning",
            "payment_verify.order_mismatch",
            request_id,
            attempt_id=str(attempt.attempt_id),
            error_category="order_mismatch",
        )
        raise PaymentVerificationServiceError(
            "Payment does not belong to the specified order.",
            409,
            error_code="order_mismatch",
        )

    try:
        with transaction.atomic():
            result = _settle_provider_payment_locked(
                attempt_pk=attempt_pk,
                provider_payment=provider_payment,
                provider_mode=provider.mode,
                source="checkout_verify",
                request_id=request_id,
            )
    except PaymentVerificationServiceError:
        raise
    except DatabaseError:
        _log_event(
            "error",
            "payment_verify.persistence_failed",
            request_id,
            attempt_id=str(attempt.attempt_id),
            error_category="database_error",
        )
        raise PaymentVerificationServiceError(
            "Payment verification could not be saved. Please try again later.",
            503,
            error_code="persistence_failed",
        ) from None

    return result


def _reserve_or_claim_webhook_event(
    *,
    provider_event_id,
    event_type,
    payload_digest,
    mode,
):
    """Reserve an event with an exclusive, expiring database-backed lease.

    The lease is at least 60 seconds and exceeds the configured provider
    connect+read timeout by 30 seconds. Row locking makes reclaim atomic; the
    claim token fences workers that resume after another delivery reclaims it.
    """
    lease_seconds = max(
        WEBHOOK_PROCESSING_LEASE_MIN_SECONDS,
        settings.RAZORPAY_CONNECT_TIMEOUT_SECONDS
        + settings.RAZORPAY_READ_TIMEOUT_SECONDS
        + WEBHOOK_PROCESSING_LEASE_MARGIN_SECONDS,
    )
    claim_token = uuid4()
    claim_token = uuid4()
    try:
        with transaction.atomic():
            now = timezone.now()
            lease_expires_at = now + timedelta(seconds=lease_seconds)
            event = PaymentWebhookEvent.objects.create(
                provider_event_id=provider_event_id,
                event_type=event_type,
                payload_digest=payload_digest,
                processing_status=PaymentWebhookEvent.ProcessingStatus.RECEIVED,
                processing_claim_token=claim_token,
                processing_lease_expires_at=lease_expires_at,
                mode=mode,
            )
        return event, False
    except IntegrityError:
        with transaction.atomic():
            existing = PaymentWebhookEvent.objects.select_for_update().get(
                provider_event_id=provider_event_id
            )
            now = timezone.now()
            if existing.payload_digest != payload_digest:
                raise PaymentVerificationServiceError(
                    "Webhook event identifier conflict.",
                    409,
                    error_code="event_digest_mismatch",
                )
            if existing.processing_status in {
                PaymentWebhookEvent.ProcessingStatus.PROCESSED,
                PaymentWebhookEvent.ProcessingStatus.IGNORED,
            }:
                return existing, True
            if (
                existing.processing_status
                == PaymentWebhookEvent.ProcessingStatus.RECEIVED
                and existing.processing_lease_expires_at is not None
                and existing.processing_lease_expires_at > now
            ):
                raise PaymentVerificationServiceError(
                    "Webhook event is already being processed.",
                    409,
                    error_code="event_in_progress",
                )
            # FAILED events and expired/legacy RECEIVED events are reclaimed
            # while this row lock is held. A fresh token fences the old worker.
            lease_expires_at = now + timedelta(seconds=lease_seconds)
            existing.processing_status = (
                PaymentWebhookEvent.ProcessingStatus.RECEIVED
            )
            existing.processing_claim_token = claim_token
            existing.processing_lease_expires_at = lease_expires_at
            existing.last_error_code = ""
            existing.processed_at = None
            existing.save(
                update_fields=(
                    "processing_status",
                    "processing_claim_token",
                    "processing_lease_expires_at",
                    "last_error_code",
                    "processed_at",
                )
            )
            return existing, False


def _finalize_webhook_event(
    event_pk,
    *,
    claim_token,
    processing_status,
    error_code="",
    attempt_pk=None,
    provider_order_id="",
    provider_payment_id="",
):
    with transaction.atomic():
        event = PaymentWebhookEvent.objects.select_for_update().get(pk=event_pk)
        now = timezone.now()
        if (
            event.processing_status != PaymentWebhookEvent.ProcessingStatus.RECEIVED
            or event.processing_claim_token != claim_token
            or event.processing_lease_expires_at is None
            or event.processing_lease_expires_at <= now
        ):
            raise PaymentVerificationServiceError(
                "Webhook processing lease was lost.",
                409,
                error_code="lease_lost",
            )
        event.processing_status = processing_status
        event.last_error_code = error_code[:64]
        event.processing_claim_token = None
        event.processing_lease_expires_at = None
        if attempt_pk is not None:
            event.payment_attempt_id = attempt_pk
        if provider_order_id:
            event.provider_order_id = provider_order_id[:64]
        if provider_payment_id:
            event.provider_payment_id = provider_payment_id[:64]
        if processing_status in {
            PaymentWebhookEvent.ProcessingStatus.PROCESSED,
            PaymentWebhookEvent.ProcessingStatus.IGNORED,
        }:
            event.processed_at = now
        event.save(
            update_fields=(
                "processing_status",
                "last_error_code",
                "payment_attempt",
                "provider_order_id",
                "provider_payment_id",
                "processed_at",
                "processing_claim_token",
                "processing_lease_expires_at",
            )
        )
        return event


def _mark_webhook_failed_safely(
    event_pk, *, claim_token, error_code, request_id
):
    try:
        _finalize_webhook_event(
            event_pk,
            claim_token=claim_token,
            processing_status=PaymentWebhookEvent.ProcessingStatus.FAILED,
            error_code=error_code,
        )
    except PaymentVerificationServiceError as exc:
        if exc.error_code != "lease_lost":
            raise
        _log_event(
            "warning",
            "payment_webhook.stale_worker_fenced",
            request_id,
            error_category="lease_lost",
        )
    except DatabaseError:
        _log_event(
            "error",
            "payment_webhook.failure_state_persistence_failed",
            request_id,
            error_category="database_error",
        )


def _extract_entity(payload, key):
    data = payload.get("payload")
    if not isinstance(data, dict):
        return None
    wrapper = data.get(key)
    if not isinstance(wrapper, dict):
        return None
    entity = wrapper.get("entity")
    if not isinstance(entity, dict):
        return None
    return entity


def process_razorpay_webhook(
    *,
    raw_body,
    signature,
    provider_event_id,
    request_id=None,
):
    """Verify, deduplicate, and process a Razorpay webhook delivery.

    Signature verification runs against exact raw HTTP body bytes before JSON
    parsing. No database transaction is held open during external Razorpay calls.
    """
    if (
        not isinstance(provider_event_id, str)
        or not WEBHOOK_EVENT_ID_PATTERN.fullmatch(provider_event_id)
    ):
        raise PaymentVerificationServiceError(
            "A valid X-Razorpay-Event-Id header is required.",
            400,
            error_code="invalid_event_id",
        )

    webhook_secret = _require_webhook_secret()
    provider = _require_configured_provider()

    try:
        provider.verify_webhook_signature(
            raw_body=raw_body,
            signature=signature,
            webhook_secret=webhook_secret,
        )
    except PaymentSignatureVerificationError:
        _log_event(
            "warning",
            "payment_webhook.signature_failed",
            request_id,
            error_category="invalid_signature",
        )
        raise PaymentVerificationServiceError(
            "Webhook signature verification failed.",
            403,
            error_code="invalid_signature",
        ) from None

    try:
        payload = json.loads(bytes(raw_body).decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise PaymentVerificationServiceError(
            "Webhook payload must be valid JSON.",
            400,
            error_code="invalid_payload",
        ) from None

    if not isinstance(payload, dict):
        raise PaymentVerificationServiceError(
            "Webhook payload must be a JSON object.",
            400,
            error_code="invalid_payload",
        )

    event_type = payload.get("event")
    if not isinstance(event_type, str) or not event_type or len(event_type) > 100:
        raise PaymentVerificationServiceError(
            "Webhook event type is missing or invalid.",
            400,
            error_code="invalid_event_type",
        )

    payload_digest = hashlib.sha256(bytes(raw_body)).hexdigest()

    try:
        event, is_duplicate = _reserve_or_claim_webhook_event(
            provider_event_id=provider_event_id,
            event_type=event_type,
            payload_digest=payload_digest,
            mode=provider.mode,
        )
    except PaymentVerificationServiceError:
        raise
    except DatabaseError:
        _log_event(
            "error",
            "payment_webhook.reservation_failed",
            request_id,
            error_category="database_error",
        )
        raise PaymentVerificationServiceError(
            "Webhook event could not be recorded.",
            503,
            error_code="persistence_failed",
        ) from None

    if is_duplicate:
        _log_event(
            "info",
            "payment_webhook.duplicate_ignored",
            request_id,
            event_id=str(event.event_id),
            event_type=event_type,
            outcome="duplicate",
        )
        return WebhookResult(
            status="duplicate",
            event_id=str(event.event_id),
            processing_status=event.processing_status,
            outcome="duplicate",
        )

    if event_type not in SUPPORTED_WEBHOOK_EVENTS:
        _finalize_webhook_event(
            event.pk,
            claim_token=event.processing_claim_token,
            processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
            error_code="unsupported_event",
        )
        return WebhookResult(
            status="ignored",
            event_id=str(event.event_id),
            processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
            outcome="unsupported_event",
        )

    order_entity = _extract_entity(payload, "order")
    payment_entity = _extract_entity(payload, "payment")

    if event_type == "order.paid":
        order_id = order_entity.get("id") if order_entity else None
        if not isinstance(order_id, str) or not ORDER_ID_PATTERN.fullmatch(order_id):
            _finalize_webhook_event(
                event.pk,
                claim_token=event.processing_claim_token,
                processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
                error_code="invalid_order_entity",
            )
            return WebhookResult(
                status="ignored",
                event_id=str(event.event_id),
                processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
                outcome="invalid_order_entity",
            )
        attempt = PaymentAttempt.objects.filter(provider_order_id=order_id).first()
        if attempt is None:
            _finalize_webhook_event(
                event.pk,
                claim_token=event.processing_claim_token,
                processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
                error_code="unknown_order",
                provider_order_id=order_id,
            )
            return WebhookResult(
                status="ignored",
                event_id=str(event.event_id),
                processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
                outcome="unknown_order",
            )
        if attempt.mode != provider.mode:
            _finalize_webhook_event(
                event.pk,
                claim_token=event.processing_claim_token,
                processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
                error_code="mode_mismatch",
                attempt_pk=attempt.pk,
                provider_order_id=order_id,
            )
            return WebhookResult(
                status="ignored",
                event_id=str(event.event_id),
                processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
                outcome="mode_mismatch",
            )

        payment_id = payment_entity.get("id") if payment_entity else None
        if not isinstance(payment_id, str) or not PAYMENT_ID_PATTERN.fullmatch(payment_id):
            # Never confirm registration from order.paid alone without a
            # verified captured payment entity.
            _finalize_webhook_event(
                event.pk,
                claim_token=event.processing_claim_token,
                processing_status=PaymentWebhookEvent.ProcessingStatus.PROCESSED,
                error_code="order_paid_no_confirmation",
                attempt_pk=attempt.pk,
                provider_order_id=order_id,
            )
            return WebhookResult(
                status="processed",
                event_id=str(event.event_id),
                processing_status=PaymentWebhookEvent.ProcessingStatus.PROCESSED,
                outcome="order_paid_no_confirmation",
            )
    else:
        if payment_entity is None:
            _finalize_webhook_event(
                event.pk,
                claim_token=event.processing_claim_token,
                processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
                error_code="invalid_payment_entity",
            )
            return WebhookResult(
                status="ignored",
                event_id=str(event.event_id),
                processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
                outcome="invalid_payment_entity",
            )
        payment_id = payment_entity.get("id")
        order_id = payment_entity.get("order_id")
        if (
            not isinstance(payment_id, str)
            or not PAYMENT_ID_PATTERN.fullmatch(payment_id)
            or not isinstance(order_id, str)
            or not ORDER_ID_PATTERN.fullmatch(order_id)
        ):
            _finalize_webhook_event(
                event.pk,
                claim_token=event.processing_claim_token,
                processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
                error_code="invalid_payment_entity",
            )
            return WebhookResult(
                status="ignored",
                event_id=str(event.event_id),
                processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
                outcome="invalid_payment_entity",
            )
        attempt = PaymentAttempt.objects.filter(provider_order_id=order_id).first()
        if attempt is None:
            _finalize_webhook_event(
                event.pk,
                claim_token=event.processing_claim_token,
                processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
                error_code="unknown_order",
                provider_order_id=order_id,
                provider_payment_id=payment_id,
            )
            return WebhookResult(
                status="ignored",
                event_id=str(event.event_id),
                processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
                outcome="unknown_order",
            )
        if attempt.mode != provider.mode:
            _finalize_webhook_event(
                event.pk,
                claim_token=event.processing_claim_token,
                processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
                error_code="mode_mismatch",
                attempt_pk=attempt.pk,
                provider_order_id=order_id,
                provider_payment_id=payment_id,
            )
            return WebhookResult(
                status="ignored",
                event_id=str(event.event_id),
                processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
                outcome="mode_mismatch",
            )

    # Fetch authoritative payment state outside any DB transaction.
    try:
        provider_payment = provider.fetch_payment(payment_id)
    except PaymentProviderError as exc:
        _mark_webhook_failed_safely(
            event.pk,
            claim_token=event.processing_claim_token,
            error_code=exc.error_code,
            request_id=request_id,
        )
        _log_event(
            "error" if exc.ambiguous else "warning",
            "payment_webhook.provider_failed",
            request_id,
            event_id=str(event.event_id),
            event_type=event_type,
            error_category=exc.error_code,
            ambiguous=exc.ambiguous,
        )
        raise PaymentVerificationServiceError(
            "Webhook could not be verified with the payment provider.",
            503,
            error_code=exc.error_code,
        ) from None

    if provider_payment["order_id"] != order_id:
        _finalize_webhook_event(
            event.pk,
            claim_token=event.processing_claim_token,
            processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
            error_code="order_mismatch",
            attempt_pk=attempt.pk,
            provider_order_id=order_id,
            provider_payment_id=payment_id,
        )
        return WebhookResult(
            status="ignored",
            event_id=str(event.event_id),
            processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
            outcome="order_mismatch",
        )

    # Never let order.paid settle a non-captured payment.
    if event_type == "order.paid" and provider_payment["status"] != "captured":
        _finalize_webhook_event(
            event.pk,
            claim_token=event.processing_claim_token,
            processing_status=PaymentWebhookEvent.ProcessingStatus.PROCESSED,
            error_code="order_paid_not_captured",
            attempt_pk=attempt.pk,
            provider_order_id=order_id,
            provider_payment_id=payment_id,
        )
        return WebhookResult(
            status="processed",
            event_id=str(event.event_id),
            processing_status=PaymentWebhookEvent.ProcessingStatus.PROCESSED,
            outcome="order_paid_not_captured",
        )

    try:
        with transaction.atomic():
            locked_event = PaymentWebhookEvent.objects.select_for_update().get(
                pk=event.pk
            )
            if (
                locked_event.processing_status
                != PaymentWebhookEvent.ProcessingStatus.RECEIVED
                or locked_event.processing_claim_token
                != event.processing_claim_token
                or locked_event.processing_lease_expires_at is None
                or locked_event.processing_lease_expires_at <= timezone.now()
            ):
                raise PaymentVerificationServiceError(
                    "Webhook processing lease was lost.",
                    409,
                    error_code="lease_lost",
                )
            settlement = _settle_provider_payment_locked(
                attempt_pk=attempt.pk,
                provider_payment=provider_payment,
                provider_mode=provider.mode,
                source="webhook",
                request_id=request_id,
                webhook_event=locked_event,
                webhook_claim_token=event.processing_claim_token,
            )
    except PaymentVerificationServiceError as exc:
        if exc.error_code in {
            "amount_mismatch",
            "currency_mismatch",
            "mode_mismatch",
            "order_mismatch",
            "payment_id_conflict",
        }:
            _finalize_webhook_event(
                event.pk,
                claim_token=event.processing_claim_token,
                processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
                error_code=exc.error_code,
                attempt_pk=attempt.pk,
                provider_order_id=order_id,
                provider_payment_id=payment_id,
            )
            return WebhookResult(
                status="ignored",
                event_id=str(event.event_id),
                processing_status=PaymentWebhookEvent.ProcessingStatus.IGNORED,
                outcome=exc.error_code,
            )
        _mark_webhook_failed_safely(
            event.pk,
            claim_token=event.processing_claim_token,
            error_code=exc.error_code or "processing_failed",
            request_id=request_id,
        )
        raise
    except DatabaseError:
        _mark_webhook_failed_safely(
            event.pk,
            claim_token=event.processing_claim_token,
            error_code="database_error",
            request_id=request_id,
        )
        _log_event(
            "error",
            "payment_webhook.persistence_failed",
            request_id,
            event_id=str(event.event_id),
            event_type=event_type,
            error_category="database_error",
        )
        raise PaymentVerificationServiceError(
            "Webhook event could not be processed.",
            503,
            error_code="persistence_failed",
        ) from None

    _log_event(
        "info",
        "payment_webhook.processed",
        request_id,
        event_id=str(event.event_id),
        event_type=event_type,
        attempt_id=settlement.attempt_id,
        outcome=settlement.outcome,
    )
    return WebhookResult(
        status="processed",
        event_id=str(event.event_id),
        processing_status=PaymentWebhookEvent.ProcessingStatus.PROCESSED,
        outcome=settlement.outcome,
    )
