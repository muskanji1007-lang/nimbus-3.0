from dataclasses import dataclass
from datetime import timedelta
import json
import logging
from smtplib import SMTPException
from time import perf_counter
from uuid import uuid4

from anymail.exceptions import AnymailError
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import IntegrityError, connection, transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone
from requests.exceptions import RequestException, Timeout as RequestTimeout

from config.email import BREVO_EMAIL_BACKEND

from ..models import (
    PaymentAttempt,
    PaymentConfirmationOutbox,
    PaymentTransaction,
    Registration,
)

logger = logging.getLogger("apps.registrations")

CONFIRMATION_EMAIL_LEASE_MARGIN_SECONDS = 30
CONFIRMATION_EMAIL_SUBJECT = "Your NIMBUS 3.0 registration is confirmed"
CONFIRMATION_EMAIL_TEXT_TEMPLATE = (
    "registrations/emails/registration_confirmation.txt"
)
CONFIRMATION_EMAIL_HTML_TEMPLATE = (
    "registrations/emails/registration_confirmation.html"
)


class ConfirmationEmailError(Exception):
    pass


class ConfirmationEmailIneligibleError(ConfirmationEmailError):
    pass


@dataclass(frozen=True)
class ClaimedOutboxEntry:
    outbox_pk: int
    outbox_id: str
    registration_pk: int
    payment_transaction_pk: int
    claim_token: object
    attempt_count: int
    attempt_limit: int


@dataclass(frozen=True)
class ProcessBatchResult:
    processed: int = 0
    sent: int = 0
    retried: int = 0
    failed: int = 0
    fenced: int = 0
    skipped: int = 0


@dataclass(frozen=True)
class AdminRetrySummary:
    queued: int = 0
    already_sent: int = 0
    in_progress: int = 0
    already_queued: int = 0
    no_existing_outbox: int = 0
    ineligible: int = 0


def _log_event(level, event, **fields):
    message = json.dumps(
        {
            "event": event,
            **fields,
        },
        separators=(",", ":"),
    )
    getattr(logger, level)(message)


def _effective_lease_seconds(lease_seconds=None):
    configured = (
        settings.CONFIRMATION_EMAIL_LEASE_SECONDS
        if lease_seconds is None
        else lease_seconds
    )
    return max(
        configured,
        settings.EMAIL_TIMEOUT + CONFIRMATION_EMAIL_LEASE_MARGIN_SECONDS,
    )


def _email_error_category(error):
    if isinstance(error, RequestTimeout):
        return "provider_timeout"
    if isinstance(error, AnymailError):
        return "provider_error"
    if isinstance(error, (RequestException, OSError, SMTPException)):
        return "transport_error"
    return "send_error"


def _sync_registration_summary(
    *,
    registration_pk,
    email_status,
    attempt_count,
    last_attempt_at,
    sent_at=None,
):
    update_fields = {
        "confirmation_email_status": email_status,
        "confirmation_email_attempts": attempt_count,
        "confirmation_email_last_attempt_at": last_attempt_at,
    }
    if sent_at is not None:
        update_fields["confirmation_email_sent_at"] = sent_at
    Registration.objects.filter(pk=registration_pk).update(**update_fields)


def is_transaction_eligible_for_confirmation(registration, payment_transaction):
    """Return True only when registration and transaction prove accepted capture."""
    if (
        registration is None
        or payment_transaction is None
        or registration.status != Registration.Status.CONFIRMED
        or payment_transaction.registration_id != registration.pk
        or not payment_transaction.is_accepted
        or payment_transaction.is_duplicate_capture
        or payment_transaction.status != PaymentTransaction.Status.CAPTURED
        or not payment_transaction.provider_payment_id
    ):
        return False
    attempt = payment_transaction.payment_attempt
    return (
        attempt.registration_id == registration.pk
        and attempt.status == PaymentAttempt.Status.PAID
        and not attempt.manual_reconciliation_required
    )


def find_eligible_accepted_transaction(registration, *, for_update=False):
    """Fetch the authoritative accepted captured transaction for a registration."""
    if registration.status != Registration.Status.CONFIRMED:
        return None
    qs = (
        PaymentTransaction.objects.select_related("payment_attempt")
        .filter(
            registration=registration,
            is_accepted=True,
            is_duplicate_capture=False,
            status=PaymentTransaction.Status.CAPTURED,
            payment_attempt__status=PaymentAttempt.Status.PAID,
            payment_attempt__manual_reconciliation_required=False,
        )
        .exclude(provider_payment_id__isnull=True)
        .exclude(provider_payment_id="")
    )
    if for_update:
        qs = qs.select_for_update()
    return qs.first()


