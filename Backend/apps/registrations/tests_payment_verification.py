from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import hashlib
import hmac
import json
from threading import Barrier, Event as ThreadEvent, Lock
from time import monotonic
from unittest import skipIf
from unittest.mock import MagicMock, patch
from uuid import uuid4

import requests
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError, close_old_connections, connection, connections, transaction
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from razorpay.errors import BadRequestError, GatewayError, ServerError
from rest_framework.test import APIClient

from .models import (
    PaymentAttempt,
    PaymentConfirmationOutbox,
    PaymentTransaction,
    PaymentWebhookEvent,
    Registration,
    RegistrationAccessGrant,
)
from .services.access import hash_grant_token, issue_registration_access_grant
from .services.payments import (
    PaymentVerificationServiceError,
    PaymentProviderConnectionError,
    PaymentProviderRejectionError,
    PaymentProviderTimeoutError,
    PaymentProviderUnknownError,
    PaymentSignatureVerificationError,
    RazorpayProvider,
)
from .services.payments.verification import (
    _finalize_webhook_event,
    _reserve_or_claim_webhook_event,
    _settle_provider_payment_locked,
)
from .services.confirmation_email import enqueue_confirmation_email_locked


TEST_KEY_ID = "rzp_test_1234567890abcd"
TEST_KEY_SECRET = "sentinel_razorpay_key_secret"
TEST_WEBHOOK_SECRET = "sentinel_razorpay_webhook_secret"
TEST_SERVER_TOKEN = "sentinel_registration_server_token"
RAW_PROVIDER_SENTINEL = "sentinel_raw_provider_exception_detail"

VERIFY_URL = "/api/payments/verify/"
WEBHOOK_URL = "/api/payments/razorpay/webhook/"

PAYMENT_SETTINGS = {
    "DEBUG": True,
    "EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend",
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


def sign_checkout(order_id, payment_id, secret=TEST_KEY_SECRET):
    message = f"{order_id}|{payment_id}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def sign_webhook(raw_body: bytes, secret=TEST_WEBHOOK_SECRET):
    return hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


def create_registration_row(**overrides):
    details = {
        "full_name": "Sentinel Student",
        "student_number": "AKG2026101",
        "college_email": "phase4.student@akgec.ac.in",
        "phone_number": "+919876543210",
        "branch": "CSE",
        "gender": "Not specified",
        "residence": "day_scholar",
    }
    details.update(overrides)
    return Registration.objects.create(**details)


def create_order_attempt(
    registration,
    *,
    idempotency_key="idem-phase4-key-0001",
    order_id="order_Phase4Test001",
    status=PaymentAttempt.Status.ORDER_CREATED,
):
    attempt = PaymentAttempt.objects.create(
        registration=registration,
        idempotency_key=idempotency_key,
    )
    attempt.provider_order_id = order_id
    if status != PaymentAttempt.Status.CREATED:
        attempt.status = status
    attempt.save()
    return attempt


def fake_payment_entity(
    *,
    payment_id="pay_Phase4Test001",
    order_id="order_Phase4Test001",
    amount=9900,
    currency="INR",
    status="captured",
):
    return {
        "id": payment_id,
        "entity": "payment",
        "order_id": order_id,
        "amount": amount,
        "currency": currency,
        "status": status,
    }


def bearer_headers(token):
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}


def webhook_bytes(event_type, *, payment_id=None, order_id=None, extra_whitespace=True):
    payload_data = {}
    if order_id is not None:
        payload_data["order"] = {
            "entity": {
                "id": order_id,
                "entity": "order",
                "amount": 9900,
                "currency": "INR",
                "status": "paid" if event_type == "order.paid" else "attempted",
            }
        }
    if payment_id is not None:
        payload_data["payment"] = {
            "entity": {
                "id": payment_id,
                "entity": "payment",
                "order_id": order_id or "",
                "amount": 9900,
                "currency": "INR",
                "status": event_type.split(".")[-1],
            }
        }
    body = {"event": event_type, "payload": payload_data}
    if extra_whitespace:
        return json.dumps(body, indent=2, sort_keys=False).encode("utf-8")
    return json.dumps(body, separators=(",", ":")).encode("utf-8")


@override_settings(**PAYMENT_SETTINGS)
class RazorpayProviderVerificationTests(SimpleTestCase):
    def setUp(self):
        self.provider = RazorpayProvider(
            key_id=TEST_KEY_ID,
            key_secret=TEST_KEY_SECRET,
            mode="test",
            connect_timeout_seconds=3,
            read_timeout_seconds=9,
        )

    def test_verify_checkout_signature_valid_and_invalid(self):
        sig = sign_checkout("order_Valid001", "pay_Valid001")
        self.assertTrue(
            self.provider.verify_checkout_signature(
                razorpay_order_id="order_Valid001",
                razorpay_payment_id="pay_Valid001",
                razorpay_signature=sig,
            )
        )
        for bad_sig in (
            sign_checkout("order_Valid001", "pay_Valid001", secret="wrong-secret"),
            "not-hex",
            sig.upper(),
            "",
        ):
            with self.subTest(bad_sig=bad_sig[:12]):
                with self.assertRaises(PaymentSignatureVerificationError):
                    self.provider.verify_checkout_signature(
                        razorpay_order_id="order_Valid001",
                        razorpay_payment_id="pay_Valid001",
                        razorpay_signature=bad_sig,
                    )

    def test_verify_webhook_signature_uses_exact_raw_bytes(self):
        raw = b'{\n  "event": "payment.captured",  "payload": {}\n}'
        sig = sign_webhook(raw)
        self.assertTrue(
            self.provider.verify_webhook_signature(
                raw_body=raw,
                signature=sig,
                webhook_secret=TEST_WEBHOOK_SECRET,
            )
        )
        # Re-serialized compact JSON must fail signature check
        compact = json.dumps(json.loads(raw), separators=(",", ":")).encode("utf-8")
        with self.assertRaises(PaymentSignatureVerificationError):
            self.provider.verify_webhook_signature(
                raw_body=compact,
                signature=sig,
                webhook_secret=TEST_WEBHOOK_SECRET,
            )
        # Invalid UTF-8 bytes fail closed
        with self.assertRaises(PaymentSignatureVerificationError):
            self.provider.verify_webhook_signature(
                raw_body=b"\xff\xfe",
                signature=sig,
                webhook_secret=TEST_WEBHOOK_SECRET,
            )

    def test_fetch_payment_validates_response_and_sanitizes_errors(self):
        client = MagicMock()
        client.payment.fetch.return_value = {
            **fake_payment_entity(payment_id="pay_Fetch001", order_id="order_Fetch001"),
            "email": "private@akgec.ac.in",
            "card": {"last4": "4242"},
        }
        with patch.object(self.provider, "_build_client", return_value=client):
            result = self.provider.fetch_payment("pay_Fetch001")
        self.assertEqual(
            result,
            {
                "id": "pay_Fetch001",
                "order_id": "order_Fetch001",
                "amount": 9900,
                "currency": "INR",
                "status": "captured",
            },
        )
        client.payment.fetch.assert_called_once_with("pay_Fetch001", timeout=(3, 9))

        for exc, expected_cls in (
            (BadRequestError(RAW_PROVIDER_SENTINEL), PaymentProviderRejectionError),
            (GatewayError(RAW_PROVIDER_SENTINEL), PaymentProviderUnknownError),
            (ServerError(RAW_PROVIDER_SENTINEL), PaymentProviderUnknownError),
            (requests.exceptions.ReadTimeout(RAW_PROVIDER_SENTINEL), PaymentProviderTimeoutError),
            (requests.exceptions.ConnectionError(RAW_PROVIDER_SENTINEL), PaymentProviderConnectionError),
            (ValueError(RAW_PROVIDER_SENTINEL), PaymentProviderUnknownError),
        ):
            with self.subTest(exc=type(exc).__name__):
                failing = MagicMock()
                failing.payment.fetch.side_effect = exc
                with patch.object(self.provider, "_build_client", return_value=failing):
                    with self.assertRaises(expected_cls) as ctx:
                        self.provider.fetch_payment("pay_Fetch001")
                self.assertNotIn(RAW_PROVIDER_SENTINEL, ctx.exception.detail)
                self.assertEqual(failing.payment.fetch.call_count, 1)


