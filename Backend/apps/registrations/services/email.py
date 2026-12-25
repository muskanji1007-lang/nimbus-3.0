from smtplib import SMTPException

from anymail.exceptions import AnymailError
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from requests.exceptions import RequestException


class EmailDeliveryError(Exception):
    pass


def send_verification_email(challenge, otp):
    body = render_to_string(
        "registrations/emails/otp.txt",
        {
            "otp": otp,
            "expiry_minutes": max(1, settings.OTP_EXPIRY_SECONDS // 60),
        },
    )
    message = EmailMultiAlternatives(
        subject="Your email verification code",
        body=body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[challenge.email],
    )

    try:
        sent_count = message.send(fail_silently=False)
    except (AnymailError, RequestException, OSError, SMTPException):
        raise EmailDeliveryError(
            "Verification email could not be sent."
        ) from None

    if sent_count != 1:
        raise EmailDeliveryError("Verification email could not be sent.")