def enqueue_confirmation_email_locked(
    *,
    registration,
    payment_transaction,
    now=None,
):
    """Idempotently enqueue a confirmation email outbox row inside settlement.

    Caller MUST hold ``transaction.atomic()`` and a lock on ``registration``.
    Never sends email directly.
    """
    now = now or timezone.now()
    if not is_transaction_eligible_for_confirmation(
        registration,
        payment_transaction,
    ):
        raise ConfirmationEmailIneligibleError(
            "Registration is not eligible for a confirmation email."
        )

    existing = (
        PaymentConfirmationOutbox.objects.filter(registration=registration)
        .first()
    )
    if existing is not None:
        return existing, False

    try:
        with transaction.atomic():
            outbox = PaymentConfirmationOutbox.objects.create(
                registration=registration,
                payment_transaction=payment_transaction,
                status=PaymentConfirmationOutbox.Status.PENDING,
                attempt_count=0,
                attempt_limit=settings.CONFIRMATION_EMAIL_MAX_ATTEMPTS,
                next_attempt_at=now,
            )
    except IntegrityError:
        existing = PaymentConfirmationOutbox.objects.get(
            registration=registration
        )
        return existing, False

    _log_event(
        "info",
        "confirmation_email.enqueued",
        outbox_id=str(outbox.outbox_id),
        registration_id=str(registration.registration_id),
        transaction_id=str(payment_transaction.transaction_id),
    )
    return outbox, True


def count_due_confirmation_emails(*, now=None):
    now = now or timezone.now()
    due_filter = Q(
        status=PaymentConfirmationOutbox.Status.PENDING,
        next_attempt_at__lte=now,
    ) | Q(
        status=PaymentConfirmationOutbox.Status.PROCESSING,
        claim_lease_expires_at__lte=now,
    )
    return PaymentConfirmationOutbox.objects.filter(due_filter).count()


def _retry_delay_seconds(attempt_count):
    base = settings.CONFIRMATION_EMAIL_RETRY_BASE_SECONDS
    maximum = settings.CONFIRMATION_EMAIL_RETRY_MAX_SECONDS
    exponent = max(0, attempt_count - 1)
    return min(maximum, base * (2 ** exponent))


def claim_next_confirmation_email(*, now=None, lease_seconds=None):
    """Atomically claim one due or lease-expired outbox record.

    Uses ``SELECT ... FOR UPDATE SKIP LOCKED`` on PostgreSQL so concurrent
    workers claim distinct deliveries without blocking.
    """
    now = now or timezone.now()
    effective_lease = _effective_lease_seconds(lease_seconds)
    due_filter = Q(
        status=PaymentConfirmationOutbox.Status.PENDING,
        next_attempt_at__lte=now,
    ) | Q(
        status=PaymentConfirmationOutbox.Status.PROCESSING,
        claim_lease_expires_at__lte=now,
    )

    while True:
        with transaction.atomic():
            qs = PaymentConfirmationOutbox.objects.select_for_update(
                skip_locked=connection.features.has_select_for_update_skip_locked
            ).filter(due_filter).order_by("next_attempt_at", "created_at", "pk")
            outbox = qs.first()
            if outbox is None:
                return None

            # If a previously crashed worker already consumed the final allowed
            # attempt, finalize it as FAILED instead of sending beyond policy.
            if outbox.attempt_count >= outbox.attempt_limit:
                outbox.status = PaymentConfirmationOutbox.Status.FAILED
                outbox.claim_token = None
                outbox.claim_lease_expires_at = None
                if not outbox.last_error_code:
                    outbox.last_error_code = "lease_expired_max_attempts"
                outbox.save(
                    update_fields=(
                        "status",
                        "claim_token",
                        "claim_lease_expires_at",
                        "last_error_code",
                        "updated_at",
                    )
                )
                _sync_registration_summary(
                    registration_pk=outbox.registration_id,
                    email_status=Registration.ConfirmationEmailStatus.FAILED,
                    attempt_count=outbox.attempt_count,
                    last_attempt_at=outbox.last_attempt_at,
                )
                _log_event(
                    "warning",
                    "confirmation_email.max_attempts_on_reclaim",
                    outbox_id=str(outbox.outbox_id),
                    attempt_count=outbox.attempt_count,
                    error_category=outbox.last_error_code,
                )
                continue

            claim_token = uuid4()
            outbox.status = PaymentConfirmationOutbox.Status.PROCESSING
            outbox.attempt_count += 1
            outbox.last_attempt_at = now
            outbox.claim_token = claim_token
            outbox.claim_lease_expires_at = now + timedelta(
                seconds=effective_lease
            )
            outbox.save(
                update_fields=(
                    "status",
                    "attempt_count",
                    "last_attempt_at",
                    "claim_token",
                    "claim_lease_expires_at",
                    "updated_at",
                )
            )
            _sync_registration_summary(
                registration_pk=outbox.registration_id,
                email_status=Registration.ConfirmationEmailStatus.PENDING,
                attempt_count=outbox.attempt_count,
                last_attempt_at=outbox.last_attempt_at,
            )
            return ClaimedOutboxEntry(
                outbox_pk=outbox.pk,
                outbox_id=str(outbox.outbox_id),
                registration_pk=outbox.registration_id,
                payment_transaction_pk=outbox.payment_transaction_id,
                claim_token=claim_token,
                attempt_count=outbox.attempt_count,
                attempt_limit=outbox.attempt_limit,
            )


