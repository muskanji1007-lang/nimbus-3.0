from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from datetime import timedelta
from io import StringIO
from threading import Barrier
from unittest import skipIf
from unittest.mock import MagicMock, patch
from uuid import uuid4

import requests
import razorpay
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError, close_old_connections, connection, transaction
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from razorpay.errors import BadRequestError, GatewayError, ServerError
from rest_framework.test import APIClient

from .models import PaymentAttempt, Registration, RegistrationAccessGrant
from .services.access import hash_grant_token, issue_registration_access_grant
from .services.payments import (
    PaymentProviderConnectionError,
    PaymentProviderRejectionError,
    PaymentProviderTimeoutError,
    PaymentProviderUnknownError,
    PaymentProviderValidationError,
    RazorpayProvider,
    build_order_receipt,
)


TEST_KEY_ID = "rzp_test_1234567890abcd"
TEST_KEY_SECRET = "sentinel_razorpay_key_secret"
TEST_WEBHOOK_SECRET = "sentinel_razorpay_webhook_secret"
TEST_SERVER_TOKEN = "sentinel_registration_server_token"
RAW_PROVIDER_SENTINEL = "sentinel_raw_provider_exception_detail"

PAYMENT_SETTINGS = {
    "DEBUG": True,
    "NIMBUS_REGISTRATION_FEE_PAISE": 9900,
    "NIMBUS_PAYMENT_CURRENCY": "INR",
    "RAZORPAY_MODE": "test",
    "RAZORPAY_KEY_ID": TEST_KEY_ID,
    "RAZORPAY_KEY_SECRET": TEST_KEY_SECRET,
    "RAZORPAY_WEBHOOK_SECRET": TEST_WEBHOOK_SECRET,
    "RAZORPAY_CONNECT_TIMEOUT_SECONDS": 5,
    "RAZORPAY_READ_TIMEOUT_SECONDS": 15,
    "REGISTRATION_ACCESS_SERVER_TOKEN": TEST_SERVER_TOKEN,
}


def payment_orders_url(registration_id):
    return f"/api/registrations/{registration_id}/payment-orders/"


def create_registration_row(**overrides):
    details = {
        "full_name": "Sentinel Student",
        "student_number": "AKG2026001",
        "college_email": "sentinel.student@akgec.ac.in",
        "phone_number": "+919876543210",
        "branch": "CSE",
        "gender": "Not specified",
        "residence": "day_scholar",
    }
    details.update(overrides)
    return Registration.objects.create(**details)


def fake_order_response(*, order_id="order_Test123456789", amount=9900, currency="INR", receipt=None):
    data = {
        "id": order_id,
        "entity": "order",
        "amount": amount,
        "currency": currency,
    }
    if receipt is not None:
        data["receipt"] = receipt
    return data


