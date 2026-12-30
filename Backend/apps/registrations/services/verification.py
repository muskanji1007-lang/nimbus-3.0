import json
import logging
import secrets
from datetime import timedelta
from time import perf_counter

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from ..email_validation import normalize_akgec_email
from ..models import EmailVerificationChallenge
from .availability import is_registration_open, lock_registration_availability
from .email import send_verification_email

logger = logging.getLogger(__name__)


class OTPServiceError(Exception):
    def __init__(self, detail, status_code):
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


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


def generate_otp():
    return f"{secrets.randbelow(1_000_000):06d}"


def normalize_email(email):
    return email.strip().lower()


@transaction.atomic
def request_otp(email, *, purpose=None, request_id=None):
    purpose = purpose or EmailVerificationChallenge.Purpose.SIGNUP
    _log_event(
        "info",
        "otp.database_started",
        request_id,
        operation="otp.request",
        dependency="database",
    )
    database_started_at = perf_counter()
    availability = lock_registration_availability()
    now = timezone.now()
    if purpose == EmailVerificationChallenge.Purpose.SIGNUP and not is_registration_open(
        availability,
        now,
    ):
        raise OTPServiceError("Registration is not open.", 409)

    try:
        email = normalize_akgec_email(email)
    except ValidationError as exc:
        raise OTPServiceError(
            "; ".join(exc.messages),
            400,
        ) from exc
    cooldown_start = now - timedelta(
        seconds=settings.OTP_RESEND_COOLDOWN_SECONDS
    )
    recent_challenge = (
        EmailVerificationChallenge.objects.select_for_update()
        .filter(
            email=email,
            purpose=purpose,
            is_consumed=False,
            last_sent_at__gt=cooldown_start,
        )
        .order_by("-last_sent_at")
        .first()
    )
    if recent_challenge is not None:
        raise OTPServiceError(
            "Please wait before requesting another verification email.",
            429,
        )

    EmailVerificationChallenge.objects.filter(
        email=email,
        purpose=purpose,
        is_verified=False,
        is_consumed=False,
    ).update(expires_at=now)

    otp = generate_otp()
    challenge = EmailVerificationChallenge(
        email=email,
        purpose=purpose,
        expires_at=now + timedelta(seconds=settings.OTP_EXPIRY_SECONDS),
        last_sent_at=now,
    )
    challenge.set_otp(otp)
    challenge.save()
    _log_event(
        "info",
        "otp.database_operations_completed",
        request_id,
        operation="otp.request",
        dependency="database",
        elapsed_ms=round((perf_counter() - database_started_at) * 1000),
    )
    send_verification_email(challenge, otp, request_id=request_id)
    return challenge


@transaction.atomic
def resend_otp(session_id, *, purpose=None, request_id=None):
    purpose = purpose or EmailVerificationChallenge.Purpose.SIGNUP
    _log_event(
        "info",
        "otp.database_started",
        request_id,
        operation="otp.resend",
        dependency="database",
    )
    database_started_at = perf_counter()
    try:
        current = EmailVerificationChallenge.objects.only("id").get(
            session_id=session_id
        )
    except EmailVerificationChallenge.DoesNotExist as exc:
        raise OTPServiceError("Verification session not found.", 404) from exc

    availability = lock_registration_availability()
    challenge = EmailVerificationChallenge.objects.select_for_update().get(
        pk=current.pk
    )

    now = timezone.now()
    if challenge.purpose != purpose:
        raise OTPServiceError("Verification session not found.", 404)
    if (
        purpose == EmailVerificationChallenge.Purpose.SIGNUP
        and not is_registration_open(availability, now)
    ):
        raise OTPServiceError("Registration is not open.", 409)
    if challenge.is_consumed or challenge.is_verified:
        raise OTPServiceError("This verification session can no longer be used.", 409)
    if challenge.expires_at <= now:
        raise OTPServiceError("Verification session has expired.", 410)
    if challenge.attempt_count >= settings.OTP_MAX_ATTEMPTS:
        raise OTPServiceError("Verification attempt limit reached.", 429)

    if challenge.last_sent_at is not None:
        cooldown_ends = challenge.last_sent_at + timedelta(
            seconds=settings.OTP_RESEND_COOLDOWN_SECONDS
        )
        if now < cooldown_ends:
            raise OTPServiceError(
                "Please wait before requesting another verification email.",
                429,
            )

    otp = generate_otp()
    challenge.set_otp(otp)
    challenge.expires_at = now + timedelta(seconds=settings.OTP_EXPIRY_SECONDS)
    challenge.last_sent_at = now
    challenge.resend_count += 1
    challenge.save(
        update_fields=(
            "otp_hash",
            "expires_at",
            "last_sent_at",
            "resend_count",
        )
    )
    _log_event(
        "info",
        "otp.database_operations_completed",
        request_id,
        operation="otp.resend",
        dependency="database",
        elapsed_ms=round((perf_counter() - database_started_at) * 1000),
    )
    send_verification_email(challenge, otp, request_id=request_id)
    return challenge