@override_settings(**PAYMENT_SETTINGS)
class CheckoutPaymentVerificationAPITests(TestCase):
    def setUp(self):
        cache.clear()
        mail.outbox.clear()
        self.client = APIClient()
        self.registration = create_registration_row()
        self.grant, self.access_token = issue_registration_access_grant(
            self.registration
        )
        self.attempt = create_order_attempt(self.registration)

    def _payload(
        self,
        *,
        order_id=None,
        payment_id="pay_Phase4Test001",
        signature=None,
        **extra,
    ):
        oid = order_id or self.attempt.provider_order_id
        sig = signature if signature is not None else sign_checkout(oid, payment_id)
        return {
            "razorpay_order_id": oid,
            "razorpay_payment_id": payment_id,
            "razorpay_signature": sig,
            **extra,
        }

    def test_valid_captured_payment_confirms_registration_without_email(self):
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_Cap001",
                order_id=self.attempt.provider_order_id,
            ),
        ) as fetch_mock:
            res = self.client.post(
                VERIFY_URL,
                self._payload(
                    payment_id="pay_Cap001",
                    amount=1,
                    currency="USD",
                    status="paid",
                    registration_id="ignored",
                ),
                format="json",
                **bearer_headers(self.access_token),
            )

        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data["accepted"])
        self.assertEqual(res.data["payment_status"], "captured")
        self.assertEqual(res.data["registration_status"], "confirmed")
        self.assertEqual(res.data["amount_paise"], 9900)
        self.assertEqual(res.data["currency"], "INR")
        fetch_mock.assert_called_once_with("pay_Cap001")

        self.attempt.refresh_from_db()
        self.registration.refresh_from_db()
        tx = PaymentTransaction.objects.get()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.PAID)
        self.assertEqual(self.registration.status, Registration.Status.CONFIRMED)
        self.assertEqual(tx.provider_payment_id, "pay_Cap001")
        self.assertTrue(tx.is_accepted)
        self.assertFalse(tx.is_duplicate_capture)
        self.assertIsNotNone(tx.captured_at)
        # Phase 4 must NOT send confirmation emails (Phase 5 scope).
        self.assertEqual(len(mail.outbox), 0)

        # Ensure secrets/PII never appear in response.
        rendered = str(res.data)
        for secret in (
            TEST_KEY_SECRET,
            TEST_WEBHOOK_SECRET,
            self.access_token,
            self.grant.token_hash,
            self.registration.college_email,
        ):
            self.assertNotIn(secret, rendered)

    def test_repeated_verification_of_same_captured_payment_is_idempotent(self):
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_Repeat001",
                order_id=self.attempt.provider_order_id,
            ),
        ):
            first = self.client.post(
                VERIFY_URL,
                self._payload(payment_id="pay_Repeat001"),
                format="json",
                **bearer_headers(self.access_token),
            )
            second = self.client.post(
                VERIFY_URL,
                self._payload(payment_id="pay_Repeat001"),
                format="json",
                **bearer_headers(self.access_token),
            )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.data["transaction_id"], second.data["transaction_id"])
        self.assertEqual(PaymentTransaction.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 0)

    def test_invalid_signature_missing_fields_and_wrong_auth_rejected(self):
        with patch.object(RazorpayProvider, "fetch_payment") as fetch_mock:
            # Missing bearer token
            res = self.client.post(VERIFY_URL, self._payload(), format="json")
            self.assertEqual(res.status_code, 401)

            # Invalid signature
            res = self.client.post(
                VERIFY_URL,
                self._payload(signature="a" * 64),
                format="json",
                **bearer_headers(self.access_token),
            )
            self.assertEqual(res.status_code, 400)
            self.assertEqual(res.data["error_code"], "invalid_signature")

            # Missing / malformed fields
            for bad_payload in (
                {},
                {"razorpay_order_id": "bad", "razorpay_payment_id": "pay_1", "razorpay_signature": "a" * 64},
                {"razorpay_order_id": self.attempt.provider_order_id, "razorpay_payment_id": "bad", "razorpay_signature": "a" * 64},
                {"razorpay_order_id": self.attempt.provider_order_id, "razorpay_payment_id": "pay_1", "razorpay_signature": "short"},
            ):
                with self.subTest(bad_payload=bad_payload):
                    res = self.client.post(
                        VERIFY_URL,
                        bad_payload,
                        format="json",
                        **bearer_headers(self.access_token),
                    )
                    self.assertEqual(res.status_code, 400)

        fetch_mock.assert_not_called()
        self.registration.refresh_from_db()
        self.assertEqual(self.registration.status, Registration.Status.AWAITING_PAYMENT)

    def test_wrong_registration_ownership_and_payment_id_replay_rejected(self):
        other_reg = create_registration_row(
            student_number="AKG2026102",
            college_email="other102@akgec.ac.in",
        )
        _, other_token = issue_registration_access_grant(other_reg)
        other_attempt = create_order_attempt(
            other_reg,
            idempotency_key="idem-other-key-0001",
            order_id="order_OtherReg001",
        )

        # Grant for reg A cannot verify order owned by reg B
        with patch.object(RazorpayProvider, "fetch_payment") as fetch_mock:
            res = self.client.post(
                VERIFY_URL,
                self._payload(
                    order_id=other_attempt.provider_order_id,
                    payment_id="pay_Cross001",
                ),
                format="json",
                **bearer_headers(self.access_token),
            )
        self.assertEqual(res.status_code, 403)
        fetch_mock.assert_not_called()

        # Payment ID recorded on reg A cannot be replayed against reg B
        PaymentTransaction.objects.create(
            payment_attempt=self.attempt,
            registration=self.registration,
            amount_paise=9900,
            currency="INR",
            mode="test",
            status=PaymentTransaction.Status.CAPTURED,
            provider_payment_id="pay_ReplayBlocked01",
            provider_order_id=self.attempt.provider_order_id,
            is_accepted=True,
        )
        with patch.object(RazorpayProvider, "fetch_payment") as fetch_mock:
            res = self.client.post(
                VERIFY_URL,
                self._payload(
                    order_id=other_attempt.provider_order_id,
                    payment_id="pay_ReplayBlocked01",
                ),
                format="json",
                **bearer_headers(other_token),
            )
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.data["error_code"], "payment_id_conflict")
        fetch_mock.assert_not_called()

    def test_order_amount_and_currency_mismatches_do_not_confirm(self):
        cases = [
            (
                fake_payment_entity(
                    payment_id="pay_MismatchOrd01",
                    order_id="order_Different001",
                ),
                "order_mismatch",
            ),
            (
                fake_payment_entity(
                    payment_id="pay_MismatchAmt01",
                    order_id=self.attempt.provider_order_id,
                    amount=100,
                ),
                "amount_mismatch",
            ),
            (
                fake_payment_entity(
                    payment_id="pay_MismatchCur01",
                    order_id=self.attempt.provider_order_id,
                    currency="USD",
                ),
                "currency_mismatch",
            ),
        ]
        for fetched, expected_code in cases:
            with self.subTest(expected_code=expected_code):
                with patch.object(
                    RazorpayProvider, "fetch_payment", return_value=fetched
                ):
                    res = self.client.post(
                        VERIFY_URL,
                        self._payload(payment_id=fetched["id"]),
                        format="json",
                        **bearer_headers(self.access_token),
                    )
                self.assertEqual(res.status_code, 409)
                self.assertEqual(res.data["error_code"], expected_code)
                self.registration.refresh_from_db()
                self.assertEqual(
                    self.registration.status, Registration.Status.AWAITING_PAYMENT
                )

    def test_authorized_and_failed_payments_never_confirm_registration(self):
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_Auth001",
                order_id=self.attempt.provider_order_id,
                status="authorized",
            ),
        ):
            auth_res = self.client.post(
                VERIFY_URL,
                self._payload(payment_id="pay_Auth001"),
                format="json",
                **bearer_headers(self.access_token),
            )
        self.assertEqual(auth_res.status_code, 409)
        self.assertEqual(auth_res.data["error_code"], "payment_not_captured")
        self.assertFalse(auth_res.data["accepted"])
        self.registration.refresh_from_db()
        self.assertEqual(self.registration.status, Registration.Status.AWAITING_PAYMENT)

        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_Fail001",
                order_id=self.attempt.provider_order_id,
                status="failed",
            ),
        ):
            fail_res = self.client.post(
                VERIFY_URL,
                self._payload(payment_id="pay_Fail001"),
                format="json",
                **bearer_headers(self.access_token),
            )
        self.assertEqual(fail_res.status_code, 409)
        self.assertEqual(fail_res.data["error_code"], "payment_failed")

        # Second failed payment ID is preserved alongside the first!
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_Fail002",
                order_id=self.attempt.provider_order_id,
                status="failed",
            ),
        ):
            fail_res_2 = self.client.post(
                VERIFY_URL,
                self._payload(payment_id="pay_Fail002"),
                format="json",
                **bearer_headers(self.access_token),
            )
        self.assertEqual(fail_res_2.status_code, 409)
        self.assertEqual(
            set(
                PaymentTransaction.objects.filter(
                    status=PaymentTransaction.Status.FAILED
                ).values_list("provider_payment_id", flat=True)
            ),
            {"pay_Fail001", "pay_Fail002"},
        )
        # Attempt stays open so retry capture on the same order succeeds.
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_RetryOk001",
                order_id=self.attempt.provider_order_id,
                status="captured",
            ),
        ):
            ok_res = self.client.post(
                VERIFY_URL,
                self._payload(payment_id="pay_RetryOk001"),
                format="json",
                **bearer_headers(self.access_token),
            )
        self.assertEqual(ok_res.status_code, 200)
        self.registration.refresh_from_db()
        self.assertEqual(self.registration.status, Registration.Status.CONFIRMED)
        self.assertEqual(PaymentTransaction.objects.count(), 4)

    def test_second_captured_payment_is_flagged_without_overwriting_accepted(self):
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_FirstCap01",
                order_id=self.attempt.provider_order_id,
            ),
        ):
            first = self.client.post(
                VERIFY_URL,
                self._payload(payment_id="pay_FirstCap01"),
                format="json",
                **bearer_headers(self.access_token),
            )
        self.assertEqual(first.status_code, 200)

        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_SecondCap02",
                order_id=self.attempt.provider_order_id,
            ),
        ):
            second = self.client.post(
                VERIFY_URL,
                self._payload(payment_id="pay_SecondCap02"),
                format="json",
                **bearer_headers(self.access_token),
            )

        self.assertEqual(second.status_code, 409)
        self.assertTrue(second.data["duplicate_capture"])
        self.assertFalse(second.data["accepted"])
        first_tx = PaymentTransaction.objects.get(provider_payment_id="pay_FirstCap01")
        second_tx = PaymentTransaction.objects.get(provider_payment_id="pay_SecondCap02")
        self.assertTrue(first_tx.is_accepted)
        self.assertFalse(first_tx.is_duplicate_capture)
        self.assertFalse(second_tx.is_accepted)
        self.assertTrue(second_tx.is_duplicate_capture)
        self.assertEqual(second_tx.last_error_code, "duplicate_capture")

    def test_provider_timeout_returns_503_without_failing_or_confirming(self):
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            side_effect=PaymentProviderTimeoutError(
                error_code="read_timeout",
                detail="Payment status could not be verified. Please try again later.",
            ),
        ):
            res = self.client.post(
                VERIFY_URL,
                self._payload(payment_id="pay_Timeout001"),
                format="json",
                **bearer_headers(self.access_token),
            )
        self.assertEqual(res.status_code, 503)
        self.assertEqual(res.data["error_code"], "read_timeout")
        self.registration.refresh_from_db()
        self.assertEqual(self.registration.status, Registration.Status.AWAITING_PAYMENT)
        self.assertEqual(PaymentTransaction.objects.count(), 0)

    def test_single_accepted_payment_db_constraint_and_lifecycle_guards(self):
        first = PaymentTransaction.objects.create(
            payment_attempt=self.attempt,
            registration=self.registration,
            amount_paise=9900,
            currency="INR",
            mode="test",
            status=PaymentTransaction.Status.CAPTURED,
            provider_payment_id="pay_DbAccepted01",
            provider_order_id=self.attempt.provider_order_id,
            is_accepted=True,
        )
        # Second accepted transaction on same registration fails at DB level.
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PaymentTransaction.objects.create(
                    payment_attempt=self.attempt,
                    registration=self.registration,
                    amount_paise=9900,
                    currency="INR",
                    mode="test",
                    status=PaymentTransaction.Status.CAPTURED,
                    provider_payment_id="pay_DbAccepted02",
                    provider_order_id=self.attempt.provider_order_id,
                    is_accepted=True,
                )
        # Cannot downgrade captured or unset is_accepted
        first.status = PaymentTransaction.Status.FAILED
        with self.assertRaises(ValidationError):
            first.save(update_fields=("status",))
        first.refresh_from_db()
        first.is_accepted = False
        with self.assertRaises(ValidationError):
            first.save(update_fields=("is_accepted",))
        # Cannot bulk-update is_accepted or status
        with self.assertRaises(ValidationError):
            PaymentTransaction.objects.filter(pk=first.pk).update(is_accepted=False)
        with self.assertRaises(ValidationError):
            PaymentTransaction.objects.filter(pk=first.pk).update(status="failed")
        # Non-captured cannot be accepted
        with self.assertRaises(ValidationError):
            PaymentTransaction.objects.create(
                payment_attempt=self.attempt,
                registration=self.registration,
                amount_paise=9900,
                currency="INR",
                mode="test",
                status=PaymentTransaction.Status.AUTHORIZED,
                provider_payment_id="pay_DbBadAccept01",
                provider_order_id=self.attempt.provider_order_id,
                is_accepted=True,
            )