def auth_headers(token, idempotency_key="idem-key-0000000001", **extra):
    headers = {}
    if token is not None:
        headers["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    if idempotency_key is not None:
        headers["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
    headers.update(extra)
    return headers


@override_settings(**PAYMENT_SETTINGS)
class RazorpayProviderOrderTests(SimpleTestCase):
    def setUp(self):
        self.provider = RazorpayProvider(
            key_id=TEST_KEY_ID,
            key_secret=TEST_KEY_SECRET,
            mode="test",
            connect_timeout_seconds=4,
            read_timeout_seconds=12,
        )

    def _mock_client(self, side_effect=None, return_value=None):
        client = MagicMock()
        if side_effect is not None:
            client.order.create.side_effect = side_effect
        else:
            client.order.create.return_value = return_value
        return client

    def test_create_order_disables_sdk_retries_and_passes_timeouts(self):
        receipt = "n3_" + "a" * 32
        client = self._mock_client(
            return_value=fake_order_response(receipt=receipt)
        )
        with patch.object(self.provider, "_build_client", return_value=client):
            order = self.provider.create_order(
                amount_paise=9900,
                currency="INR",
                receipt=receipt,
                notes={"attempt_id": "abc", "registration_id": "def"},
            )
        self.assertEqual(order["id"], "order_Test123456789")
        self.assertEqual(order["amount"], 9900)
        self.assertEqual(order["currency"], "INR")
        self.assertEqual(order["receipt"], receipt)
        client.order.create.assert_called_once_with(
            {
                "amount": 9900,
                "currency": "INR",
                "receipt": receipt,
                "notes": {"attempt_id": "abc", "registration_id": "def"},
            },
            timeout=(4, 12),
        )

    def test_build_client_explicitly_disables_retries(self):
        with patch("apps.registrations.services.payments.provider.razorpay.Client") as client_cls:
            instance = MagicMock()
            client_cls.return_value = instance
            built = self.provider._build_client()
        self.assertIs(built, instance)
        client_cls.assert_called_once_with(auth=(TEST_KEY_ID, TEST_KEY_SECRET))
        instance.enable_retry.assert_called_once_with(False)

    def test_preflight_validation_rejects_invalid_amount_currency_receipt(self):
        with patch.object(self.provider, "_build_client") as build_client:
            for kwargs in (
                {"amount_paise": 100, "currency": "INR", "receipt": "r_1"},
                {"amount_paise": True, "currency": "INR", "receipt": "r_1"},
                {"amount_paise": 9900, "currency": "USD", "receipt": "r_1"},
                {"amount_paise": 9900, "currency": "INR", "receipt": ""},
                {"amount_paise": 9900, "currency": "INR", "receipt": "r" * 41},
            ):
                with self.subTest(kwargs=kwargs):
                    with self.assertRaises(PaymentProviderValidationError) as ctx:
                        self.provider.create_order(**kwargs)
                    self.assertFalse(ctx.exception.ambiguous)
        build_client.assert_not_called()

    def test_provider_maps_sdk_and_network_errors_without_leaking_messages(self):
        cases = [
            (
                BadRequestError(RAW_PROVIDER_SENTINEL),
                PaymentProviderRejectionError,
                "provider_rejected",
                False,
            ),
            (
                GatewayError(RAW_PROVIDER_SENTINEL),
                PaymentProviderUnknownError,
                "gateway_error",
                True,
            ),
            (
                ServerError(RAW_PROVIDER_SENTINEL),
                PaymentProviderUnknownError,
                "server_error",
                True,
            ),
            (
                requests.exceptions.ConnectTimeout(RAW_PROVIDER_SENTINEL),
                PaymentProviderConnectionError,
                "connect_timeout",
                True,
            ),
            (
                requests.exceptions.ReadTimeout(RAW_PROVIDER_SENTINEL),
                PaymentProviderTimeoutError,
                "read_timeout",
                True,
            ),
            (
                requests.exceptions.ConnectionError(RAW_PROVIDER_SENTINEL),
                PaymentProviderConnectionError,
                "connection_error",
                True,
            ),
            (
                requests.exceptions.RequestException(RAW_PROVIDER_SENTINEL),
                PaymentProviderUnknownError,
                "request_error",
                True,
            ),
            (
                ValueError(RAW_PROVIDER_SENTINEL),
                PaymentProviderUnknownError,
                "invalid_provider_response",
                True,
            ),
            (
                RuntimeError(RAW_PROVIDER_SENTINEL),
                PaymentProviderUnknownError,
                "unknown_outcome",
                True,
            ),
        ]
        for exc, expected_cls, expected_code, expected_ambiguous in cases:
            with self.subTest(error=type(exc).__name__):
                client = self._mock_client(side_effect=exc)
                with patch.object(self.provider, "_build_client", return_value=client):
                    with self.assertRaises(expected_cls) as ctx:
                        self.provider.create_order(
                            amount_paise=9900,
                            currency="INR",
                            receipt="n3_" + "b" * 32,
                        )
                self.assertEqual(ctx.exception.error_code, expected_code)
                self.assertEqual(ctx.exception.ambiguous, expected_ambiguous)
                self.assertNotIn(RAW_PROVIDER_SENTINEL, ctx.exception.detail)
                self.assertEqual(client.order.create.call_count, 1)

    def test_generic_sdk_request_exception_does_not_print_sensitive_detail(self):
        class RaisingSession:
            def post(self, *args, **kwargs):
                raise requests.exceptions.RequestException(RAW_PROVIDER_SENTINEL)

        sdk_client = razorpay.Client(
            auth=(TEST_KEY_ID, TEST_KEY_SECRET),
            session=RaisingSession(),
        )
        stdout = StringIO()
        stderr = StringIO()
        with patch(
            "apps.registrations.services.payments.provider.razorpay.Client",
            return_value=sdk_client,
        ), redirect_stdout(stdout), redirect_stderr(stderr):
            with self.assertRaises(PaymentProviderUnknownError) as ctx:
                self.provider.create_order(
                    amount_paise=9900,
                    currency="INR",
                    receipt="n3_" + "d" * 32,
                )

        self.assertEqual(ctx.exception.error_code, "request_error")
        self.assertNotIn(RAW_PROVIDER_SENTINEL, stdout.getvalue())
        self.assertNotIn(RAW_PROVIDER_SENTINEL, stderr.getvalue())
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(stderr.getvalue(), "")

    def test_provider_rejects_malformed_or_mismatched_order_responses(self):
        receipt = "n3_" + "c" * 32
        invalid_responses = [
            "not-a-dict",
            {"id": "bad_id", "amount": 9900, "currency": "INR", "receipt": receipt},
            {"entity": "order", "amount": 9900, "currency": "INR", "receipt": receipt},
            {"id": "order_Valid1", "entity": "order", "currency": "INR", "receipt": receipt},
            {"id": "order_Valid1", "entity": "order", "amount": 9900, "receipt": receipt},
            {"id": "order_Valid1", "entity": "order", "amount": 9900, "currency": "INR"},
            {"id": "order_Valid1", "amount": 1, "currency": "INR", "receipt": receipt},
            {"id": "order_Valid1", "amount": True, "currency": "INR", "receipt": receipt},
            {"id": "order_Valid1", "amount": 9900, "currency": "USD", "receipt": receipt},
            {"id": "order_Valid1", "amount": 9900, "currency": "INR", "receipt": "other"},
            {"id": "order_Valid1", "entity": "payment", "amount": 9900, "currency": "INR", "receipt": receipt},
        ]
        for payload in invalid_responses:
            with self.subTest(payload=payload):
                client = self._mock_client(return_value=payload)
                with patch.object(self.provider, "_build_client", return_value=client):
                    with self.assertRaises(PaymentProviderUnknownError) as ctx:
                        self.provider.create_order(
                            amount_paise=9900,
                            currency="INR",
                            receipt=receipt,
                        )
                self.assertEqual(ctx.exception.error_code, "invalid_provider_response")
                self.assertTrue(ctx.exception.ambiguous)


@override_settings(**PAYMENT_SETTINGS)
class PaymentOrderAPITests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.registration = create_registration_row()
        self.grant, self.access_token = issue_registration_access_grant(
            self.registration
        )

    def _mock_order_side_effect(self, *, order_id="order_TestOrder001", assert_no_tx=False):
        def _create(**kwargs):
            if assert_no_tx:
                self.assertFalse(
                    connection.in_atomic_block,
                    "External Razorpay call must not run inside a DB transaction.",
                )
            return fake_order_response(
                order_id=order_id,
                amount=kwargs["amount_paise"],
                currency=kwargs["currency"],
                receipt=kwargs["receipt"],
            )

        return _create

    def test_successful_order_creation_returns_safe_checkout_payload(self):
        with patch.object(
            RazorpayProvider,
            "create_order",
            autospec=True,
            side_effect=lambda self_p, **kwargs: fake_order_response(
                order_id="order_Success001",
                amount=kwargs["amount_paise"],
                currency=kwargs["currency"],
                receipt=kwargs["receipt"],
            ),
        ) as create_order:
            response = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-success-0001"),
            )

        self.assertEqual(response.status_code, 201)
        attempt = PaymentAttempt.objects.get()
        self.assertEqual(attempt.registration, self.registration)
        self.assertEqual(attempt.amount_paise, 9900)
        self.assertEqual(attempt.currency, "INR")
        self.assertEqual(attempt.mode, "test")
        self.assertEqual(attempt.status, PaymentAttempt.Status.ORDER_CREATED)
        self.assertEqual(attempt.provider_order_id, "order_Success001")
        self.assertEqual(attempt.idempotency_key, "idem-success-0001")
        self.assertEqual(attempt.last_error_code, "")

        self.assertEqual(
            set(response.data),
            {
                "attempt_id",
                "razorpay_order_id",
                "razorpay_key_id",
                "amount_paise",
                "currency",
                "status",
                "access_expires_at",
            },
        )
        self.assertEqual(response.data["attempt_id"], str(attempt.attempt_id))
        self.assertEqual(response.data["razorpay_order_id"], "order_Success001")
        self.assertEqual(response.data["razorpay_key_id"], TEST_KEY_ID)
        self.assertEqual(response.data["amount_paise"], 9900)
        self.assertEqual(response.data["currency"], "INR")
        self.assertEqual(response.data["status"], "order_created")
        self.assertEqual(response.data["access_expires_at"], self.grant.expires_at)

        # Ensure secrets and PII are absent from response
        rendered = str(response.data)
        for secret in (
            TEST_KEY_SECRET,
            TEST_WEBHOOK_SECRET,
            TEST_SERVER_TOKEN,
            self.access_token,
            self.grant.token_hash,
            self.registration.college_email,
            self.registration.student_number,
        ):
            self.assertNotIn(secret, rendered)

        # Verify receipt and notes contain no PII
        call_kwargs = create_order.call_args.kwargs
        self.assertEqual(call_kwargs["amount_paise"], 9900)
        self.assertEqual(call_kwargs["currency"], "INR")
        self.assertEqual(call_kwargs["receipt"], build_order_receipt(attempt.attempt_id))
        self.assertLessEqual(len(call_kwargs["receipt"]), 40)
        self.assertEqual(
            call_kwargs["notes"],
            {
                "attempt_id": str(attempt.attempt_id),
                "registration_id": str(self.registration.registration_id),
            },
        )

        # Registration remains AWAITING_PAYMENT and grant last_used_at is updated
        self.registration.refresh_from_db()
        self.assertEqual(self.registration.status, Registration.Status.AWAITING_PAYMENT)
        self.grant.refresh_from_db()
        self.assertIsNotNone(self.grant.last_used_at)

    def test_ignores_browser_supplied_amount_currency_mode_status_and_owner(self):
        other_registration = create_registration_row(
            student_number="AKG2026002",
            college_email="other.student@akgec.ac.in",
        )
        with patch.object(
            RazorpayProvider,
            "create_order",
            side_effect=lambda **kwargs: fake_order_response(
                order_id="order_TamperProof01",
                amount=kwargs["amount_paise"],
                currency=kwargs["currency"],
                receipt=kwargs["receipt"],
            ),
        ) as create_order:
            response = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {
                    "amount": 1,
                    "amount_paise": 1,
                    "currency": "USD",
                    "mode": "live",
                    "status": "paid",
                    "registration_id": str(other_registration.registration_id),
                },
                format="json",
                **auth_headers(self.access_token, "idem-tamper-0001"),
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["amount_paise"], 9900)
        self.assertEqual(response.data["currency"], "INR")
        self.assertEqual(create_order.call_args.kwargs["amount_paise"], 9900)
        self.assertEqual(create_order.call_args.kwargs["currency"], "INR")
        attempt = PaymentAttempt.objects.get()
        self.assertEqual(attempt.registration, self.registration)
        self.assertEqual(attempt.mode, "test")
        self.assertEqual(attempt.status, PaymentAttempt.Status.ORDER_CREATED)

    def test_authorization_failures_are_rejected(self):
        other_registration = create_registration_row(
            student_number="AKG2026003",
            college_email="other3@akgec.ac.in",
        )
        _, other_token = issue_registration_access_grant(other_registration)

        revoked_grant, revoked_token = issue_registration_access_grant(
            other_registration
        )
        revoked_grant.revoked_at = timezone.now()
        revoked_grant.save(update_fields=("revoked_at",))

        expired_token = "E" * 43
        RegistrationAccessGrant.objects.create(
            registration=other_registration,
            token_hash=hash_grant_token(expired_token),
            expires_at=timezone.now() + timedelta(minutes=5),
        )
        RegistrationAccessGrant.objects.filter(
            token_hash=hash_grant_token(expired_token)
        ).update(
            created_at=timezone.now() - timedelta(minutes=10),
            expires_at=timezone.now() - timedelta(minutes=1),
        )

        with patch.object(RazorpayProvider, "create_order") as create_order:
            # Missing Authorization header (registration ID alone)
            res = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                **auth_headers(None, "idem-auth-missing-1"),
            )
            self.assertEqual(res.status_code, 401)
            self.assertEqual(res["WWW-Authenticate"], "Bearer")

            # Server secret passed instead of grant Bearer token
            res = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                HTTP_X_REGISTRATION_ACCESS_TOKEN=TEST_SERVER_TOKEN,
                HTTP_IDEMPOTENCY_KEY="idem-auth-secret-01",
            )
            self.assertEqual(res.status_code, 401)

            # Malformed, unknown, revoked, and expired tokens
            for bad_header in (
                "Basic abcdef",
                "Bearer short",
                f"Bearer {self.access_token} extra",
                "Bearer " + ("X" * 43),
                f"Bearer {other_token}",  # revoked when revoked_grant issued
                f"Bearer {revoked_token}",
                f"Bearer {expired_token}",
            ):
                with self.subTest(header=bad_header[:20]):
                    cache.clear()
                    res = self.client.post(
                        payment_orders_url(self.registration.registration_id),
                        {},
                        format="json",
                        HTTP_AUTHORIZATION=bad_header,
                        HTTP_IDEMPOTENCY_KEY="idem-auth-bad-0001",
                    )
                    self.assertEqual(res.status_code, 401)

            cache.clear()
            # Valid grant belonging to a different registration
            res = self.client.post(
                payment_orders_url(other_registration.registration_id),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-auth-cross-01"),
            )
            self.assertEqual(res.status_code, 403)

            # Valid grant against a nonexistent registration UUID also returns 403
            res = self.client.post(
                payment_orders_url(uuid4()),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-auth-nonexist1"),
            )
            self.assertEqual(res.status_code, 403)

        create_order.assert_not_called()
        self.assertEqual(PaymentAttempt.objects.count(), 0)

    def test_idempotency_key_validation(self):
        with patch.object(RazorpayProvider, "create_order") as create_order:
            for bad_key in (
                None,
                "",
                "short-key",
                "a" * 65,
                "valid-prefix with space",
                " valid-key-00000001",
                "valid-key-00000001\n",
                "bad$key$0000000001",
            ):
                with self.subTest(bad_key=bad_key):
                    res = self.client.post(
                        payment_orders_url(self.registration.registration_id),
                        {},
                        format="json",
                        **auth_headers(self.access_token, bad_key),
                    )
                    self.assertEqual(res.status_code, 400)
        create_order.assert_not_called()

    def test_non_object_json_body_is_rejected(self):
        res = self.client.post(
            payment_orders_url(self.registration.registration_id),
            ["not", "an", "object"],
            format="json",
            **auth_headers(self.access_token, "idem-body-list-0001"),
        )
        self.assertEqual(res.status_code, 400)

    def test_rejects_registration_not_awaiting_payment(self):
        Registration.objects.filter(pk=self.registration.pk).update(
            status=Registration.Status.CONFIRMED
        )
        with patch.object(RazorpayProvider, "create_order") as create_order:
            res = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-confirmed-0001"),
            )
        self.assertEqual(res.status_code, 409)
        create_order.assert_not_called()

    def test_fails_closed_when_credentials_missing_in_debug(self):
        with override_settings(
            RAZORPAY_KEY_ID="",
            RAZORPAY_KEY_SECRET="",
            RAZORPAY_WEBHOOK_SECRET="",
        ):
            res = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-missing-creds1"),
            )
        self.assertEqual(res.status_code, 503)
        self.assertEqual(PaymentAttempt.objects.count(), 0)

    def test_same_key_replay_returns_existing_order_without_provider_call(self):
        with patch.object(
            RazorpayProvider,
            "create_order",
            side_effect=lambda **kwargs: fake_order_response(
                order_id="order_Replay0001",
                amount=kwargs["amount_paise"],
                currency=kwargs["currency"],
                receipt=kwargs["receipt"],
            ),
        ) as create_order:
            first = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-replay-key-001"),
            )
            second = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-replay-key-001"),
            )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.data["attempt_id"], second.data["attempt_id"])
        self.assertEqual(
            first.data["razorpay_order_id"], second.data["razorpay_order_id"]
        )
        self.assertEqual(create_order.call_count, 1)
        self.assertEqual(PaymentAttempt.objects.count(), 1)

    def test_different_key_while_active_order_exists_returns_409_without_leaking_order(self):
        with patch.object(
            RazorpayProvider,
            "create_order",
            side_effect=lambda **kwargs: fake_order_response(
                order_id="order_ActiveOnly01",
                amount=kwargs["amount_paise"],
                currency=kwargs["currency"],
                receipt=kwargs["receipt"],
            ),
        ) as create_order:
            first = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-active-key-001"),
            )
            second = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-active-key-002"),
            )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 409)
        self.assertEqual(second.data["error_code"], "active_order_exists")
        self.assertNotIn("order_ActiveOnly01", str(second.data))
        self.assertEqual(create_order.call_count, 1)
        self.assertEqual(PaymentAttempt.objects.count(), 1)

    def test_conflicting_reuse_of_terminal_or_unresolved_key_is_rejected(self):
        for status_value, expected_code in (
            (PaymentAttempt.Status.CREATED, "order_in_progress"),
            (PaymentAttempt.Status.RECONCILIATION_REQUIRED, "reconciliation_required"),
            (PaymentAttempt.Status.PENDING, "payment_pending"),
            (PaymentAttempt.Status.PAID, "already_paid"),
            (PaymentAttempt.Status.FAILED, "idempotency_key_conflict"),
            (PaymentAttempt.Status.CANCELLED, "idempotency_key_conflict"),
            (PaymentAttempt.Status.EXPIRED, "idempotency_key_conflict"),
        ):
            with self.subTest(status=status_value):
                PaymentAttempt.objects.all().delete()
                key = f"idem-conflict-{status_value[:10]:0<10}"
                attempt = PaymentAttempt.objects.create(
                    registration=self.registration,
                    idempotency_key=key,
                )
                if status_value == PaymentAttempt.Status.PAID:
                    attempt.provider_order_id = "order_ConflictPaid01"
                    attempt.status = PaymentAttempt.Status.ORDER_CREATED
                    attempt.save(
                        update_fields=("provider_order_id", "status")
                    )
                    attempt.status = PaymentAttempt.Status.PENDING
                    attempt.save(update_fields=("status",))
                attempt.status = status_value
                attempt.save(update_fields=("status",))
                with patch.object(RazorpayProvider, "create_order") as create_order:
                    res = self.client.post(
                        payment_orders_url(self.registration.registration_id),
                        {},
                        format="json",
                        **auth_headers(self.access_token, key),
                    )
                self.assertEqual(res.status_code, 409)
                self.assertEqual(res.data["error_code"], expected_code)
                create_order.assert_not_called()

    def test_definitive_rejection_marks_failed_and_allows_new_key_attempt(self):
        with patch.object(
            RazorpayProvider,
            "create_order",
            side_effect=PaymentProviderRejectionError(),
        ) as rejected_call:
            failed = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-reject-key-001"),
            )
        self.assertEqual(failed.status_code, 502)
        self.assertEqual(failed.data["status"], "failed")
        self.assertEqual(failed.data["error_code"], "provider_rejected")
        self.assertEqual(rejected_call.call_count, 1)

        attempt = PaymentAttempt.objects.get()
        self.assertEqual(attempt.status, PaymentAttempt.Status.FAILED)
        self.assertEqual(attempt.last_error_code, "provider_rejected")
        self.assertIsNone(attempt.provider_order_id)

        # Reusing same failed key is rejected
        with patch.object(RazorpayProvider, "create_order") as blocked_call:
            reuse = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-reject-key-001"),
            )
        self.assertEqual(reuse.status_code, 409)
        blocked_call.assert_not_called()

        # A brand-new key can now safely create a new order
        with patch.object(
            RazorpayProvider,
            "create_order",
            side_effect=lambda **kwargs: fake_order_response(
                order_id="order_RetryNewKey1",
                amount=kwargs["amount_paise"],
                currency=kwargs["currency"],
                receipt=kwargs["receipt"],
            ),
        ):
            retried = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-reject-key-002"),
            )
        self.assertEqual(retried.status_code, 201)
        self.assertEqual(PaymentAttempt.objects.count(), 2)

    def test_ambiguous_failures_mark_reconciliation_required_and_block_retries(self):
        for exc, expected_code in (
            (PaymentProviderTimeoutError(error_code="read_timeout"), "read_timeout"),
            (PaymentProviderConnectionError(error_code="connection_error"), "connection_error"),
            (PaymentProviderUnknownError(error_code="gateway_error"), "gateway_error"),
            (PaymentProviderUnknownError(error_code="server_error"), "server_error"),
            (PaymentProviderUnknownError(error_code="invalid_provider_response"), "invalid_provider_response"),
            (RuntimeError(RAW_PROVIDER_SENTINEL), "unknown_outcome"),
        ):
            with self.subTest(error_code=expected_code):
                cache.clear()
                PaymentAttempt.objects.all().delete()
                key = f"idem-ambig-{expected_code[:12]:0<12}"
                with patch.object(
                    RazorpayProvider, "create_order", side_effect=exc
                ) as first_call:
                    res = self.client.post(
                        payment_orders_url(self.registration.registration_id),
                        {},
                        format="json",
                        **auth_headers(self.access_token, key),
                    )
                self.assertEqual(res.status_code, 503)
                self.assertEqual(res.data["status"], "reconciliation_required")
                self.assertEqual(res.data["error_code"], expected_code)
                self.assertNotIn(RAW_PROVIDER_SENTINEL, str(res.data))
                self.assertEqual(first_call.call_count, 1)

                attempt = PaymentAttempt.objects.get()
                self.assertEqual(
                    attempt.status,
                    PaymentAttempt.Status.RECONCILIATION_REQUIRED,
                )
                self.assertEqual(attempt.last_error_code, expected_code)
                self.assertEqual(attempt.idempotency_key, key)

                # Both same key and new key are blocked from blind retries
                with patch.object(RazorpayProvider, "create_order") as retry_call:
                    same_retry = self.client.post(
                        payment_orders_url(self.registration.registration_id),
                        {},
                        format="json",
                        **auth_headers(self.access_token, key),
                    )
                    new_retry = self.client.post(
                        payment_orders_url(self.registration.registration_id),
                        {},
                        format="json",
                        **auth_headers(self.access_token, "idem-new-after-ambig1"),
                    )
                self.assertEqual(same_retry.status_code, 409)
                self.assertEqual(new_retry.status_code, 409)
                retry_call.assert_not_called()

    def test_validation_error_marks_failed_and_returns_503(self):
        with patch.object(
            RazorpayProvider,
            "create_order",
            side_effect=PaymentProviderValidationError(),
        ):
            res = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-validation-001"),
            )
        self.assertEqual(res.status_code, 503)
        attempt = PaymentAttempt.objects.get()
        self.assertEqual(attempt.status, PaymentAttempt.Status.FAILED)
        self.assertEqual(attempt.last_error_code, "invalid_order_request")

    def test_db_failure_after_provider_success_blocks_duplicate_creation(self):
        original_save = PaymentAttempt.save

        def fail_on_order_created(instance, *args, **kwargs):
            if instance.status == PaymentAttempt.Status.ORDER_CREATED:
                raise DatabaseError("simulated db outage")
            return original_save(instance, *args, **kwargs)

        with patch.object(
            RazorpayProvider,
            "create_order",
            side_effect=lambda **kwargs: fake_order_response(
                order_id="order_LostCommit01",
                amount=kwargs["amount_paise"],
                currency=kwargs["currency"],
                receipt=kwargs["receipt"],
            ),
        ), patch.object(PaymentAttempt, "save", fail_on_order_created):
            res = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-db-fail-000001"),
            )
        self.assertEqual(res.status_code, 503)
        self.assertEqual(res.data["error_code"], "persistence_failed")
        attempt = PaymentAttempt.objects.get()
        self.assertEqual(attempt.status, PaymentAttempt.Status.CREATED)

        with patch.object(RazorpayProvider, "create_order") as retry_call:
            retry = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-db-fail-000002"),
            )
        self.assertEqual(retry.status_code, 409)
        retry_call.assert_not_called()

    def test_replay_mode_mismatch_returns_409(self):
        attempt = PaymentAttempt.objects.create(
            registration=self.registration,
            idempotency_key="idem-mode-mismatch1",
        )
        attempt.provider_order_id = "order_TestModeOnly1"
        attempt.status = PaymentAttempt.Status.ORDER_CREATED
        attempt.save(update_fields=("provider_order_id", "status"))
        with override_settings(
            DEBUG=False,
            RAZORPAY_MODE="live",
            RAZORPAY_KEY_ID="rzp_live_1234567890abcd",
        ):
            res = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-mode-mismatch1"),
            )
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.data["error_code"], "mode_mismatch")

    def test_logs_never_contain_secrets_tokens_pii_or_raw_provider_errors(self):
        request_id = str(uuid4())
        with self.assertLogs("apps.registrations", level="INFO") as captured:
            with patch.object(
                RazorpayProvider,
                "create_order",
                side_effect=RuntimeError(RAW_PROVIDER_SENTINEL),
            ):
                res = self.client.post(
                    payment_orders_url(self.registration.registration_id),
                    {},
                    format="json",
                    **auth_headers(
                        self.access_token,
                        "idem-logging-check1",
                        HTTP_X_REQUEST_ID=request_id,
                    ),
                )
        self.assertEqual(res.status_code, 503)
        output = "\n".join(captured.output)
        self.assertIn(request_id, output)
        for forbidden in (
            self.access_token,
            self.grant.token_hash,
            TEST_KEY_SECRET,
            TEST_WEBHOOK_SECRET,
            TEST_SERVER_TOKEN,
            RAW_PROVIDER_SENTINEL,
            self.registration.college_email,
            self.registration.student_number,
        ):
            self.assertNotIn(forbidden, output)

    def test_payment_attempt_lifecycle_and_db_constraints(self):
        attempt = PaymentAttempt.objects.create(
            registration=self.registration,
            idempotency_key="idem-lifecycle-0001",
        )
        attempt.provider_order_id = "order_Immutable001"
        attempt.status = PaymentAttempt.Status.ORDER_CREATED
        attempt.save(update_fields=("provider_order_id", "status"))
        # Cannot overwrite provider_order_id
        attempt.provider_order_id = "order_Different001"
        with self.assertRaises(ValidationError):
            attempt.save(update_fields=("provider_order_id",))
        attempt.refresh_from_db()

        # Cannot mutate idempotency_key
        attempt.idempotency_key = "idem-lifecycle-9999"
        with self.assertRaises(ValidationError):
            attempt.save(update_fields=("idempotency_key",))
        attempt.refresh_from_db()

        # Queryset bulk update blocks provider_order_id and idempotency_key
        with self.assertRaises(ValidationError):
            PaymentAttempt.objects.filter(pk=attempt.pk).update(
                provider_order_id="order_Bypass0001"
            )
        with self.assertRaises(ValidationError):
            PaymentAttempt.objects.filter(pk=attempt.pk).update(
                idempotency_key="idem-bypass-0001"
            )

        # Partial unique constraint blocks second active attempt on same registration
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PaymentAttempt.objects.create(
                    registration=self.registration,
                    idempotency_key="idem-lifecycle-0002",
                    status=PaymentAttempt.Status.CREATED,
                )

        # Invalid status transition blocked
        attempt.status = PaymentAttempt.Status.FAILED
        attempt.save(update_fields=("status",))
        attempt.status = PaymentAttempt.Status.ORDER_CREATED
        with self.assertRaises(ValidationError):
            attempt.save(update_fields=("status",))

        # CheckConstraint blocks order_created without provider_order_id
        invalid_attempt = PaymentAttempt.objects.create(
            registration=self.registration,
            idempotency_key="idem-no-order-id-01",
        )
        invalid_attempt.status = PaymentAttempt.Status.ORDER_CREATED
        with self.assertRaises(ValidationError):
            invalid_attempt.save(update_fields=("status",))

    def test_payment_order_create_is_throttled_on_its_own_scope(self):
        with patch.object(
            RazorpayProvider,
            "create_order",
            side_effect=lambda **kwargs: fake_order_response(
                order_id="order_Throttle001",
                amount=kwargs["amount_paise"],
                currency=kwargs["currency"],
                receipt=kwargs["receipt"],
            ),
        ):
            for idx in range(10):
                res = self.client.post(
                    payment_orders_url(self.registration.registration_id),
                    {},
                    format="json",
                    **auth_headers(self.access_token, "idem-throttle-key01"),
                )
                self.assertIn(res.status_code, (200, 201), msg=f"call {idx}")
            throttled = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-throttle-key01"),
            )
        self.assertEqual(throttled.status_code, 429)


