import hashlib
import hmac
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ..models import (
    EmailVerificationChallenge,
    Registration,
    RegistrationAccessGrant,
)
from .verification import OTPServiceError, get_verified_email_challenge


class RegistrationAccessServiceError(Exception):
    def __init__(self, detail, status_code):
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


def generate_grant_token():
    return secrets.token_urlsafe(32)


def hash_grant_token(token):
    if not isinstance(token, str) or not token:
        raise ValueError("Grant token must be a non-empty string.")
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def grant_token_matches(grant, token):
    try:
        candidate = hash_grant_token(token)
    except (ValueError, UnicodeError):
        return False
    return hmac.compare_digest(grant.token_hash, candidate)


@transaction.atomic
def issue_registration_access_grant(registration, *, now=None):
    now = now or timezone.now()
    RegistrationAccessGrant.objects.filter(
        registration=registration,
        revoked_at__isnull=True,
        expires_at__gt=now,
    ).update(revoked_at=now)

    raw_token = generate_grant_token()
    grant = RegistrationAccessGrant.objects.create(
        registration=registration,
        token_hash=hash_grant_token(raw_token),
        scope=RegistrationAccessGrant.Scope.REGISTRATION_PAYMENT,
        expires_at=now
        + timedelta(seconds=settings.REGISTRATION_ACCESS_GRANT_EXPIRY_SECONDS),
    )
    return grant, raw_token


def get_active_registration_access_grant(token, *, now=None):
    """Resolve a token only when its hash, scope, expiry, and revocation pass."""
    now = now or timezone.now()
    try:
        token_hash = hash_grant_token(token)
    except (ValueError, UnicodeError):
        return None
    grant = RegistrationAccessGrant.objects.select_related("registration").filter(
        token_hash=token_hash,
        scope=RegistrationAccessGrant.Scope.REGISTRATION_PAYMENT,
        revoked_at__isnull=True,
        expires_at__gt=now,
    ).first()
    if grant is None or not grant_token_matches(grant, token):
        return None
    return grant


def get_registration_status_for_grant(access_token):
    """Return (registration_id, status) for an active REGISTRATION_PAYMENT grant.

    Returns None when the token does not resolve to an active grant.  Never
    accepts any other identifier (email, student number) as a lookup vector.
    """
    grant = get_active_registration_access_grant(access_token)
    if grant is None:
        return None
    reg = grant.registration
    return str(reg.registration_id), reg.status


@transaction.atomic
def issue_access_grant_from_verified_otp(session_id):
    now = timezone.now()
    try:
        current = EmailVerificationChallenge.objects.only("email").get(
            session_id=session_id,
        )
    except EmailVerificationChallenge.DoesNotExist as exc:
        raise RegistrationAccessServiceError(
            "A verified email session is required.",
            403,
        ) from exc

    try:
        challenge = get_verified_email_challenge(
            current.email,
            session_id,
            purpose=EmailVerificationChallenge.Purpose.ACCESS_RECOVERY,
            for_update=True,
        )
    except OTPServiceError as exc:
        raise RegistrationAccessServiceError(exc.detail, exc.status_code) from exc

    registration = (
        Registration.objects.select_for_update()
        .filter(college_email=challenge.email)
        .first()
    )

    challenge.is_consumed = True
    challenge.consumed_at = now
    challenge.save(update_fields=("is_consumed", "consumed_at"))

    if registration is None:
        # Return an indistinguishable decoy to the trusted server. It is never
        # persisted, so it cannot authorize any future operation.
        return None, generate_grant_token()

    grant, raw_token = issue_registration_access_grant(registration, now=now)
    return grant, raw_token
