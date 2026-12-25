from django.core.exceptions import ValidationError
from django.core.validators import validate_email


AKGEC_EMAIL_DOMAIN = "akgec.ac.in"


def normalize_akgec_email(value):
    if not isinstance(value, str):
        raise ValidationError("Enter a valid AKGEC email address.")

    normalized = value.strip().lower()
    try:
        validate_email(normalized)
    except ValidationError as exc:
        raise ValidationError("Enter a valid AKGEC email address.") from exc

    local_part, separator, domain = normalized.rpartition("@")
    if (
        not separator
        or not local_part
        or domain != AKGEC_EMAIL_DOMAIN
    ):
        raise ValidationError(
            "Only @akgec.ac.in student email addresses are accepted."
        )

    return normalized