@override_settings(**PAYMENT_SETTINGS)
class PaymentOrderTransactionTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        cache.clear()
        self.registration = create_registration_row()
        self.grant, self.access_token = issue_registration_access_grant(
            self.registration
        )

    def test_external_razorpay_call_runs_outside_database_transaction(self):
        in_atomic_flags = []

        def fake_create(**kwargs):
            in_atomic_flags.append(connection.in_atomic_block)
            return fake_order_response(
                order_id="order_NoTxHeld001",
                amount=kwargs["amount_paise"],
                currency=kwargs["currency"],
                receipt=kwargs["receipt"],
            )

        with patch.object(RazorpayProvider, "create_order", side_effect=fake_create):
            res = APIClient().post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-notx-key-0001"),
            )

        self.assertEqual(res.status_code, 201)
        self.assertEqual(in_atomic_flags, [False])

    def test_integrity_error_race_recovers_deterministically(self):
        # Simulate another concurrent transaction committing an ORDER_CREATED
        # attempt before our INSERT hits IntegrityError (cannot use two live
        # write transactions on a single SQLite connection inside atomic()).
        winner_same_key = PaymentAttempt(
            registration=self.registration,
            amount_paise=9900,
            currency="INR",
            mode="test",
            idempotency_key="idem-race-same-0001",
            status=PaymentAttempt.Status.ORDER_CREATED,
            provider_order_id="order_RaceWinner01",
        )
        original_filter = PaymentAttempt.objects.filter
        create_attempted = {"flag": False}

        def raising_create(**kwargs):
            create_attempted["flag"] = True
            raise IntegrityError("duplicate key")

        def filter_with_winner(*args, **kwargs):
            if create_attempted["flag"] and kwargs.get("idempotency_key") == "idem-race-same-0001":
                qs = MagicMock()
                qs.first.return_value = winner_same_key
                return qs
            return original_filter(*args, **kwargs)

        with patch.object(
            PaymentAttempt.objects, "create", side_effect=raising_create
        ), patch.object(
            PaymentAttempt.objects, "filter", side_effect=filter_with_winner
        ), patch.object(RazorpayProvider, "create_order") as create_order:
            replay = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-race-same-0001"),
            )
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.data["razorpay_order_id"], "order_RaceWinner01")
        create_order.assert_not_called()

        # Simulate a competing transaction committing an active attempt with a
        # DIFFERENT idempotency key before our INSERT hits IntegrityError.
        cache.clear()
        create_attempted["flag"] = False
        winner_other_key = PaymentAttempt(
            registration=self.registration,
            amount_paise=9900,
            currency="INR",
            mode="test",
            idempotency_key="idem-race-other-0001",
            status=PaymentAttempt.Status.CREATED,
        )

        def filter_with_other_active(*args, **kwargs):
            if create_attempted["flag"] and "status__in" in kwargs:
                qs = MagicMock()
                qs.first.return_value = winner_other_key
                return qs
            return original_filter(*args, **kwargs)

        with patch.object(
            PaymentAttempt.objects, "create", side_effect=raising_create
        ), patch.object(
            PaymentAttempt.objects, "filter", side_effect=filter_with_other_active
        ), patch.object(RazorpayProvider, "create_order") as create_order:
            conflict = self.client.post(
                payment_orders_url(self.registration.registration_id),
                {},
                format="json",
                **auth_headers(self.access_token, "idem-race-other-0002"),
            )
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.data["error_code"], "order_in_progress")
        create_order.assert_not_called()

    @skipIf(
        connection.vendor == "sqlite",
        "Requires PostgreSQL row-level locking; SQLite shared-memory raises table-locked errors.",
    )
    def test_concurrent_requests_create_at_most_one_provider_order(self):
        # NOTE: On SQLite, table-level locking may serialize differently from
        # PostgreSQL row locking; PostgreSQL concurrency remains UNVERIFIED.
        for keys in (
            ("idem-conc-same-0001", "idem-conc-same-0001"),
            ("idem-conc-diff-0001", "idem-conc-diff-0002"),
        ):
            with self.subTest(keys=keys):
                PaymentAttempt.objects.all().delete()
                cache.clear()
                barrier = Barrier(2)
                provider_calls = []

                def fake_create(**kwargs):
                    provider_calls.append(kwargs["receipt"])
                    return fake_order_response(
                        order_id="order_Concurrent001",
                        amount=kwargs["amount_paise"],
                        currency=kwargs["currency"],
                        receipt=kwargs["receipt"],
                    )

                def invoke(key):
                    close_old_connections()
                    try:
                        barrier.wait(timeout=10)
                        try:
                            return APIClient().post(
                                payment_orders_url(
                                    self.registration.registration_id
                                ),
                                {},
                                format="json",
                                **auth_headers(self.access_token, key),
                            ).status_code
                        except DatabaseError:
                            return 503
                    finally:
                        close_old_connections()

                with patch.object(
                    RazorpayProvider, "create_order", side_effect=fake_create
                ):
                    with ThreadPoolExecutor(max_workers=2) as executor:
                        statuses = list(executor.map(invoke, keys))

                self.assertEqual(len(provider_calls), 1, msg=f"statuses={statuses}")
                self.assertEqual(PaymentAttempt.objects.count(), 1)
                self.assertIn(201, statuses)
