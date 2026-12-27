from smtplib import SMTPException

from anymail.exceptions import AnymailError
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from requests.exceptions import RequestException


class EmailDeliveryError(Exception):
    pass


def send_verification_email(challenge, otp):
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
    body = render_to_string(
        "registrations/emails/otp.txt",
        context,
    )
    html_body = render_to_string(
        "registrations/emails/otp.html",
        context,
    )
    message = EmailMultiAlternatives(
        subject="Your NIMBUS 3.0 verification code",
        body=body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[challenge.email],
    )
    message.attach_alternative(html_body, "text/html")

    try:
        sent_count = message.send(fail_silently=False)
    except (AnymailError, RequestException, OSError, SMTPException):
        raise EmailDeliveryError(
            "Verification email could not be sent."
        ) from None

    if sent_count != 1:
        raise EmailDeliveryError("Verification email could not be sent.")