def _format_amount_display(amount_paise, currency):
    rupees = amount_paise / 100
    return f"{currency} {rupees:.2f}"


def _build_confirmation_message(
    *,
    registration,
    payment_transaction,
):
    context = {
        "student_name": registration.full_name,
        "registration_id": str(registration.registration_id),
        "student_number": registration.student_number,
        "amount_display": _format_amount_display(
            payment_transaction.amount_paise,
            payment_transaction.currency,
        ),
        "payment_reference": payment_transaction.provider_payment_id,
    }
    body = render_to_string(CONFIRMATION_EMAIL_TEXT_TEMPLATE, context)
    html_body = render_to_string(CONFIRMATION_EMAIL_HTML_TEMPLATE, context)
    message = EmailMultiAlternatives(
        subject=CONFIRMATION_EMAIL_SUBJECT,
        body=body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[registration.college_email],
    )
    message.attach_alternative(html_body, "text/html")
    return message


def _send_confirmation_message(
    *,
    registration,
    payment_transaction,
    outbox_id,
):
    """Send confirmation email outside any database transaction.

    Returns ``(outcome, error_code, retryable)`` where ``outcome`` is
    ``"sent"`` or ``"failed"``. Provider acceptance can be ambiguous, so a
    retry may result in a duplicate email.
    """
    provider = (
        "brevo"
        if settings.EMAIL_BACKEND == BREVO_EMAIL_BACKEND
        else "configured_email_backend"
    )
    message = _build_confirmation_message(
        registration=registration,
        payment_transaction=payment_transaction,
    )
    started_at = perf_counter()
    try:
        sent_count = message.send(fail_silently=False)
    except (AnymailError, RequestException, OSError, SMTPException) as error:
        category = _email_error_category(error)
        _log_event(
            "error",
            "confirmation_email.send_failed",
            outbox_id=str(outbox_id),
            provider=provider,
            error_category=category,
            elapsed_ms=round((perf_counter() - started_at) * 1000),
        )
        return "failed", category, True
    except Exception:
        _log_event(
            "error",
            "confirmation_email.send_failed",
            outbox_id=str(outbox_id),
            provider=provider,
            error_category="unexpected_send_error",
            elapsed_ms=round((perf_counter() - started_at) * 1000),
        )
        return "failed", "unexpected_send_error", True

    if sent_count != 1:
        _log_event(
            "error",
            "confirmation_email.send_failed",
            outbox_id=str(outbox_id),
            provider=provider,
            error_category="not_accepted",
            elapsed_ms=round((perf_counter() - started_at) * 1000),
        )
        return "failed", "not_accepted", True

    _log_event(
        "info",
        "confirmation_email.send_completed",
        outbox_id=str(outbox_id),
        provider=provider,
        outcome="accepted",
        elapsed_ms=round((perf_counter() - started_at) * 1000),
    )
    return "sent", "", False


