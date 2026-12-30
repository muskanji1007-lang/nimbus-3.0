import json
import logging
from smtplib import SMTPException
from time import perf_counter

from anymail.exceptions import AnymailError
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from requests.exceptions import RequestException, Timeout as RequestTimeout

from config.email import BREVO_EMAIL_BACKEND

logger = logging.getLogger(__name__)


class EmailDeliveryError(Exception):
    pass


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


def _email_error_category(error):
    if isinstance(error, RequestTimeout):
        return "provider_timeout"
    if isinstance(error, AnymailError):
        return "provider_error"
    if isinstance(error, RequestException):
        return "transport_error"
    if isinstance(error, (OSError, SMTPException)):
        return "transport_error"
    return "send_error"


def send_verification_email(challenge, otp, *, request_id=None):
    provider = (
        "brevo"
        if settings.EMAIL_BACKEND == BREVO_EMAIL_BACKEND
        else "configured_email_backend"
    )
    student_name = (
        challenge.email.partition("@")[0]
        .replace(".", " ")
        .replace("_", " ")
        .replace("-", " ")
        .title()
    )
    context = {
        "student_name": student_name,
        "otp": otp,
        "expiry_minutes": max(1, settings.OTP_EXPIRY_SECONDS // 60),
    }
    access_recovery = getattr(challenge, "purpose", "signup") == "access_recovery"
    if access_recovery:
        text_template = "registrations/emails/otp_access.txt"
        html_template = "registrations/emails/otp_access.html"
        subject = "Your NIMBUS 3.0 registration access code"
    else:
        text_template = "registrations/emails/otp.txt"
        html_template = "registrations/emails/otp.html"
        subject = "Your NIMBUS 3.0 verification code"
    body = render_to_string(text_template, context)
    html_body = render_to_string(html_template, context)
    message = EmailMultiAlternatives(
        subject=subject,
        body=body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[challenge.email],
    )
    message.attach_alternative(html_body, "text/html")

    send_started_at = perf_counter()
    _log_event(
        "info",
        "otp.email_send_started",
        request_id,
        provider=provider,
    )
    try:
        sent_count = message.send(fail_silently=False)
    except (AnymailError, RequestException, OSError, SMTPException) as error:
        _log_event(
            "error",
            "otp.email_send_failed",
            request_id,
            provider=provider,
            error_category=_email_error_category(error),
            elapsed_ms=round((perf_counter() - send_started_at) * 1000),
        )
        raise EmailDeliveryError(
            "Verification email could not be sent."
        ) from None
    except Exception:
        _log_event(
            "error",
            "otp.email_send_failed",
            request_id,
            provider=provider,
            error_category="unexpected_send_error",
            elapsed_ms=round((perf_counter() - send_started_at) * 1000),
        )
        # Keep the existing unhandled-error response status while preventing
        # provider details from appearing in Django's exception traceback.
        raise RuntimeError("Verification email send failed.") from None

    if sent_count != 1:
        _log_event(
            "error",
            "otp.email_send_failed",
            request_id,
            provider=provider,
            error_category="not_accepted",
            elapsed_ms=round((perf_counter() - send_started_at) * 1000),
        )
        raise EmailDeliveryError("Verification email could not be sent.")

    _log_event(
        "info",
        "otp.email_send_completed",
        request_id,
        provider=provider,
        outcome="accepted",
        elapsed_ms=round((perf_counter() - send_started_at) * 1000),
    )