@override_settings(**PAYMENT_SETTINGS)
class RazorpayWebhookAPITests(TestCase):
    def setUp(self):
        cache.clear()
        mail.outbox.clear()
        self.client = APIClient()
        self.registration = create_registration_row()
        self.attempt = create_order_attempt(self.registration)

    def _post_webhook(
        self,
        raw_body: bytes,
        *,
        event_id="evt_Phase4Test001",
        signature=None,
    ):
        headers = {}
        if event_id is not None:
            headers["HTTP_X_RAZORPAY_EVENT_ID"] = event_id
        if signature is None:
            signature = sign_webhook(raw_body)
        if signature != "":
            headers["HTTP_X_RAZORPAY_SIGNATURE"] = signature
        return self.client.post(
            WEBHOOK_URL,
            data=raw_body,
            content_type="application/json",
            **headers,
        )

    def test_stale_received_webhook_is_reclaimed_and_old_claim_cannot_finalize(self):
        raw = webhook_bytes(
            "payment.captured",
            payment_id="pay_LeaseStale001",
            order_id=self.attempt.provider_order_id,
        )
        digest = hashlib.sha256(raw).hexdigest()
        original, duplicate = _reserve_or_claim_webhook_event(
            provider_event_id="evt_LeaseStale001",
            event_type="payment.captured",
            payload_digest=digest,
            mode="test",
        )
        self.assertFalse(duplicate)
        old_token = original.processing_claim_token
        PaymentWebhookEvent.objects.filter(pk=original.pk).update(
            processing_lease_expires_at=timezone.now() - timedelta(seconds=1)
        )

        reclaimed, duplicate = _reserve_or_claim_webhook_event(
            provider_event_id="evt_LeaseStale001",
            event_type="payment.captured",
            payload_digest=digest,
            mode="test",
        )

        self.assertFalse(duplicate)
        new_token = reclaimed.processing_claim_token
        self.assertNotEqual(new_token, old_token)
        self.assertGreater(reclaimed.processing_lease_expires_at, timezone.now())
        with self.assertRaises(PaymentVerificationServiceError) as raised:
            _finalize_webhook_event(
                original.pk,
                claim_token=old_token,
                processing_status=PaymentWebhookEvent.ProcessingStatus.PROCESSED,
            )
        self.assertEqual(raised.exception.error_code, "lease_lost")
        reclaimed.refresh_from_db()
        self.assertEqual(
            reclaimed.processing_status,
            PaymentWebhookEvent.ProcessingStatus.RECEIVED,
        )
        self.assertEqual(reclaimed.processing_claim_token, new_token)

    def test_active_received_webhook_is_not_reclaimed(self):
        raw = webhook_bytes(
            "payment.captured",
            payment_id="pay_LeaseActive001",
            order_id=self.attempt.provider_order_id,
        )
        digest = hashlib.sha256(raw).hexdigest()
        active, duplicate = _reserve_or_claim_webhook_event(
            provider_event_id="evt_LeaseActive001",
            event_type="payment.captured",
            payload_digest=digest,
            mode="test",
        )
        self.assertFalse(duplicate)
        original_token = active.processing_claim_token

        with self.assertRaises(PaymentVerificationServiceError) as raised:
            _reserve_or_claim_webhook_event(
                provider_event_id="evt_LeaseActive001",
                event_type="payment.captured",
                payload_digest=digest,
                mode="test",
            )

        self.assertEqual(raised.exception.error_code, "event_in_progress")
        active.refresh_from_db()
        self.assertEqual(active.processing_claim_token, original_token)

    def test_old_webhook_worker_cannot_settle_after_lease_reclaim(self):
        raw = webhook_bytes(
            "payment.captured",
            payment_id="pay_LeaseFence001",
            order_id=self.attempt.provider_order_id,
        )
        digest = hashlib.sha256(raw).hexdigest()
        claimed_by_new_worker = []

        def expire_and_reclaim(_payment_id):
            event = PaymentWebhookEvent.objects.get(
                provider_event_id="evt_LeaseFence001"
            )
            PaymentWebhookEvent.objects.filter(pk=event.pk).update(
                processing_lease_expires_at=timezone.now() - timedelta(seconds=1)
            )
            reclaimed, duplicate = _reserve_or_claim_webhook_event(
                provider_event_id="evt_LeaseFence001",
                event_type="payment.captured",
                payload_digest=digest,
                mode="test",
            )
            self.assertFalse(duplicate)
            claimed_by_new_worker.append(reclaimed.processing_claim_token)
            return fake_payment_entity(
                payment_id=_payment_id,
                order_id=self.attempt.provider_order_id,
                status="captured",
            )

        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            side_effect=expire_and_reclaim,
        ):
            response = self._post_webhook(raw, event_id="evt_LeaseFence001")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["error_code"], "lease_lost")
        self.assertEqual(PaymentTransaction.objects.count(), 0)
        self.registration.refresh_from_db()
        self.assertEqual(
            self.registration.status, Registration.Status.AWAITING_PAYMENT
        )
        event = PaymentWebhookEvent.objects.get(
            provider_event_id="evt_LeaseFence001"
        )
        self.assertEqual(
            event.processing_status,
            PaymentWebhookEvent.ProcessingStatus.RECEIVED,
        )
        self.assertEqual(
            event.processing_claim_token, claimed_by_new_worker[0]
        )

    def test_missing_or_invalid_signature_rejected_without_processing(self):
        raw = webhook_bytes(
            "payment.captured",
            payment_id="pay_WhSig001",
            order_id=self.attempt.provider_order_id,
        )
        with patch.object(RazorpayProvider, "fetch_payment") as fetch_mock:
            missing = self._post_webhook(raw, signature="")
            invalid = self._post_webhook(raw, signature="b" * 64)
            no_evt = self._post_webhook(raw, event_id=None)

        self.assertEqual(missing.status_code, 403)
        self.assertEqual(invalid.status_code, 403)
        self.assertEqual(no_evt.status_code, 400)
        fetch_mock.assert_not_called()
        self.assertEqual(PaymentWebhookEvent.objects.count(), 0)

    def test_captured_webhook_with_raw_whitespace_confirms_and_deduplicates(self):
        raw = webhook_bytes(
            "payment.captured",
            payment_id="pay_WhCap001",
            order_id=self.attempt.provider_order_id,
            extra_whitespace=True,
        )
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_WhCap001",
                order_id=self.attempt.provider_order_id,
                status="captured",
            ),
        ) as fetch_mock:
            first = self._post_webhook(raw, event_id="evt_WhCap001")
            dup = self._post_webhook(raw, event_id="evt_WhCap001")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.data["status"], "processed")
        self.assertEqual(dup.status_code, 200)
        self.assertEqual(dup.data["status"], "duplicate")
        self.assertEqual(fetch_mock.call_count, 1)

        self.registration.refresh_from_db()
        self.attempt.refresh_from_db()
        self.assertEqual(self.registration.status, Registration.Status.CONFIRMED)
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.PAID)
        self.assertEqual(PaymentWebhookEvent.objects.count(), 1)
        self.assertEqual(PaymentTransaction.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 0)

    def test_out_of_order_authorized_and_failed_do_not_downgrade_capture(self):
        cap_raw = webhook_bytes(
            "payment.captured",
            payment_id="pay_OrderCap001",
            order_id=self.attempt.provider_order_id,
        )
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_OrderCap001",
                order_id=self.attempt.provider_order_id,
                status="captured",
            ),
        ):
            self.assertEqual(
                self._post_webhook(cap_raw, event_id="evt_OrderCap001").status_code,
                200,
            )

        # Late authorized webhook for same payment ID must not downgrade
        auth_raw = webhook_bytes(
            "payment.authorized",
            payment_id="pay_OrderCap001",
            order_id=self.attempt.provider_order_id,
        )
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_OrderCap001",
                order_id=self.attempt.provider_order_id,
                status="authorized",
            ),
        ):
            self.assertEqual(
                self._post_webhook(auth_raw, event_id="evt_OrderAuth001").status_code,
                200,
            )

        # Late failed webhook for another payment ID must not downgrade registration
        fail_raw = webhook_bytes(
            "payment.failed",
            payment_id="pay_LateFail002",
            order_id=self.attempt.provider_order_id,
        )
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_LateFail002",
                order_id=self.attempt.provider_order_id,
                status="failed",
            ),
        ):
            self.assertEqual(
                self._post_webhook(fail_raw, event_id="evt_LateFail002").status_code,
                200,
            )

        self.registration.refresh_from_db()
        self.attempt.refresh_from_db()
        cap_tx = PaymentTransaction.objects.get(provider_payment_id="pay_OrderCap001")
        fail_tx = PaymentTransaction.objects.get(provider_payment_id="pay_LateFail002")
        self.assertEqual(self.registration.status, Registration.Status.CONFIRMED)
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.PAID)
        self.assertEqual(cap_tx.status, PaymentTransaction.Status.CAPTURED)
        self.assertTrue(cap_tx.is_accepted)
        self.assertEqual(fail_tx.status, PaymentTransaction.Status.FAILED)

    def test_late_capture_after_failed_attempt_and_expired_grant_succeeds(self):
        # Create an expired access grant for this registration.
        expired_token = "G" * 43
        RegistrationAccessGrant.objects.create(
            registration=self.registration,
            token_hash=hash_grant_token(expired_token),
            expires_at=timezone.now() + timedelta(minutes=5),
        )
        RegistrationAccessGrant.objects.filter(
            token_hash=hash_grant_token(expired_token)
        ).update(
            created_at=timezone.now() - timedelta(hours=2),
            expires_at=timezone.now() - timedelta(hours=1),
        )

        # Mark attempt failed (no other active attempt exists).
        self.attempt.status = PaymentAttempt.Status.FAILED
        self.attempt.save(update_fields=("status",))

        raw = webhook_bytes(
            "payment.captured",
            payment_id="pay_LateCapAfterFail01",
            order_id=self.attempt.provider_order_id,
        )
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_LateCapAfterFail01",
                order_id=self.attempt.provider_order_id,
                status="captured",
            ),
        ):
            res = self._post_webhook(raw, event_id="evt_LateCapAfterFail01")

        self.assertEqual(res.status_code, 200)
        self.attempt.refresh_from_db()
        self.registration.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.PAID)
        self.assertEqual(self.registration.status, Registration.Status.CONFIRMED)

    def test_order_paid_without_payment_does_not_confirm_registration(self):
        raw = webhook_bytes(
            "order.paid",
            payment_id=None,
            order_id=self.attempt.provider_order_id,
        )
        with patch.object(RazorpayProvider, "fetch_payment") as fetch_mock:
            res = self._post_webhook(raw, event_id="evt_OrderPaidOnly01")
        self.assertEqual(res.status_code, 200)
        fetch_mock.assert_not_called()
        self.registration.refresh_from_db()
        self.assertEqual(self.registration.status, Registration.Status.AWAITING_PAYMENT)

    def test_order_paid_with_captured_payment_verifies_and_confirms(self):
        raw = webhook_bytes(
            "order.paid",
            payment_id="pay_OrderPaidCap01",
            order_id=self.attempt.provider_order_id,
        )
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_OrderPaidCap01",
                order_id=self.attempt.provider_order_id,
                status="captured",
            ),
        ):
            res = self._post_webhook(raw, event_id="evt_OrderPaidCap01")
        self.assertEqual(res.status_code, 200)
        self.registration.refresh_from_db()
        self.assertEqual(self.registration.status, Registration.Status.CONFIRMED)

    def test_webhook_db_failure_marks_failed_and_allows_safe_retry(self):
        raw = webhook_bytes(
            "payment.captured",
            payment_id="pay_WhRetry001",
            order_id=self.attempt.provider_order_id,
        )
        original_create = PaymentTransaction.objects.create

        def fail_once(*args, **kwargs):
            raise DatabaseError("simulated db error")

        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_WhRetry001",
                order_id=self.attempt.provider_order_id,
            ),
        ), patch.object(PaymentTransaction.objects, "create", side_effect=fail_once):
            failed_res = self._post_webhook(raw, event_id="evt_WhRetry001")

        self.assertEqual(failed_res.status_code, 503)
        event = PaymentWebhookEvent.objects.get(provider_event_id="evt_WhRetry001")
        self.assertEqual(event.processing_status, PaymentWebhookEvent.ProcessingStatus.FAILED)
        self.registration.refresh_from_db()
        self.assertEqual(self.registration.status, Registration.Status.AWAITING_PAYMENT)

        # Retry with the same event ID now succeeds durably.
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_WhRetry001",
                order_id=self.attempt.provider_order_id,
            ),
        ), patch.object(PaymentTransaction.objects, "create", side_effect=original_create):
            retry_res = self._post_webhook(raw, event_id="evt_WhRetry001")

        self.assertEqual(retry_res.status_code, 200)
        event.refresh_from_db()
        self.assertEqual(event.processing_status, PaymentWebhookEvent.ProcessingStatus.PROCESSED)
        self.registration.refresh_from_db()
        self.assertEqual(self.registration.status, Registration.Status.CONFIRMED)

    def test_webhook_logs_never_expose_secrets_signatures_or_pii(self):
        raw = webhook_bytes(
            "payment.captured",
            payment_id="pay_WhLog001",
            order_id=self.attempt.provider_order_id,
        )
        sig = sign_webhook(raw)
        with self.assertLogs("apps.registrations", level="INFO") as captured:
            with patch.object(
                RazorpayProvider,
                "fetch_payment",
                return_value=fake_payment_entity(
                    payment_id="pay_WhLog001",
                    order_id=self.attempt.provider_order_id,
                ),
            ):
                res = self._post_webhook(raw, event_id="evt_WhLog001", signature=sig)
        self.assertEqual(res.status_code, 200)
        output = "\n".join(captured.output)
        for forbidden in (
            TEST_KEY_SECRET,
            TEST_WEBHOOK_SECRET,
            sig,
            self.registration.college_email,
            self.registration.student_number,
        ):
            self.assertNotIn(forbidden, output)

    def test_duplicate_event_id_with_different_payload_digest_returns_409(self):
        raw1 = webhook_bytes(
            "payment.captured",
            payment_id="pay_Digest001",
            order_id=self.attempt.provider_order_id,
        )
        raw2 = webhook_bytes(
            "payment.failed",
            payment_id="pay_Digest002",
            order_id=self.attempt.provider_order_id,
        )
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_Digest001",
                order_id=self.attempt.provider_order_id,
            ),
        ):
            self.assertEqual(
                self._post_webhook(raw1, event_id="evt_Digest001").status_code,
                200,
            )
        conflict = self._post_webhook(raw2, event_id="evt_Digest001")
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.data["error_code"], "event_digest_mismatch")