def verify_otp(session_id, otp, *, purpose=None, request_id=None):
    purpose = purpose or EmailVerificationChallenge.Purpose.SIGNUP
    failure = None
    _log_event(
        "info",
        "otp.database_started",
        request_id,
        operation="otp.verify",
        dependency="database",
    )
    database_started_at = perf_counter()

    with transaction.atomic():
        try:
            challenge = EmailVerificationChallenge.objects.select_for_update().get(
                session_id=session_id
            )
        except EmailVerificationChallenge.DoesNotExist as exc:
            raise OTPServiceError("Verification session not found.", 404) from exc

        now = timezone.now()
        if challenge.purpose != purpose:
            raise OTPServiceError("Verification session not found.", 404)
        if challenge.is_consumed or challenge.is_verified:
            raise OTPServiceError(
                "This verification session can no longer be used.",
                409,
            )
        if challenge.expires_at <= now:
            raise OTPServiceError("Verification session has expired.", 410)
        if challenge.attempt_count >= settings.OTP_MAX_ATTEMPTS:
            raise OTPServiceError("Verification attempt limit reached.", 429)

        if not challenge.check_otp(otp):
            challenge.attempt_count += 1
            challenge.save(update_fields=("attempt_count",))
            if challenge.attempt_count >= settings.OTP_MAX_ATTEMPTS:
                failure = OTPServiceError(
                    "Verification attempt limit reached.",
                    429,
                )
            else:
                failure = OTPServiceError("Verification code is incorrect.", 400)
        else:
            challenge.is_verified = True
            challenge.save(update_fields=("is_verified",))

    _log_event(
        "info",
        "otp.database_operations_completed",
        request_id,
        operation="otp.verify",
        dependency="database",
        elapsed_ms=round((perf_counter() - database_started_at) * 1000),
    )
    if failure is not None:
        raise failure

    return challenge


def get_verified_email_challenge(
    email,
    session_id,
    *,
    for_update=False,
    purpose=None,
):
    purpose = purpose or EmailVerificationChallenge.Purpose.SIGNUP
    try:
        normalized_email = normalize_akgec_email(email)
    except ValidationError as exc:
        raise OTPServiceError(
            "; ".join(exc.messages),
            400,
        ) from exc

    challenges = EmailVerificationChallenge.objects.filter(
        email=normalized_email,
        session_id=session_id,
        purpose=purpose,
    )
    if for_update:
        challenges = challenges.select_for_update()

    challenge = challenges.first()
    if challenge is None:
        raise OTPServiceError("A verified email session is required.", 403)
    if challenge.is_consumed:
        raise OTPServiceError("This verification session has already been used.", 409)
    if not challenge.is_verified:
        raise OTPServiceError("A verified email session is required.", 403)
    if challenge.expires_at <= timezone.now():
        raise OTPServiceError("Verification session has expired.", 410)
    return challenge
