from django.core.exceptions import ImproperlyConfigured


ALLOWED_PAYMENT_CURRENCY = "INR"
REQUIRED_REGISTRATION_FEE_PAISE = 9900
RAZORPAY_MODE_TEST = "test"
RAZORPAY_MODE_LIVE = "live"
ALLOWED_RAZORPAY_MODES = frozenset({RAZORPAY_MODE_TEST, RAZORPAY_MODE_LIVE})
RAZORPAY_KEY_PREFIXES = {
    RAZORPAY_MODE_TEST: "rzp_test_",
    RAZORPAY_MODE_LIVE: "rzp_live_",
}


def _normalized_string(value):
    if value is None:
        return ""
    if not isinstance(value, str):
        return None
    return value.strip()


def validate_payment_configuration(
    *,
    debug,
    fee_paise,
    currency,
    mode,
    key_id,
    key_secret,
    webhook_secret,
):
    if fee_paise != REQUIRED_REGISTRATION_FEE_PAISE:
        raise ImproperlyConfigured(
            "NIMBUS_REGISTRATION_FEE_PAISE must be "
            f"{REQUIRED_REGISTRATION_FEE_PAISE}."
        )

    normalized_currency = _normalized_string(currency)
    if normalized_currency != ALLOWED_PAYMENT_CURRENCY:
        raise ImproperlyConfigured(
            "NIMBUS_PAYMENT_CURRENCY must be "
            f"{ALLOWED_PAYMENT_CURRENCY}."
        )

    normalized_mode = _normalized_string(mode)
    if normalized_mode not in ALLOWED_RAZORPAY_MODES:
        raise ImproperlyConfigured(
            "RAZORPAY_MODE must be 'test' or 'live'."
        )

    if debug and normalized_mode == RAZORPAY_MODE_LIVE:
        raise ImproperlyConfigured(
            "RAZORPAY_MODE=live cannot be used when DEBUG is True."
        )

    normalized_key_id = _normalized_string(key_id)
    normalized_key_secret = _normalized_string(key_secret)
    normalized_webhook_secret = _normalized_string(webhook_secret)
    if None in (
        normalized_key_id,
        normalized_key_secret,
        normalized_webhook_secret,
    ):
        raise ImproperlyConfigured(
            "Razorpay credentials must be strings."
        )

    credentials = (
        ("RAZORPAY_KEY_ID", normalized_key_id),
        ("RAZORPAY_KEY_SECRET", normalized_key_secret),
        ("RAZORPAY_WEBHOOK_SECRET", normalized_webhook_secret),
    )
    present = [name for name, value in credentials if value]
    missing = [name for name, value in credentials if not value]

    if debug and not present:
        return

    if missing:
        raise ImproperlyConfigured(
            "Razorpay requires: " + ", ".join(missing)
        )

    expected_prefix = RAZORPAY_KEY_PREFIXES[normalized_mode]
    if not normalized_key_id.startswith(expected_prefix):
        raise ImproperlyConfigured(
            "RAZORPAY_KEY_ID must match RAZORPAY_MODE "
            f"({expected_prefix})."
        )