@override_settings(**PAYMENT_SETTINGS)
class PaymentVerificationConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        cache.clear()
        self.registration = create_registration_row()
        self.grant, self.access_token = issue_registration_access_grant(
            self.registration
        )
        self.attempt = create_order_attempt(self.registration)

    @skipIf(
        connection.vendor != "postgresql",
        "Requires PostgreSQL pg_stat_activity and row-level locks.",
    )
    def test_webhook_lease_expiring_while_waiting_for_settlement_lock_is_rejected(self):
        lease_expires_at = timezone.now() + timedelta(seconds=30)
        claim_token = uuid4()
        event = PaymentWebhookEvent.objects.create(
            provider_event_id="evt_LeaseExpiresDuringLock01",
            event_type="payment.captured",
            payload_digest="b" * 64,
            processing_status=PaymentWebhookEvent.ProcessingStatus.RECEIVED,
            processing_claim_token=claim_token,
            processing_lease_expires_at=lease_expires_at,
            mode="test",
        )
        worker_connection_ready = ThreadEvent()
        initial_lease_check_passed = ThreadEvent()
        worker_backend_pid = []
        clock_lock = Lock()
        clock_now = [lease_expires_at - timedelta(seconds=1)]
        clock_calls = [0]

        def controlled_now():
            with clock_lock:
                clock_calls[0] += 1
                current_time = clock_now[0]
                if clock_calls[0] == 1:
                    initial_lease_check_passed.set()
                return current_time

        def settle_from_webhook_worker():
            close_old_connections()
            try:
                worker_connection = connections["default"]
                with worker_connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    worker_backend_pid.append(cursor.fetchone()[0])
                worker_connection_ready.set()

                try:
                    # This thread has its own Django connection and transaction.
                    # PostgreSQL should show it waiting on the test thread's
                    # registration-row lock before the test advances the clock.
                    with transaction.atomic():
                        locked_event = (
                            PaymentWebhookEvent.objects.select_for_update().get(
                                pk=event.pk
                            )
                        )
                        _settle_provider_payment_locked(
                            attempt_pk=self.attempt.pk,
                            provider_payment=fake_payment_entity(
                                payment_id="pay_LeaseExpiresDuringLock01",
                                order_id=self.attempt.provider_order_id,
                                status="captured",
                            ),
                            provider_mode="test",
                            source="webhook",
                            webhook_event=locked_event,
                            webhook_claim_token=claim_token,
                        )
                    return "settled"
                except PaymentVerificationServiceError as exc:
                    # Let the error leave atomic() first so Django rolls back
                    # the worker transaction before reporting the fence result.
                    return exc.error_code
            finally:
                connections["default"].close()

        with patch(
            "apps.registrations.services.payments.verification.timezone.now",
            side_effect=controlled_now,
        ):
            with ThreadPoolExecutor(max_workers=1) as executor:
                with transaction.atomic():
                    Registration.objects.select_for_update().get(
                        pk=self.registration.pk
                    )
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_backend_pid()")
                        blocker_backend_pid = cursor.fetchone()[0]

                    future = executor.submit(settle_from_webhook_worker)
                    self.assertTrue(
                        worker_connection_ready.wait(timeout=10),
                        "Worker did not establish its PostgreSQL connection.",
                    )
                    self.assertTrue(
                        initial_lease_check_passed.wait(timeout=10),
                        "Worker did not pass initial lease validation.",
                    )

                    worker_pid = worker_backend_pid[0]
                    self.assertNotEqual(
                        worker_pid,
                        blocker_backend_pid,
                        "Worker and test must use separate PostgreSQL connections.",
                    )
                    deadline = monotonic() + 10
                    last_activity = None
                    confirmed_blocker_pids = []
                    while monotonic() < deadline:
                        with connection.cursor() as cursor:
                            cursor.execute(
                                """
                                SELECT wait_event_type, wait_event,
                                       pg_blocking_pids(pid)
                                FROM pg_stat_activity
                                WHERE pid = %s
                                """,
                                [worker_pid],
                            )
                            last_activity = cursor.fetchone()
                        if last_activity is not None:
                            wait_event_type, wait_event, blocking_pids = last_activity
                            confirmed_blocker_pids = blocking_pids or []
                            if (
                                wait_event_type == "Lock"
                                and blocker_backend_pid in confirmed_blocker_pids
                            ):
                                break
                        ThreadEvent().wait(0.01)
                    else:
                        self.fail(
                            "Worker never appeared blocked by the test connection: "
                            f"worker_pid={worker_pid}, "
                            f"expected_blocker_pid={blocker_backend_pid}, "
                            f"last_activity={last_activity!r}, "
                            f"blocking_pids={confirmed_blocker_pids!r}."
                        )

                    # PostgreSQL has confirmed the worker is waiting on this
                    # connection's row lock. Only now make the lease expired.
                    with clock_lock:
                        clock_now[0] = lease_expires_at + timedelta(seconds=1)

                # Exiting atomic() releases the registration lock. The worker
                # then acquires it and the final lease check sees expired time.
                result = future.result(timeout=10)

        self.assertEqual(result, "lease_lost")
        self.assertEqual(PaymentTransaction.objects.count(), 0)
        self.assertEqual(
            PaymentTransaction.objects.filter(is_accepted=True).count(), 0
        )
        self.registration.refresh_from_db()
        self.attempt.refresh_from_db()
        event.refresh_from_db()
        self.assertEqual(
            self.registration.status, Registration.Status.AWAITING_PAYMENT
        )
        self.assertNotEqual(self.attempt.status, PaymentAttempt.Status.PAID)
        self.assertEqual(
            event.processing_status, PaymentWebhookEvent.ProcessingStatus.RECEIVED
        )
        self.assertEqual(event.processing_claim_token, claim_token)
        self.assertEqual(mail.outbox, [])

    def test_external_fetch_runs_outside_database_transaction_for_verify_and_webhook(self):
        in_atomic_verify = []
        in_atomic_webhook = []

        def fake_fetch_verify(payment_id):
            in_atomic_verify.append(connection.in_atomic_block)
            return fake_payment_entity(
                payment_id=payment_id,
                order_id=self.attempt.provider_order_id,
                status="authorized",
            )

        def fake_fetch_webhook(payment_id):
            in_atomic_webhook.append(connection.in_atomic_block)
            return fake_payment_entity(
                payment_id=payment_id,
                order_id=self.attempt.provider_order_id,
                status="captured",
            )

        with patch.object(RazorpayProvider, "fetch_payment", side_effect=fake_fetch_verify):
            res_verify = APIClient().post(
                VERIFY_URL,
                {
                    "razorpay_order_id": self.attempt.provider_order_id,
                    "razorpay_payment_id": "pay_NoTxVerify01",
                    "razorpay_signature": sign_checkout(
                        self.attempt.provider_order_id, "pay_NoTxVerify01"
                    ),
                },
                format="json",
                **bearer_headers(self.access_token),
            )

        raw = webhook_bytes(
            "payment.captured",
            payment_id="pay_NoTxWebhook01",
            order_id=self.attempt.provider_order_id,
        )
        with patch.object(RazorpayProvider, "fetch_payment", side_effect=fake_fetch_webhook):
            res_webhook = APIClient().post(
                WEBHOOK_URL,
                data=raw,
                content_type="application/json",
                HTTP_X_RAZORPAY_EVENT_ID="evt_NoTxWebhook01",
                HTTP_X_RAZORPAY_SIGNATURE=sign_webhook(raw),
            )

        self.assertEqual(res_verify.status_code, 409)
        self.assertEqual(res_webhook.status_code, 200)
        self.assertEqual(in_atomic_verify, [False])
        self.assertEqual(in_atomic_webhook, [False])

    @skipIf(
        connection.vendor == "sqlite",
        "Requires PostgreSQL row-level locking; SQLite shared-memory raises table-locked errors.",
    )
    def test_concurrent_captures_accept_at_most_one_payment(self):
        barrier = Barrier(2)
        payment_ids = ("pay_ConcCap001", "pay_ConcCap002")

        def fake_fetch(payment_id):
            return fake_payment_entity(
                payment_id=payment_id,
                order_id=self.attempt.provider_order_id,
                status="captured",
            )

        def submit(payment_id):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return APIClient().post(
                    VERIFY_URL,
                    {
                        "razorpay_order_id": self.attempt.provider_order_id,
                        "razorpay_payment_id": payment_id,
                        "razorpay_signature": sign_checkout(
                            self.attempt.provider_order_id, payment_id
                        ),
                    },
                    format="json",
                    **bearer_headers(self.access_token),
                ).status_code
            finally:
                close_old_connections()

        with patch.object(RazorpayProvider, "fetch_payment", side_effect=fake_fetch):
            with ThreadPoolExecutor(max_workers=2) as executor:
                statuses = list(executor.map(submit, payment_ids))

        self.assertCountEqual(statuses, [200, 409])
        self.assertEqual(
            PaymentTransaction.objects.filter(is_accepted=True).count(), 1
        )
        self.assertEqual(
            PaymentTransaction.objects.filter(is_duplicate_capture=True).count(), 1
        )

    @skipIf(
        connection.vendor == "sqlite",
        "Requires PostgreSQL row-level locking for Checkout/webhook settlement.",
    )
    def test_checkout_and_webhook_concurrent_capture_settle_once(self):
        request_barrier = Barrier(2)
        fetch_barrier = Barrier(2)
        payment_id = "pay_CrossSourceConc01"

        def fake_fetch(payment_id_arg):
            self.assertEqual(payment_id_arg, payment_id)
            fetch_barrier.wait(timeout=10)
            return fake_payment_entity(
                payment_id=payment_id,
                order_id=self.attempt.provider_order_id,
                status="captured",
            )

        raw = webhook_bytes(
            "payment.captured",
            payment_id=payment_id,
            order_id=self.attempt.provider_order_id,
        )

        def submit_checkout():
            close_old_connections()
            try:
                request_barrier.wait(timeout=10)
                response = APIClient().post(
                    VERIFY_URL,
                    {
                        "razorpay_order_id": self.attempt.provider_order_id,
                        "razorpay_payment_id": payment_id,
                        "razorpay_signature": sign_checkout(
                            self.attempt.provider_order_id, payment_id
                        ),
                    },
                    format="json",
                    **bearer_headers(self.access_token),
                )
                return response.status_code, response.data
            finally:
                close_old_connections()

        def submit_webhook():
            close_old_connections()
            try:
                request_barrier.wait(timeout=10)
                response = APIClient().post(
                    WEBHOOK_URL,
                    data=raw,
                    content_type="application/json",
                    HTTP_X_RAZORPAY_EVENT_ID="evt_CrossSourceConc01",
                    HTTP_X_RAZORPAY_SIGNATURE=sign_webhook(raw),
                )
                return response.status_code, response.data
            finally:
                close_old_connections()

        with patch.object(RazorpayProvider, "fetch_payment", side_effect=fake_fetch):
            with ThreadPoolExecutor(max_workers=2) as executor:
                checkout_future = executor.submit(submit_checkout)
                webhook_future = executor.submit(submit_webhook)
                checkout_status, checkout_data = checkout_future.result(timeout=30)
                webhook_status, webhook_data = webhook_future.result(timeout=30)

        self.assertEqual(checkout_status, 200)
        self.assertTrue(checkout_data["accepted"])
        self.assertEqual(webhook_status, 200)
        self.assertEqual(webhook_data["status"], "processed")
        self.assertEqual(
            PaymentTransaction.objects.filter(is_accepted=True).count(), 1
        )
        self.assertEqual(PaymentTransaction.objects.count(), 1)
        self.assertFalse(
            PaymentTransaction.objects.get().is_duplicate_capture
        )
        self.registration.refresh_from_db()
        self.attempt.refresh_from_db()
        self.assertEqual(self.registration.status, Registration.Status.CONFIRMED)
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.PAID)
        self.assertFalse(self.attempt.manual_reconciliation_required)
        event = PaymentWebhookEvent.objects.get(
            provider_event_id="evt_CrossSourceConc01"
        )
        self.assertEqual(
            event.processing_status,
            PaymentWebhookEvent.ProcessingStatus.PROCESSED,
        )
        self.assertIsNone(event.processing_claim_token)
        self.assertIsNone(event.processing_lease_expires_at)

    @skipIf(
        connection.vendor == "sqlite",
        "Requires PostgreSQL row-level locking to prove exclusive stale-lease reclaim.",
    )
    def test_two_workers_competing_for_stale_event_get_only_one_lease(self):
        stale_token = uuid4()
        digest = "a" * 64
        PaymentWebhookEvent.objects.create(
            provider_event_id="evt_LeaseRace0001",
            event_type="payment.captured",
            payload_digest=digest,
            processing_status=PaymentWebhookEvent.ProcessingStatus.RECEIVED,
            processing_claim_token=stale_token,
            processing_lease_expires_at=timezone.now() - timedelta(seconds=1),
            mode="test",
        )
        barrier = Barrier(2)

        def claim():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    event, duplicate = _reserve_or_claim_webhook_event(
                        provider_event_id="evt_LeaseRace0001",
                        event_type="payment.captured",
                        payload_digest=digest,
                        mode="test",
                    )
                    return "claimed", event.processing_claim_token, duplicate
                except PaymentVerificationServiceError as exc:
                    return "rejected", exc.error_code, False
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(lambda _index: claim(), range(2)))

        claimed = [outcome for outcome in outcomes if outcome[0] == "claimed"]
        rejected = [outcome for outcome in outcomes if outcome[0] == "rejected"]
        self.assertEqual(len(claimed), 1, outcomes)
        self.assertEqual(claimed[0][2], False)
        self.assertEqual(len(rejected), 1, outcomes)
        self.assertEqual(rejected[0][1], "event_in_progress")
        event = PaymentWebhookEvent.objects.get(
            provider_event_id="evt_LeaseRace0001"
        )
        self.assertEqual(event.processing_claim_token, claimed[0][1])
        self.assertGreater(event.processing_lease_expires_at, timezone.now())


