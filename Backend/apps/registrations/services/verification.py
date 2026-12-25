import secrets
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.events.models import Event

from ..email_validation import normalize_akgec_email
from ..models import EmailVerificationChallenge
from .email import send_verification_email


class OTPServiceError(Exception):
    def __init__(self, detail, status_code):
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


def generate_otp():
    return f"{secrets.randbelow(1_000_000):06d}"


def normalize_email(email):
    return email.strip().lower()


def is_registration_open(event, now):
    return (
        event.registration_status == Event.RegistrationStatus.OPEN
        and (event.registration_start is None or now >= event.registration_start)
        and (event.registration_end is None or now <= event.registration_end)
    )


@transaction.atomic
def request_otp(event_id, email):
    try:
        event = Event.objects.select_for_update().get(pk=event_id)
    except Event.DoesNotExist as exc:
        raise OTPServiceError("Event not found.", 404) from exc

    now = timezone.now()
    if not is_registration_open(event, now):
        raise OTPServiceError("Registration is not open for this event.", 409)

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
            event=event,
            email=email,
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
        event=event,
        email=email,
        is_verified=False,
        is_consumed=False,
    ).update(expires_at=now)

    otp = generate_otp()
    challenge = EmailVerificationChallenge(
        event=event,
        email=email,
        expires_at=now + timedelta(seconds=settings.OTP_EXPIRY_SECONDS),
        last_sent_at=now,
    )
    challenge.set_otp(otp)
    challenge.save()
    send_verification_email(challenge, otp)
    return challenge


@transaction.atomic
def resend_otp(session_id):
    try:
        current = EmailVerificationChallenge.objects.only(
            "id", "event_id"
        ).get(session_id=session_id)
    except EmailVerificationChallenge.DoesNotExist as exc:
        raise OTPServiceError("Verification session not found.", 404) from exc

    event = Event.objects.select_for_update().get(pk=current.event_id)
    challenge = EmailVerificationChallenge.objects.select_for_update().get(
        pk=current.pk
    )

    now = timezone.now()
    if not is_registration_open(event, now):
        raise OTPServiceError("Registration is not open for this event.", 409)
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
    send_verification_email(challenge, otp)
    return challenge


def verify_otp(session_id, otp):
    failure = None

    with transaction.atomic():
        try:
            challenge = EmailVerificationChallenge.objects.select_for_update().get(
                session_id=session_id
            )
        except EmailVerificationChallenge.DoesNotExist as exc:
            raise OTPServiceError("Verification session not found.", 404) from exc

        now = timezone.now()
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

    if failure is not None:
        raise failure

    return challenge


def get_verified_email_challenge(
    event_id,
    email,
    session_id,
    *,
    for_update=False,
):
    try:
        normalized_email = normalize_akgec_email(email)
    except ValidationError as exc:
        raise OTPServiceError(
            "; ".join(exc.messages),
            400,
        ) from exc

    challenges = EmailVerificationChallenge.objects.filter(
        event_id=event_id,
        email=normalized_email,
        session_id=session_id,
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
