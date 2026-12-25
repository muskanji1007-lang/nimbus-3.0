from email.utils import parseaddr

from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.validators import validate_email


CONSOLE_EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
SMTP_EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
BREVO_EMAIL_BACKEND = "anymail.backends.brevo.EmailBackend"


def _is_valid_production_sender(value):
    if not isinstance(value, str) or not value.strip():
        return False

    sender_address = parseaddr(value)[1]
    if not sender_address:
        return False

    try:
        validate_email(sender_address)
    except ValidationError:
        return False

    domain = sender_address.rpartition("@")[2].lower()
    return domain != "localhost" and not domain.endswith(".localhost")


def validate_email_backend_configuration(
    *,
    debug,
    backend,
    host,
    username,
    password,
    use_tls,
    use_ssl,
    brevo_api_key="",
    default_from_email="",
):
    if debug:
        return

    if backend == CONSOLE_EMAIL_BACKEND:
        raise ImproperlyConfigured(
            "The console email backend cannot be used when DEBUG is False. "
            "Configure a production email backend."
        )

    if backend == SMTP_EMAIL_BACKEND:
        missing_settings = [
            name
            for name, value in (
                ("EMAIL_HOST", host),
                ("EMAIL_HOST_USER", username),
                ("EMAIL_HOST_PASSWORD", password),
            )
            if not value
        ]
        if missing_settings:
            raise ImproperlyConfigured(
                "Production SMTP requires: " + ", ".join(missing_settings)
            )

        if not (use_tls or use_ssl):
            raise ImproperlyConfigured(
                "Production SMTP must use TLS or SSL."
            )
        return

    if backend == BREVO_EMAIL_BACKEND:
        missing_settings = []
        if not isinstance(brevo_api_key, str) or not brevo_api_key.strip():
            missing_settings.append("BREVO_API_KEY")
        if not isinstance(default_from_email, str) or not default_from_email.strip():
            missing_settings.append("DEFAULT_FROM_EMAIL")

        if missing_settings:
            raise ImproperlyConfigured(
                "Production Brevo requires: " + ", ".join(missing_settings)
            )
        if not _is_valid_production_sender(default_from_email):
            raise ImproperlyConfigured(
                "Production Brevo requires a valid, non-local "
                "DEFAULT_FROM_EMAIL."
            )
        return

    raise ImproperlyConfigured(
        "Unsupported production email backend."
    )
