from django.db import IntegrityError, transaction
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.events.models import Event

from ..models import Registration
from ..email_validation import normalize_akgec_email
from .verification import (
    OTPServiceError,
    get_verified_email_challenge,
    is_registration_open,
)


class RegistrationServiceError(Exception):
    def __init__(self, detail, status_code):
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


REGISTRATION_UNIQUE_CONSTRAINTS = {
    "uniq_reg_event_email_ci",
    "uniq_reg_event_student_no",
}


@transaction.atomic
def create_registration(event_id, validated_data):
    try:
        event = Event.objects.select_for_update().get(pk=event_id)
    except Event.DoesNotExist as exc:
        raise RegistrationServiceError("Event not found.", 404) from exc

    now = timezone.now()
    if not is_registration_open(event, now):
        raise RegistrationServiceError(
            "Registration is not open for this event.",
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
            event.pk,
            registration_data["college_email"],
            session_id,
            for_update=True,
        )
    except OTPServiceError as exc:
        raise RegistrationServiceError(exc.detail, exc.status_code) from exc

    try:
        with transaction.atomic():
            registration = Registration.objects.create(
                event=event,
                status=Registration.Status.AWAITING_PAYMENT,
                **registration_data,
            )
    except IntegrityError as exc:
        database_error = exc.__cause__
        diagnostic = getattr(database_error, "diag", None)
        constraint_name = getattr(diagnostic, "constraint_name", None)
        if constraint_name not in REGISTRATION_UNIQUE_CONSTRAINTS:
            raise
        raise RegistrationServiceError(
            "A registration already exists for this event and participant.",
            409,
        ) from exc

    challenge.is_consumed = True
    challenge.consumed_at = now
    challenge.save(update_fields=("is_consumed", "consumed_at"))
    return registration