# ---------------------------------------------------------------------------
# Phase 4 regression tests: late-capture / competing-attempt settlement
# ---------------------------------------------------------------------------


def _make_registration(**overrides):
    """Create a unique Registration for a test."""
    base = {
        "full_name": "Regression Student",
        "student_number": "REGR0000001",
        "college_email": "regr.student@akgec.ac.in",
        "phone_number": "+919876543210",
        "branch": "CSE",
        "gender": "Not specified",
        "residence": "day_scholar",
    }
    base.update(overrides)
    return Registration.objects.create(**base)


def _make_attempt(registration, *, order_id, idempotency_key, status=PaymentAttempt.Status.ORDER_CREATED):
    """Create a PaymentAttempt directly at the given status."""
    attempt = PaymentAttempt.objects.create(
        registration=registration,
        idempotency_key=idempotency_key,
    )
    attempt.provider_order_id = order_id
    if status != PaymentAttempt.Status.CREATED:
        attempt.status = status
    attempt.save()
    return attempt


def _webhook_raw(event_type, *, payment_id, order_id):
    """Build a minimal signed webhook body for one payment."""
    body = {
        "event": event_type,
        "payload": {
            "payment": {
                "entity": {
                    "id": payment_id,
                    "entity": "payment",
                    "order_id": order_id,
                    "amount": 9900,
                    "currency": "INR",
                    "status": event_type.split(".")[-1],
                }
            }
        },
    }
    return json.dumps(body, separators=(",", ":")).encode("utf-8")


