from django.db import IntegrityError, transaction
from django.core.exceptions import ValidationError
from django.utils import timezone

from ..models import EmailVerificationChallenge, Registration
from ..email_validation import normalize_akgec_email
from .access import issue_registration_access_grant
from .availability import is_registration_open, lock_registration_availability
from .verification import (
    OTPServiceError,
    get_verified_email_challenge,
)


class RegistrationServiceError(Exception):
    def __init__(self, detail, status_code):
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


REGISTRATION_UNIQUE_CONSTRAINTS = {
    "uniq_registration_email_ci",
    "uniq_registration_student_number",
}


@transaction.atomic
def create_registration(validated_data):
    availability = lock_registration_availability()
    now = timezone.now()
    if not is_registration_open(availability, now):
        raise RegistrationServiceError(
            "Registration is not open.",
            409,
        )

    registration_data = validated_data.copy()
    session_id = registration_data.pop("verification_session_id")
    try:
        registration_data["college_email"] = normalize_akgec_email(
            registration_data["college_email"]
        )
    except ValidationError as exc:
        raise RegistrationServiceError(
            "; ".join(exc.messages),
            400,
        ) from exc

    try:
        challenge = get_verified_email_challenge(
            registration_data["college_email"],
            session_id,
            purpose=EmailVerificationChallenge.Purpose.SIGNUP,
            for_update=True,
        )
    except OTPServiceError as exc:
        raise RegistrationServiceError(exc.detail, exc.status_code) from exc

    if Registration.objects.filter(
        college_email__iexact=registration_data["college_email"],
    ).exists() or Registration.objects.filter(
        student_number=registration_data["student_number"],
    ).exists():
        raise RegistrationServiceError(
            "A registration already exists for this participant.",
            409,
        )

    try:
        with transaction.atomic():
            registration = Registration.objects.create(
                status=Registration.Status.AWAITING_PAYMENT,
                **registration_data,
            )
            grant, access_token = issue_registration_access_grant(
                registration,
                now=now,
            )
    except IntegrityError as exc:
        database_error = exc.__cause__
        diagnostic = getattr(database_error, "diag", None)
        constraint_name = getattr(diagnostic, "constraint_name", None)
        if constraint_name not in REGISTRATION_UNIQUE_CONSTRAINTS:
            raise
        raise RegistrationServiceError(
            "A registration already exists for this participant.",
            409,
        ) from exc

    challenge.is_consumed = True
    challenge.consumed_at = now
    challenge.save(update_fields=("is_consumed", "consumed_at"))
    return registration, access_token, grant.expires_at
