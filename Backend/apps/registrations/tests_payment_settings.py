from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, override_settings

from config.payments import (
    REQUIRED_REGISTRATION_FEE_PAISE,
    validate_payment_configuration,
)
from apps.registrations.services.payments import (
    RazorpayProvider,
    get_razorpay_provider,
)


VALID_TEST_KEY_ID = "rzp_test_1234567890abcd"
VALID_LIVE_KEY_ID = "rzp_live_1234567890abcd"
VALID_SECRET = "test_razorpay_key_secret"
VALID_WEBHOOK_SECRET = "test_razorpay_webhook_secret"


def valid_kwargs(**overrides):
    values = {
        "debug": False,
        "fee_paise": REQUIRED_REGISTRATION_FEE_PAISE,
        "currency": "INR",
        "mode": "test",
        "key_id": VALID_TEST_KEY_ID,
        "key_secret": VALID_SECRET,
        "webhook_secret": VALID_WEBHOOK_SECRET,
    }
    values.update(overrides)
    return values


class PaymentConfigurationTests(SimpleTestCase):
    def test_sdk_is_pinned_to_the_installed_verified_version(self):
        requirements = Path(__file__).resolve().parents[2] / "requirements.txt"
        self.assertIn("razorpay==2.0.2", requirements.read_text(encoding="utf-8"))

    def test_recovery_defaults_are_documented(self):
        env_example = Path(__file__).resolve().parents[2] / ".env.example"
        text = env_example.read_text(encoding="utf-8")
        for setting in (
            "REGISTRATION_ACCESS_OTP_REQUEST_RATE=5/hour",
            "REGISTRATION_ACCESS_OTP_RESEND_RATE=5/hour",
            "REGISTRATION_ACCESS_OTP_VERIFY_RATE=10/hour",
            "REGISTRATION_ACCESS_GRANT_RATE=5/hour",
            "REGISTRATION_ACCESS_GRANT_EXPIRY_SECONDS=900",
        ):
            with self.subTest(setting=setting):
                self.assertIn(setting, text)

    def test_valid_production_test_mode_configuration_is_allowed(self):
        validate_payment_configuration(**valid_kwargs())

    def test_valid_production_live_mode_configuration_is_allowed(self):
        validate_payment_configuration(
            **valid_kwargs(mode="live", key_id=VALID_LIVE_KEY_ID)
        )

    def test_debug_allows_absent_credentials(self):
        validate_payment_configuration(
            **valid_kwargs(
                debug=True,
                key_id="",
                key_secret="",
                webhook_secret="",
            )
        )

    def test_production_rejects_absent_credentials(self):
        with self.assertRaisesMessage(
            ImproperlyConfigured,
            "Razorpay requires: RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET, "
            "RAZORPAY_WEBHOOK_SECRET",
        ):
            validate_payment_configuration(
                **valid_kwargs(
                    key_id="",
                    key_secret="",
                    webhook_secret="",
                )
            )

    def test_partial_credentials_fail_closed_in_debug(self):
        with self.assertRaisesMessage(
            ImproperlyConfigured,
            "Razorpay requires: RAZORPAY_KEY_SECRET, RAZORPAY_WEBHOOK_SECRET",
        ):
            validate_payment_configuration(
                **valid_kwargs(
                    debug=True,
                    key_id=VALID_TEST_KEY_ID,
                    key_secret="",
                    webhook_secret="",
                )
            )

    def test_invalid_fee_fails_closed(self):
        with self.assertRaisesMessage(
            ImproperlyConfigured,
            "NIMBUS_REGISTRATION_FEE_PAISE must be 9900",
        ):
            validate_payment_configuration(**valid_kwargs(fee_paise=99))

    def test_invalid_currency_fails_closed(self):
        with self.assertRaisesMessage(
            ImproperlyConfigured,
            "NIMBUS_PAYMENT_CURRENCY must be INR",
        ):
            validate_payment_configuration(**valid_kwargs(currency="USD"))

    def test_invalid_mode_fails_closed(self):
        with self.assertRaisesMessage(
            ImproperlyConfigured,
            "RAZORPAY_MODE must be 'test' or 'live'",
        ):
            validate_payment_configuration(**valid_kwargs(mode="sandbox"))

    def test_live_mode_is_rejected_when_debug_is_true(self):
        with self.assertRaisesMessage(
            ImproperlyConfigured,
            "RAZORPAY_MODE=live cannot be used when DEBUG is True",
        ):
            validate_payment_configuration(
                **valid_kwargs(
                    debug=True,
                    mode="live",
                    key_id=VALID_LIVE_KEY_ID,
                )
            )

    def test_key_id_must_match_mode(self):
        with self.assertRaisesMessage(
            ImproperlyConfigured,
            "RAZORPAY_KEY_ID must match RAZORPAY_MODE",
        ):
            validate_payment_configuration(
                **valid_kwargs(mode="test", key_id=VALID_LIVE_KEY_ID)
            )

    def test_non_string_credentials_fail_closed(self):
        with self.assertRaisesMessage(
            ImproperlyConfigured,
            "Razorpay credentials must be strings",
        ):
            validate_payment_configuration(**valid_kwargs(key_secret=123))


class RazorpayProviderBoundaryTests(SimpleTestCase):
    def test_provider_repr_does_not_include_secrets(self):
        provider = RazorpayProvider(
            key_id=VALID_TEST_KEY_ID,
            key_secret=VALID_SECRET,
            mode="test",
        )

        rendered = repr(provider)
        self.assertEqual(rendered, "RazorpayProvider(mode='test')")
        self.assertNotIn(VALID_SECRET, rendered)
        self.assertNotIn(VALID_TEST_KEY_ID, rendered)
        self.assertTrue(provider.is_test_mode)

    @override_settings(
        DEBUG=True,
        NIMBUS_REGISTRATION_FEE_PAISE=9900,
        NIMBUS_PAYMENT_CURRENCY="INR",
        RAZORPAY_MODE="test",
        RAZORPAY_KEY_ID="",
        RAZORPAY_KEY_SECRET="",
        RAZORPAY_WEBHOOK_SECRET="",
    )
    def test_absent_debug_credentials_return_no_provider(self):
        self.assertIsNone(get_razorpay_provider())

    @override_settings(
        DEBUG=True,
        NIMBUS_REGISTRATION_FEE_PAISE=9900,
        NIMBUS_PAYMENT_CURRENCY="INR",
        RAZORPAY_MODE="test",
        RAZORPAY_KEY_ID=VALID_TEST_KEY_ID,
        RAZORPAY_KEY_SECRET=VALID_SECRET,
        RAZORPAY_WEBHOOK_SECRET=VALID_WEBHOOK_SECRET,
    )
    def test_mocked_credentials_build_provider_without_api_calls(self):
        provider = get_razorpay_provider()
        self.assertIsInstance(provider, RazorpayProvider)
        self.assertEqual(provider.mode, "test")
        self.assertEqual(provider.key_id, VALID_TEST_KEY_ID)
        self.assertNotIn(VALID_SECRET, repr(provider))
        self.assertTrue(callable(provider.create_order))