def _post_webhook(client, raw_body, *, event_id):
    sig = hmac.new(
        TEST_WEBHOOK_SECRET.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    return client.post(
        WEBHOOK_URL,
        data=raw_body,
        content_type="application/json",
        HTTP_X_RAZORPAY_EVENT_ID=event_id,
        HTTP_X_RAZORPAY_SIGNATURE=sig,
    )


@override_settings(**PAYMENT_SETTINGS)
class LateCaptureFallbackTests(TestCase):
    """Regression suite for Phase 4 settlement bug.

    Verifies every required scenario from the task specification.
    """

    def setUp(self):
        cache.clear()
        mail.outbox.clear()
        self.client = APIClient()

    # ------------------------------------------------------------------
    # Test 1 – Late capture from failed Attempt A, no newer attempt
    # ------------------------------------------------------------------
    def test_1_late_capture_failed_attempt_no_newer_attempt(self):
        """Attempt A is failed; Razorpay later reports it as captured.
        No other attempt exists.  Settlement must fully confirm.
        """
        reg = _make_registration(student_number="R0001", college_email="r0001@akgec.ac.in")
        attempt_a = _make_attempt(reg, order_id="order_LateCapA001", idempotency_key="idem-late-a-001")
        attempt_a.status = PaymentAttempt.Status.FAILED
        attempt_a.save(update_fields=("status",))

        raw = _webhook_raw("payment.captured", payment_id="pay_LateCapA001", order_id="order_LateCapA001")
        with patch.object(RazorpayProvider, "fetch_payment",
                          return_value=fake_payment_entity(
                              payment_id="pay_LateCapA001",
                              order_id="order_LateCapA001")):
            res = _post_webhook(self.client, raw, event_id="evt_LateCapA001")

        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["status"], "processed")

        attempt_a.refresh_from_db()
        reg.refresh_from_db()
        tx = PaymentTransaction.objects.get(provider_payment_id="pay_LateCapA001")

        # Attempt A must be PAID
        self.assertEqual(attempt_a.status, PaymentAttempt.Status.PAID)
        # Registration must be CONFIRMED
        self.assertEqual(reg.status, Registration.Status.CONFIRMED)
        # Transaction must be accepted
        self.assertTrue(tx.is_accepted)
        self.assertFalse(tx.is_duplicate_capture)
        self.assertEqual(tx.status, PaymentTransaction.Status.CAPTURED)

    # ------------------------------------------------------------------
    # Test 2 – Late capture from failed Attempt A, newer Attempt B active
    # ------------------------------------------------------------------
    def test_2_late_capture_failed_attempt_a_newer_attempt_b_active(self):
        """Attempt A is failed; Attempt B is ORDER_CREATED (active).
        Razorpay later reports Attempt A's payment as captured.
        Settlement must: accept the tx, pay attempt A, displace attempt B
        to RECONCILIATION_REQUIRED, and confirm the registration.
        """
        reg = _make_registration(student_number="R0002", college_email="r0002@akgec.ac.in")
        attempt_a = _make_attempt(reg, order_id="order_LateA002", idempotency_key="idem-late-a-002")
        # Mark A failed so B can be created (unique constraint allows one active attempt)
        attempt_a.status = PaymentAttempt.Status.FAILED
        attempt_a.save(update_fields=("status",))
        attempt_b = _make_attempt(reg, order_id="order_LateB002", idempotency_key="idem-late-b-002")
        # Attempt B is ORDER_CREATED (active)
        self.assertEqual(attempt_b.status, PaymentAttempt.Status.ORDER_CREATED)

        raw = _webhook_raw("payment.captured", payment_id="pay_LateCapA002", order_id="order_LateA002")
        with patch.object(RazorpayProvider, "fetch_payment",
                          return_value=fake_payment_entity(
                              payment_id="pay_LateCapA002",
                              order_id="order_LateA002")):
            res = _post_webhook(self.client, raw, event_id="evt_LateCapA002")

        self.assertEqual(res.status_code, 200)

        attempt_a.refresh_from_db()
        attempt_b.refresh_from_db()
        reg.refresh_from_db()
        tx = PaymentTransaction.objects.get(provider_payment_id="pay_LateCapA002")

        # Attempt A must be PAID
        self.assertEqual(attempt_a.status, PaymentAttempt.Status.PAID)
        # Attempt B must be RECONCILIATION_REQUIRED (not still active, not failed/cancelled)
        self.assertEqual(attempt_b.status, PaymentAttempt.Status.RECONCILIATION_REQUIRED)
        self.assertEqual(attempt_b.last_error_code, "competing_capture_accepted")
        # Registration must be CONFIRMED
        self.assertEqual(reg.status, Registration.Status.CONFIRMED)
        # Transaction accepted
        self.assertTrue(tx.is_accepted)
        self.assertFalse(tx.is_duplicate_capture)
        # Invariant: accepted payment's attempt must not be failed
        self.assertNotEqual(attempt_a.status, PaymentAttempt.Status.FAILED)

    # ------------------------------------------------------------------
    # Test 3 – Late capture when Attempt B has an unresolved provider order
    # ------------------------------------------------------------------
    def test_3_late_capture_attempt_b_has_unresolved_provider_order(self):
        """Attempt B has a provider_order_id (unresolved order with Razorpay).
        After settlement it must remain reconcilable — provider_order_id preserved.
        """
        reg = _make_registration(student_number="R0003", college_email="r0003@akgec.ac.in")
        attempt_a = _make_attempt(reg, order_id="order_LateA003", idempotency_key="idem-late-a-003")
        attempt_a.status = PaymentAttempt.Status.FAILED
        attempt_a.save(update_fields=("status",))
        attempt_b = _make_attempt(reg, order_id="order_LateB003", idempotency_key="idem-late-b-003")
        b_order_id = attempt_b.provider_order_id  # must be preserved after displacement

        raw = _webhook_raw("payment.captured", payment_id="pay_LateCapA003", order_id="order_LateA003")
        with patch.object(RazorpayProvider, "fetch_payment",
                          return_value=fake_payment_entity(
                              payment_id="pay_LateCapA003",
                              order_id="order_LateA003")):
            res = _post_webhook(self.client, raw, event_id="evt_LateCapA003")

        self.assertEqual(res.status_code, 200)

        attempt_b.refresh_from_db()
        attempt_a.refresh_from_db()
        reg.refresh_from_db()
        tx_a = PaymentTransaction.objects.get(provider_payment_id="pay_LateCapA003")
        # provider_order_id must NOT be cleared — needed for future reconciliation
        self.assertEqual(attempt_b.provider_order_id, b_order_id)
        self.assertEqual(attempt_b.status, PaymentAttempt.Status.RECONCILIATION_REQUIRED)
        self.assertEqual(attempt_a.status, PaymentAttempt.Status.PAID)
        self.assertEqual(reg.status, Registration.Status.CONFIRMED)
        self.assertTrue(tx_a.is_accepted)
        self.assertFalse(tx_a.is_duplicate_capture)
        # Attempt B's order can still be looked up by Razorpay
        self.assertTrue(
            PaymentAttempt.objects.filter(
                provider_order_id=b_order_id,
                status=PaymentAttempt.Status.RECONCILIATION_REQUIRED,
            ).exists()
        )

    # ------------------------------------------------------------------
    # Test 4 – Later capture of Attempt B after Attempt A was accepted
    # ------------------------------------------------------------------
    def test_4_later_capture_of_attempt_b_after_attempt_a_accepted(self):
        """After Attempt A's capture is accepted (reg confirmed), Attempt B's
        payment is subsequently captured.  It must be recorded as a duplicate
        capture and must NOT overwrite the accepted payment or re-confirm.
        """
        reg = _make_registration(student_number="R0004", college_email="r0004@akgec.ac.in")
        attempt_a = _make_attempt(reg, order_id="order_LateA004", idempotency_key="idem-late-a-004")
        attempt_a.status = PaymentAttempt.Status.FAILED
        attempt_a.save(update_fields=("status",))
        attempt_b = _make_attempt(reg, order_id="order_LateB004", idempotency_key="idem-late-b-004")

        # Accept Attempt A's capture via webhook
        raw_a = _webhook_raw("payment.captured", payment_id="pay_LateCapA004", order_id="order_LateA004")
        with patch.object(RazorpayProvider, "fetch_payment",
                          return_value=fake_payment_entity(
                              payment_id="pay_LateCapA004",
                              order_id="order_LateA004")):
            res_a = _post_webhook(self.client, raw_a, event_id="evt_LateCapA004")
        self.assertEqual(res_a.status_code, 200)

        attempt_b.refresh_from_db()
        self.assertEqual(attempt_b.status, PaymentAttempt.Status.RECONCILIATION_REQUIRED)
        attempt_a.refresh_from_db()
        self.assertEqual(attempt_a.status, PaymentAttempt.Status.PAID)

        # Now Attempt B's payment is also captured
        raw_b = _webhook_raw("payment.captured", payment_id="pay_LateCapB004", order_id="order_LateB004")
        with patch.object(RazorpayProvider, "fetch_payment",
                          return_value=fake_payment_entity(
                              payment_id="pay_LateCapB004",
                              order_id="order_LateB004")):
            res_b = _post_webhook(self.client, raw_b, event_id="evt_LateCapB004")
        self.assertEqual(res_b.status_code, 200)
        self.assertEqual(res_b.data["status"], "processed")

        # Exactly one accepted transaction
        self.assertEqual(PaymentTransaction.objects.filter(is_accepted=True).count(), 1)
        tx_b = PaymentTransaction.objects.get(provider_payment_id="pay_LateCapB004")
        self.assertTrue(tx_b.is_duplicate_capture)
        self.assertFalse(tx_b.is_accepted)
        self.assertEqual(tx_b.status, PaymentTransaction.Status.CAPTURED)
        tx_a = PaymentTransaction.objects.get(provider_payment_id="pay_LateCapA004")
        self.assertTrue(tx_a.is_accepted)
        self.assertFalse(tx_a.is_duplicate_capture)
        self.assertEqual(tx_a.status, PaymentTransaction.Status.CAPTURED)

        # Registration remains confirmed, not double-confirmed
        reg.refresh_from_db()
        self.assertEqual(reg.status, Registration.Status.CONFIRMED)

        # Attempt A remains PAID, attempt B gets displaced to RECONCILIATION_REQUIRED
        # then its capture is recorded as duplicate — B should NOT be PAID
        attempt_b.refresh_from_db()
        self.assertNotEqual(attempt_b.status, PaymentAttempt.Status.PAID)
        self.assertEqual(attempt_b.status, PaymentAttempt.Status.RECONCILIATION_REQUIRED)

    # ------------------------------------------------------------------
    # Test 5 – Repeated Checkout verification of same late capture
    # ------------------------------------------------------------------
    def test_5_repeated_checkout_verification_of_same_late_capture(self):
        """Submitting the same captured payment via Checkout verify twice must
        return the same accepted transaction both times (idempotent).
        """
        reg = _make_registration(student_number="R0005", college_email="r0005@akgec.ac.in")
        attempt_a = _make_attempt(reg, order_id="order_LateA005", idempotency_key="idem-late-a-005")
        attempt_a.status = PaymentAttempt.Status.FAILED
        attempt_a.save(update_fields=("status",))

        grant, token = issue_registration_access_grant(reg)

        def do_verify():
            return self.client.post(
                VERIFY_URL,
                {
                    "razorpay_order_id": "order_LateA005",
                    "razorpay_payment_id": "pay_LateCapA005",
                    "razorpay_signature": sign_checkout("order_LateA005", "pay_LateCapA005"),
                },
                format="json",
                **bearer_headers(token),
            )

        with patch.object(RazorpayProvider, "fetch_payment",
                          return_value=fake_payment_entity(
                              payment_id="pay_LateCapA005",
                              order_id="order_LateA005")):
            first = do_verify()
            second = do_verify()

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertTrue(first.data["accepted"])
        self.assertTrue(second.data["accepted"])
        # Same transaction returned both times
        self.assertEqual(first.data["transaction_id"], second.data["transaction_id"])
        # Only one accepted transaction recorded
        self.assertEqual(PaymentTransaction.objects.filter(is_accepted=True).count(), 1)
        self.assertEqual(PaymentTransaction.objects.count(), 1)
        reg.refresh_from_db()
        attempt_a.refresh_from_db()
        tx = PaymentTransaction.objects.get(provider_payment_id="pay_LateCapA005")
        self.assertEqual(reg.status, Registration.Status.CONFIRMED)
        self.assertEqual(attempt_a.status, PaymentAttempt.Status.PAID)
        self.assertTrue(tx.is_accepted)
        self.assertFalse(tx.is_duplicate_capture)
        self.assertEqual(tx.status, PaymentTransaction.Status.CAPTURED)

    # ------------------------------------------------------------------
    # Test 6 – Repeated webhook delivery of same late capture
    # ------------------------------------------------------------------
    def test_6_repeated_webhook_delivery_of_same_late_capture(self):
        """The same webhook event ID delivered twice must be deduplicated."""
        reg = _make_registration(student_number="R0006", college_email="r0006@akgec.ac.in")
        attempt_a = _make_attempt(reg, order_id="order_LateA006", idempotency_key="idem-late-a-006")
        attempt_a.status = PaymentAttempt.Status.FAILED
        attempt_a.save(update_fields=("status",))

        raw = _webhook_raw("payment.captured", payment_id="pay_LateCapA006", order_id="order_LateA006")
        with patch.object(RazorpayProvider, "fetch_payment",
                          return_value=fake_payment_entity(
                              payment_id="pay_LateCapA006",
                              order_id="order_LateA006")) as fetch_mock:
            first = _post_webhook(self.client, raw, event_id="evt_LateCapA006")
            dup = _post_webhook(self.client, raw, event_id="evt_LateCapA006")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.data["status"], "processed")
        self.assertEqual(dup.status_code, 200)
        self.assertEqual(dup.data["status"], "duplicate")
        # Provider fetched only once despite two deliveries
        self.assertEqual(fetch_mock.call_count, 1)
        # Only one transaction created
        self.assertEqual(PaymentTransaction.objects.count(), 1)
        reg.refresh_from_db()
        attempt_a.refresh_from_db()
        tx = PaymentTransaction.objects.get(provider_payment_id="pay_LateCapA006")
        self.assertEqual(reg.status, Registration.Status.CONFIRMED)
        self.assertEqual(attempt_a.status, PaymentAttempt.Status.PAID)
        self.assertTrue(tx.is_accepted)
        self.assertFalse(tx.is_duplicate_capture)
        self.assertEqual(tx.status, PaymentTransaction.Status.CAPTURED)

    # ------------------------------------------------------------------
    # Test 7 – Second distinct captured payment preserved as duplicate capture
    # ------------------------------------------------------------------
    def test_7_second_distinct_captured_payment_recorded_as_duplicate(self):
        """After the first capture is accepted, a second distinct payment
        from a different order (attempt B) is preserved as is_duplicate_capture.
        """
        reg = _make_registration(student_number="R0007", college_email="r0007@akgec.ac.in")
        attempt_a = _make_attempt(reg, order_id="order_LateA007", idempotency_key="idem-late-a-007")
        attempt_a.status = PaymentAttempt.Status.FAILED
        attempt_a.save(update_fields=("status",))
        attempt_b = _make_attempt(reg, order_id="order_LateB007", idempotency_key="idem-late-b-007")

        # Accept Attempt A
        raw_a = _webhook_raw("payment.captured", payment_id="pay_LateCapA007", order_id="order_LateA007")
        with patch.object(RazorpayProvider, "fetch_payment",
                          return_value=fake_payment_entity(
                              payment_id="pay_LateCapA007",
                              order_id="order_LateA007")):
            _post_webhook(self.client, raw_a, event_id="evt_LateCapA007")

        # Now Attempt B also gets captured
        raw_b = _webhook_raw("payment.captured", payment_id="pay_LateCapB007", order_id="order_LateB007")
        with patch.object(RazorpayProvider, "fetch_payment",
                          return_value=fake_payment_entity(
                              payment_id="pay_LateCapB007",
                              order_id="order_LateB007")):
            res_b = _post_webhook(self.client, raw_b, event_id="evt_LateCapB007")

        self.assertEqual(res_b.status_code, 200)
        self.assertEqual(res_b.data["status"], "processed")

        tx_b = PaymentTransaction.objects.get(provider_payment_id="pay_LateCapB007")
        self.assertTrue(tx_b.is_duplicate_capture)
        self.assertFalse(tx_b.is_accepted)
        self.assertEqual(tx_b.status, PaymentTransaction.Status.CAPTURED)
        # provider_order_id preserved for reconciliation
        self.assertEqual(tx_b.provider_order_id, "order_LateB007")
        # Still exactly one accepted payment
        self.assertEqual(PaymentTransaction.objects.filter(is_accepted=True).count(), 1)
        reg.refresh_from_db()
        attempt_a.refresh_from_db()
        attempt_b.refresh_from_db()
        tx_a = PaymentTransaction.objects.get(provider_payment_id="pay_LateCapA007")
        self.assertEqual(reg.status, Registration.Status.CONFIRMED)
        self.assertEqual(attempt_a.status, PaymentAttempt.Status.PAID)
        self.assertEqual(attempt_b.status, PaymentAttempt.Status.RECONCILIATION_REQUIRED)
        self.assertTrue(tx_a.is_accepted)
        self.assertFalse(tx_a.is_duplicate_capture)

    # ------------------------------------------------------------------
    # Test 8 – Registration never confirmed with accepted tx whose attempt is failed
    # ------------------------------------------------------------------
    def test_8_registration_never_confirmed_with_failed_attempt(self):
        """Core invariant: if a Registration is CONFIRMED, the PaymentAttempt
        associated with the accepted PaymentTransaction must NOT be FAILED.
        """
        reg = _make_registration(student_number="R0008", college_email="r0008@akgec.ac.in")
        attempt_a = _make_attempt(reg, order_id="order_LateA008", idempotency_key="idem-late-a-008")
        attempt_a.status = PaymentAttempt.Status.FAILED
        attempt_a.save(update_fields=("status",))
        attempt_b = _make_attempt(reg, order_id="order_LateB008", idempotency_key="idem-late-b-008")

        raw = _webhook_raw("payment.captured", payment_id="pay_LateCapA008", order_id="order_LateA008")
        with patch.object(RazorpayProvider, "fetch_payment",
                          return_value=fake_payment_entity(
                              payment_id="pay_LateCapA008",
                              order_id="order_LateA008")):
            response = _post_webhook(
                self.client, raw, event_id="evt_LateCapA008"
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "processed")
        reg.refresh_from_db()
        attempt_a.refresh_from_db()
        attempt_b.refresh_from_db()
        accepted_tx = PaymentTransaction.objects.get(is_accepted=True, registration=reg)
        self.assertEqual(reg.status, Registration.Status.CONFIRMED)
        self.assertEqual(accepted_tx.payment_attempt_id, attempt_a.pk)
        self.assertEqual(attempt_a.status, PaymentAttempt.Status.PAID)
        self.assertNotEqual(attempt_a.status, PaymentAttempt.Status.FAILED)
        self.assertTrue(accepted_tx.is_accepted)
        self.assertFalse(accepted_tx.is_duplicate_capture)
        self.assertEqual(attempt_b.status, PaymentAttempt.Status.RECONCILIATION_REQUIRED)

    # ------------------------------------------------------------------
    # Test 9 – No new order while RECONCILIATION_REQUIRED attempt exists
    # ------------------------------------------------------------------
    def test_9_no_new_order_while_reconciliation_required(self):
        """An AWAITING_PAYMENT registration with an unresolved
        RECONCILIATION_REQUIRED attempt cannot create a new payment order.
        """
        reg = _make_registration(student_number="R0009", college_email="r0009@akgec.ac.in")
        grant, token = issue_registration_access_grant(reg)
        unresolved = _make_attempt(
            reg,
            order_id="order_LateB009",
            idempotency_key="idem-late-b-009",
            status=PaymentAttempt.Status.RECONCILIATION_REQUIRED,
        )
        self.assertEqual(reg.status, Registration.Status.AWAITING_PAYMENT)

        # The registration is still payable, so this rejection specifically
        # proves that ACTIVE_STATUSES blocks an unresolved reconciliation row.
        from .services.payments.orders import (
            PaymentOrderServiceError,
            create_or_get_payment_order,
        )
        with self.assertRaises(PaymentOrderServiceError) as ctx:
            create_or_get_payment_order(
                registration_id=reg.registration_id,
                access_token=token,
                idempotency_key="idem-late-c-009-new",
            )
        self.assertEqual(ctx.exception.error_code, "reconciliation_required")
        reg.refresh_from_db()
        unresolved.refresh_from_db()
        self.assertEqual(reg.status, Registration.Status.AWAITING_PAYMENT)
        self.assertEqual(unresolved.status, PaymentAttempt.Status.RECONCILIATION_REQUIRED)
        self.assertEqual(PaymentAttempt.objects.filter(registration=reg).count(), 1)
        self.assertFalse(
            PaymentAttempt.objects.filter(
                registration=reg,
                idempotency_key="idem-late-c-009-new",
            ).exists()
        )

    def test_10_capture_for_cancelled_attempt_is_preserved_for_reconciliation(self):
        reg = _make_registration(student_number="R0010", college_email="r0010@akgec.ac.in")
        attempt = _make_attempt(
            reg,
            order_id="order_LateA010",
            idempotency_key="idem-late-a-010",
            status=PaymentAttempt.Status.CANCELLED,
        )
        raw = _webhook_raw(
            "payment.captured",
            payment_id="pay_LateCapA010",
            order_id="order_LateA010",
        )
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_LateCapA010", order_id="order_LateA010"
            ),
        ):
            response = _post_webhook(self.client, raw, event_id="evt_LateCapA010")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "processed")

        grant, token = issue_registration_access_grant(reg)
        verify_payload = {
            "razorpay_order_id": "order_LateA010",
            "razorpay_payment_id": "pay_LateCapA010",
            "razorpay_signature": sign_checkout(
                "order_LateA010", "pay_LateCapA010"
            ),
        }
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_LateCapA010", order_id="order_LateA010"
            ),
        ):
            checkout_first = self.client.post(
                VERIFY_URL,
                verify_payload,
                format="json",
                **bearer_headers(token),
            )
            checkout_repeat = self.client.post(
                VERIFY_URL,
                verify_payload,
                format="json",
                **bearer_headers(token),
            )

        same_event = _post_webhook(
            self.client, raw, event_id="evt_LateCapA010"
        )
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_LateCapA010", order_id="order_LateA010"
            ),
        ):
            distinct_event = _post_webhook(
                self.client, raw, event_id="evt_LateCapA010-distinct"
            )

        for checkout_response in (checkout_first, checkout_repeat):
            self.assertEqual(checkout_response.status_code, 409)
            self.assertFalse(checkout_response.data["accepted"])
            self.assertEqual(
                checkout_response.data["error_code"],
                "capture_requires_reconciliation",
            )
        self.assertEqual(same_event.status_code, 200)
        self.assertEqual(same_event.data["status"], "duplicate")
        self.assertEqual(distinct_event.status_code, 200)
        self.assertEqual(distinct_event.data["status"], "processed")

        reg.refresh_from_db()
        attempt.refresh_from_db()
        tx = PaymentTransaction.objects.get(provider_payment_id="pay_LateCapA010")
        self.assertEqual(reg.status, Registration.Status.AWAITING_PAYMENT)
        self.assertEqual(attempt.status, PaymentAttempt.Status.RECONCILIATION_REQUIRED)
        self.assertTrue(attempt.manual_reconciliation_required)
        self.assertEqual(attempt.last_error_code, "capture_requires_reconciliation")
        self.assertEqual(tx.status, PaymentTransaction.Status.CAPTURED)
        self.assertFalse(tx.is_accepted)
        self.assertFalse(tx.is_duplicate_capture)
        self.assertEqual(tx.last_error_code, "capture_requires_reconciliation")
        self.assertEqual(PaymentTransaction.objects.filter(registration=reg).count(), 1)
        self.assertEqual(
            PaymentWebhookEvent.objects.get(
                provider_event_id="evt_LateCapA010-distinct"
            ).processing_status,
            PaymentWebhookEvent.ProcessingStatus.PROCESSED,
        )

    def test_11_capture_for_expired_attempt_is_preserved_for_reconciliation(self):
        reg = _make_registration(student_number="R0011", college_email="r0011@akgec.ac.in")
        attempt = _make_attempt(
            reg,
            order_id="order_LateA011",
            idempotency_key="idem-late-a-011",
            status=PaymentAttempt.Status.EXPIRED,
        )
        raw = _webhook_raw(
            "payment.captured",
            payment_id="pay_LateCapA011",
            order_id="order_LateA011",
        )
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_LateCapA011", order_id="order_LateA011"
            ),
        ):
            response = _post_webhook(self.client, raw, event_id="evt_LateCapA011")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "processed")

        grant, token = issue_registration_access_grant(reg)
        verify_payload = {
            "razorpay_order_id": "order_LateA011",
            "razorpay_payment_id": "pay_LateCapA011",
            "razorpay_signature": sign_checkout(
                "order_LateA011", "pay_LateCapA011"
            ),
        }
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_LateCapA011", order_id="order_LateA011"
            ),
        ):
            checkout_first = self.client.post(
                VERIFY_URL,
                verify_payload,
                format="json",
                **bearer_headers(token),
            )
            checkout_repeat = self.client.post(
                VERIFY_URL,
                verify_payload,
                format="json",
                **bearer_headers(token),
            )
            distinct_event = _post_webhook(
                self.client,
                raw,
                event_id="evt_LateCapA011-distinct",
            )

        for checkout_response in (checkout_first, checkout_repeat):
            self.assertEqual(checkout_response.status_code, 409)
            self.assertFalse(checkout_response.data["accepted"])
            self.assertEqual(
                checkout_response.data["error_code"],
                "capture_requires_reconciliation",
            )
        self.assertEqual(distinct_event.status_code, 200)
        self.assertEqual(distinct_event.data["status"], "processed")

        reg.refresh_from_db()
        attempt.refresh_from_db()
        tx = PaymentTransaction.objects.get(provider_payment_id="pay_LateCapA011")
        self.assertEqual(reg.status, Registration.Status.AWAITING_PAYMENT)
        self.assertEqual(attempt.status, PaymentAttempt.Status.RECONCILIATION_REQUIRED)
        self.assertTrue(attempt.manual_reconciliation_required)
        self.assertEqual(attempt.last_error_code, "capture_requires_reconciliation")
        self.assertEqual(tx.status, PaymentTransaction.Status.CAPTURED)
        self.assertFalse(tx.is_accepted)
        self.assertFalse(tx.is_duplicate_capture)
        self.assertEqual(tx.last_error_code, "capture_requires_reconciliation")
        self.assertEqual(PaymentTransaction.objects.filter(registration=reg).count(), 1)

    def test_13_ordinary_reconciliation_required_late_capture_is_accepted(self):
        reg = _make_registration(student_number="R0013", college_email="r0013@akgec.ac.in")
        attempt = _make_attempt(
            reg,
            order_id="order_LateA013",
            idempotency_key="idem-late-a-013",
            status=PaymentAttempt.Status.RECONCILIATION_REQUIRED,
        )
        self.assertFalse(attempt.manual_reconciliation_required)
        raw = _webhook_raw(
            "payment.captured",
            payment_id="pay_LateCapA013",
            order_id="order_LateA013",
        )
        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_LateCapA013", order_id="order_LateA013"
            ),
        ):
            response = _post_webhook(
                self.client, raw, event_id="evt_LateCapA013"
            )

        self.assertEqual(response.status_code, 200)
        reg.refresh_from_db()
        attempt.refresh_from_db()
        tx = PaymentTransaction.objects.get(provider_payment_id="pay_LateCapA013")
        self.assertEqual(reg.status, Registration.Status.CONFIRMED)
        self.assertEqual(attempt.status, PaymentAttempt.Status.PAID)
        self.assertFalse(attempt.manual_reconciliation_required)
        self.assertTrue(tx.is_accepted)
        self.assertFalse(tx.is_duplicate_capture)
        self.assertEqual(tx.status, PaymentTransaction.Status.CAPTURED)

    def test_12_failed_settlement_rolls_back_displacement_and_webhook_retry_succeeds(self):
        reg = _make_registration(student_number="R0012", college_email="r0012@akgec.ac.in")
        attempt_a = _make_attempt(
            reg, order_id="order_LateA012", idempotency_key="idem-late-a-012"
        )
        attempt_a.status = PaymentAttempt.Status.FAILED
        attempt_a.save(update_fields=("status",))
        attempt_b = _make_attempt(
            reg, order_id="order_LateB012", idempotency_key="idem-late-b-012"
        )
        raw = _webhook_raw(
            "payment.captured",
            payment_id="pay_LateCapA012",
            order_id="order_LateA012",
        )
        original_create = PaymentTransaction.objects.create

        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_LateCapA012", order_id="order_LateA012"
            ),
        ), patch.object(
            PaymentTransaction.objects,
            "create",
            side_effect=DatabaseError("simulated settlement failure"),
        ):
            failed = _post_webhook(self.client, raw, event_id="evt_LateCapA012")

        self.assertEqual(failed.status_code, 503)
        reg.refresh_from_db()
        attempt_a.refresh_from_db()
        attempt_b.refresh_from_db()
        self.assertEqual(reg.status, Registration.Status.AWAITING_PAYMENT)
        self.assertEqual(attempt_a.status, PaymentAttempt.Status.FAILED)
        self.assertFalse(attempt_a.manual_reconciliation_required)
        self.assertEqual(attempt_b.status, PaymentAttempt.Status.ORDER_CREATED)
        self.assertEqual(PaymentTransaction.objects.filter(registration=reg).count(), 0)
        event = PaymentWebhookEvent.objects.get(provider_event_id="evt_LateCapA012")
        self.assertEqual(event.processing_status, PaymentWebhookEvent.ProcessingStatus.FAILED)

        with patch.object(
            RazorpayProvider,
            "fetch_payment",
            return_value=fake_payment_entity(
                payment_id="pay_LateCapA012", order_id="order_LateA012"
            ),
        ), patch.object(PaymentTransaction.objects, "create", side_effect=original_create):
            retried = _post_webhook(self.client, raw, event_id="evt_LateCapA012")

        self.assertEqual(retried.status_code, 200)
        reg.refresh_from_db()
        attempt_a.refresh_from_db()
        attempt_b.refresh_from_db()
        event.refresh_from_db()
        tx = PaymentTransaction.objects.get(provider_payment_id="pay_LateCapA012")
        self.assertEqual(reg.status, Registration.Status.CONFIRMED)
        self.assertEqual(attempt_a.status, PaymentAttempt.Status.PAID)
        self.assertFalse(attempt_a.manual_reconciliation_required)
        self.assertEqual(attempt_b.status, PaymentAttempt.Status.RECONCILIATION_REQUIRED)
        self.assertTrue(tx.is_accepted)
        self.assertFalse(tx.is_duplicate_capture)
        self.assertEqual(event.processing_status, PaymentWebhookEvent.ProcessingStatus.PROCESSED)