def _finalize_outbox_sent(claimed, *, now=None):
    now = now or timezone.now()
    with transaction.atomic():
        outbox = PaymentConfirmationOutbox.objects.select_for_update().get(
            pk=claimed.outbox_pk
        )
        if (
            outbox.status != PaymentConfirmationOutbox.Status.PROCESSING
            or outbox.claim_token != claimed.claim_token
            or outbox.claim_lease_expires_at is None
            or outbox.claim_lease_expires_at <= now
        ):
            _log_event(
                "warning",
                "confirmation_email.stale_worker_fenced",
                outbox_id=claimed.outbox_id,
                attempted_outcome="sent",
            )
            return False

        outbox.status = PaymentConfirmationOutbox.Status.SENT
        outbox.sent_at = now
        outbox.last_error_code = ""
        outbox.claim_token = None
        outbox.claim_lease_expires_at = None
        outbox.save(
            update_fields=(
                "status",
                "sent_at",
                "last_error_code",
                "claim_token",
                "claim_lease_expires_at",
                "updated_at",
            )
        )
        _sync_registration_summary(
            registration_pk=outbox.registration_id,
            email_status=Registration.ConfirmationEmailStatus.SENT,
            attempt_count=outbox.attempt_count,
            last_attempt_at=outbox.last_attempt_at,
            sent_at=now,
        )
        return True


def _finalize_outbox_failure(
    claimed,
    *,
    error_code,
    retryable=True,
    now=None,
):
    now = now or timezone.now()
    with transaction.atomic():
        outbox = PaymentConfirmationOutbox.objects.select_for_update().get(
            pk=claimed.outbox_pk
        )
        if (
            outbox.status != PaymentConfirmationOutbox.Status.PROCESSING
            or outbox.claim_token != claimed.claim_token
            or outbox.claim_lease_expires_at is None
            or outbox.claim_lease_expires_at <= now
        ):
            _log_event(
                "warning",
                "confirmation_email.stale_worker_fenced",
                outbox_id=claimed.outbox_id,
                attempted_outcome="failed",
            )
            return "fenced"

        outbox.last_error_code = (error_code or "send_error")[:64]
        outbox.claim_token = None
        outbox.claim_lease_expires_at = None

        if retryable and outbox.attempt_count < outbox.attempt_limit:
            delay_seconds = _retry_delay_seconds(outbox.attempt_count)
            outbox.status = PaymentConfirmationOutbox.Status.PENDING
            outbox.next_attempt_at = now + timedelta(seconds=delay_seconds)
            outbox.save(
                update_fields=(
                    "status",
                    "last_error_code",
                    "next_attempt_at",
                    "claim_token",
                    "claim_lease_expires_at",
                    "updated_at",
                )
            )
            _sync_registration_summary(
                registration_pk=outbox.registration_id,
                email_status=Registration.ConfirmationEmailStatus.PENDING,
                attempt_count=outbox.attempt_count,
                last_attempt_at=outbox.last_attempt_at,
            )
            return "retried"

        outbox.status = PaymentConfirmationOutbox.Status.FAILED
        outbox.save(
            update_fields=(
                "status",
                "last_error_code",
                "claim_token",
                "claim_lease_expires_at",
                "updated_at",
            )
        )
        _sync_registration_summary(
            registration_pk=outbox.registration_id,
            email_status=Registration.ConfirmationEmailStatus.FAILED,
            attempt_count=outbox.attempt_count,
            last_attempt_at=outbox.last_attempt_at,
        )
        return "failed"


def _process_claimed_entry(claimed, *, now=None):
    """Process an already-claimed entry with no database locks held on send."""
    registration = Registration.objects.filter(pk=claimed.registration_pk).first()
    payment_transaction = (
        PaymentTransaction.objects.select_related("payment_attempt")
        .filter(pk=claimed.payment_transaction_pk)
        .first()
    )
    if not is_transaction_eligible_for_confirmation(
        registration,
        payment_transaction,
    ):
        outcome = _finalize_outbox_failure(
            claimed,
            error_code="ineligible_registration",
            retryable=False,
            now=now,
        )
        return outcome

    send_outcome, error_code, retryable = _send_confirmation_message(
        registration=registration,
        payment_transaction=payment_transaction,
        outbox_id=claimed.outbox_id,
    )
    if send_outcome == "sent":
        finalized = _finalize_outbox_sent(claimed, now=now)
        return "sent" if finalized else "fenced"

    return _finalize_outbox_failure(
        claimed,
        error_code=error_code,
        retryable=retryable,
        now=now,
    )


