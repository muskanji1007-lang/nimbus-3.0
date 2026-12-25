class ConfirmationEmailError(Exception):
    pass


class PaymentVerificationUnavailable(ConfirmationEmailError):
    pass


PAYMENT_VERIFICATION_UNAVAILABLE_MESSAGE = (
    "Payment verification has not been implemented; confirmation emails are disabled."
)


def send_confirmation_email(registration):
    raise PaymentVerificationUnavailable(
        PAYMENT_VERIFICATION_UNAVAILABLE_MESSAGE
    )


def deliver_confirmation_email(registration_id):
    raise PaymentVerificationUnavailable(
        PAYMENT_VERIFICATION_UNAVAILABLE_MESSAGE
    )
