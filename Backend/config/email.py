from django.core.exceptions import ImproperlyConfigured


CONSOLE_EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
SMTP_EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"


def validate_email_backend_configuration(
    *,
    debug,
    backend,
    host,
    username,
    password,
    use_tls,
    use_ssl,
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