def process_confirmation_emails(*, limit=25, now=None, lease_seconds=None):
    """Claim and deliver up to ``limit`` due confirmation emails."""
    if limit <= 0:
        raise ValueError("limit must be a positive integer.")

    processed = 0
    sent = 0
    retried = 0
    failed = 0
    fenced = 0

    for _ in range(limit):
        claimed = claim_next_confirmation_email(
            now=now,
            lease_seconds=lease_seconds,
        )
        if claimed is None:
            break
        processed += 1
        outcome = _process_claimed_entry(claimed, now=now)
        if outcome == "sent":
            sent += 1
        elif outcome == "retried":
            retried += 1
        elif outcome == "failed":
            failed += 1
        elif outcome == "fenced":
            fenced += 1

    return ProcessBatchResult(
        processed=processed,
        sent=sent,
        retried=retried,
        failed=failed,
        fenced=fenced,
    )


def queue_confirmation_email_retry(registration_pk, *, now=None):
    """Safely queue/schedule a confirmation email retry for one registration.

    Never sends email directly. Revalidates eligibility inside a transaction.
    Returns one of: ``"queued"``, ``"already_sent"``, ``"in_progress"``,
    ``"already_queued"``, ``"no_existing_outbox"``, ``"ineligible"``.
    """
    now = now or timezone.now()
    with transaction.atomic():
        registration = (
            Registration.objects.select_for_update()
            .filter(pk=registration_pk)
            .first()
        )
        if registration is None:
            return "ineligible"
        payment_transaction = find_eligible_accepted_transaction(
            registration,
            for_update=True,
        )
        if payment_transaction is None:
            return "ineligible"

        outbox = (
            PaymentConfirmationOutbox.objects.select_for_update()
            .filter(registration=registration)
            .first()
        )
        if outbox is None:
            return "no_existing_outbox"

        if outbox.status == PaymentConfirmationOutbox.Status.SENT:
            return "already_sent"

        if outbox.status == PaymentConfirmationOutbox.Status.PROCESSING:
            return "in_progress"

        if outbox.status == PaymentConfirmationOutbox.Status.PENDING:
            return "already_queued"

        if outbox.status == PaymentConfirmationOutbox.Status.FAILED:
            # Grant exactly one controlled retry attempt per explicit Admin action.
            outbox.attempt_limit = max(
                outbox.attempt_limit,
                outbox.attempt_count + 1,
            )
        outbox.status = PaymentConfirmationOutbox.Status.PENDING
        outbox.next_attempt_at = now
        outbox.claim_token = None
        outbox.claim_lease_expires_at = None
        outbox.last_error_code = ""
        outbox.save(
            update_fields=(
                "status",
                "attempt_limit",
                "next_attempt_at",
                "claim_token",
                "claim_lease_expires_at",
                "last_error_code",
                "updated_at",
            )
        )
        _sync_registration_summary(
            registration_pk=registration.pk,
            email_status=Registration.ConfirmationEmailStatus.PENDING,
            attempt_count=outbox.attempt_count,
            last_attempt_at=outbox.last_attempt_at,
        )
        _log_event(
            "info",
            "confirmation_email.admin_retry_queued",
            outbox_id=str(outbox.outbox_id),
            registration_id=str(registration.registration_id),
        )
        return "queued"


def queue_confirmation_email_retries(registration_pks, *, now=None):
    counts = {
        "queued": 0,
        "already_sent": 0,
        "in_progress": 0,
        "already_queued": 0,
        "no_existing_outbox": 0,
        "ineligible": 0,
    }
    for registration_pk in registration_pks:
        outcome = queue_confirmation_email_retry(registration_pk, now=now)
        counts[outcome] += 1
    return AdminRetrySummary(**counts)


def send_confirmation_email(registration):
    """Direct send entry point is disabled; use transactional outbox instead."""
    raise ConfirmationEmailError(
        "Direct confirmation email sending is disabled; enqueue via the outbox "
        "and run process_confirmation_emails."
    )


def deliver_confirmation_email(registration_id):
    """Queue and validate eligibility without sending synchronously."""
    registration = Registration.objects.filter(pk=registration_id).first()
    if registration is None:
        raise ConfirmationEmailIneligibleError("Registration not found.")
    payment_transaction = find_eligible_accepted_transaction(registration)
    if payment_transaction is None:
        raise ConfirmationEmailIneligibleError(
            "Registration has no accepted captured payment eligible for confirmation email."
        )
    return queue_confirmation_email_retry(registration.pk)