@override_settings(**PAYMENT_SETTINGS)
class SettlementOutboxRollbackTests(TransactionTestCase):
    def test_failure_after_outbox_enqueue_rolls_back_settlement(self):
        registration = create_registration_row(
            student_number="AKG-OUTBOX-ROLLBACK",
            college_email="outbox.rollback@akgec.ac.in",
        )
        attempt = create_order_attempt(
            registration,
            idempotency_key="idem-outbox-rollback-0001",
            order_id="order_OutboxRollback001",
        )
        payment_id = "pay_OutboxRollback001"
        outbox_was_visible_inside_transaction = False

        def enqueue_then_fail(*args, **kwargs):
            nonlocal outbox_was_visible_inside_transaction
            outbox, created = enqueue_confirmation_email_locked(*args, **kwargs)
            self.assertTrue(created)
            self.assertEqual(
                PaymentConfirmationOutbox.objects.filter(pk=outbox.pk).count(),
                1,
            )
            outbox_was_visible_inside_transaction = True
            raise RuntimeError("simulated failure after confirmation outbox enqueue")

        with patch(
            "apps.registrations.services.payments.verification.enqueue_confirmation_email_locked",
            side_effect=enqueue_then_fail,
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "simulated failure after confirmation outbox enqueue",
            ):
                with transaction.atomic():
                    _settle_provider_payment_locked(
                        attempt_pk=attempt.pk,
                        provider_payment=fake_payment_entity(
                            payment_id=payment_id,
                            order_id=attempt.provider_order_id,
                            status="captured",
                        ),
                        provider_mode="test",
                        source="checkout_verify",
                    )

        self.assertTrue(outbox_was_visible_inside_transaction)
        registration.refresh_from_db()
        attempt.refresh_from_db()
        self.assertEqual(registration.status, Registration.Status.AWAITING_PAYMENT)
        self.assertEqual(
            registration.confirmation_email_status,
            Registration.ConfirmationEmailStatus.PENDING,
        )
        self.assertEqual(registration.confirmation_email_attempts, 0)
        self.assertIsNone(registration.confirmation_email_sent_at)
        self.assertEqual(attempt.status, PaymentAttempt.Status.ORDER_CREATED)
        self.assertFalse(attempt.manual_reconciliation_required)
        self.assertFalse(
            PaymentTransaction.objects.filter(
                provider_payment_id=payment_id,
                is_accepted=True,
            ).exists()
        )
        self.assertFalse(
            PaymentConfirmationOutbox.objects.filter(
                registration=registration,
            ).exists()
        )
