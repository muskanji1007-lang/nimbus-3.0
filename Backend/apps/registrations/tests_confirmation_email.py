from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import hashlib
import hmac
from io import StringIO
import json
from threading import Barrier
from unittest import skipIf
from unittest.mock import MagicMock, patch
from uuid import uuid4

from anymail.exceptions import AnymailAPIError
from django.contrib.admin.sites import AdminSite
from django.contrib.auth.models import Group, Permission, User
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.test import RequestFactory, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from requests.exceptions import Timeout as RequestTimeout
from rest_framework.test import APIClient

from config.email import BREVO_EMAIL_BACKEND

from .admin import (
    EmailVerificationChallengeAdmin,
    PaymentAttemptAdmin,
    PaymentConfirmationOutboxAdmin,
    PaymentTransactionAdmin,
    PaymentWebhookEventAdmin,
    RegistrationAccessGrantAdmin,
    RegistrationAdmin,
)
from .models import (
    EmailVerificationChallenge,
    PaymentAttempt,
    PaymentConfirmationOutbox,
    PaymentTransaction,
    PaymentWebhookEvent,
    Registration,
    RegistrationAccessGrant,
)
from .services.access import issue_registration_access_grant
from .services.confirmation_email import (
    ConfirmationEmailError,
    ConfirmationEmailIneligibleError,
    _build_confirmation_message,
    _finalize_outbox_failure,
    _finalize_outbox_sent,
    claim_next_confirmation_email,
    enqueue_confirmation_email_locked,
    process_confirmation_emails,
    queue_confirmation_email_retry,
    send_confirmation_email,
)
from .services.payments.verification import _settle_provider_payment_locked

TEST_KEY_ID = "rzp_test_1234567890abcd"
TEST_KEY_SECRET = "sentinel_phase5_key_secret"
TEST_WEBHOOK_SECRET = "sentinel_phase5_webhook_secret"
TEST_SERVER_TOKEN = "sentinel_phase5_server_token"

PHASE5_SETTINGS = {
    "DEBUG": True,
    "EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend",
    "DEFAULT_FROM_EMAIL": "nimbus@akgec.ac.in",
    "NIMBUS_REGISTRATION_FEE_PAISE": 9900,
    "NIMBUS_PAYMENT_CURRENCY": "INR",
    "RAZORPAY_MODE": "test",
    "RAZORPAY_KEY_ID": TEST_KEY_ID,
    "RAZORPAY_KEY_SECRET": TEST_KEY_SECRET,
    "RAZORPAY_WEBHOOK_SECRET": TEST_WEBHOOK_SECRET,
    "RAZORPAY_CONNECT_TIMEOUT_SECONDS": 5,
    "RAZORPAY_READ_TIMEOUT_SECONDS": 15,
    "REGISTRATION_ACCESS_SERVER_TOKEN": TEST_SERVER_TOKEN,
    "CONFIRMATION_EMAIL_MAX_ATTEMPTS": 3,
    "CONFIRMATION_EMAIL_RETRY_BASE_SECONDS": 60,
    "CONFIRMATION_EMAIL_RETRY_MAX_SECONDS": 300,
    "CONFIRMATION_EMAIL_LEASE_SECONDS": 120,
}

VERIFY_URL = "/api/payments/verify/"
WEBHOOK_URL = "/api/payments/razorpay/webhook/"


def _sign_checkout(order_id, payment_id):
    msg = f"{order_id}|{payment_id}".encode("utf-8")
    return hmac.new(TEST_KEY_SECRET.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def _sign_webhook(raw_body):
    return hmac.new(
        TEST_WEBHOOK_SECRET.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()


def _create_registration(**overrides):
    data = {
        "full_name": "Phase Five Student",
        "student_number": f"AKG{uuid4().hex[:6].upper()}",
        "college_email": f"phase5.{uuid4().hex[:6]}@akgec.ac.in",
        "phone_number": "+919876543210",
        "branch": "CSE",
        "gender": "Not specified",
        "residence": "day_scholar",
    }
    data.update(overrides)
    return Registration.objects.create(**data)


def _create_attempt(
    registration,
    *,
    order_id=None,
    status=PaymentAttempt.Status.ORDER_CREATED,
    idempotency_key=None,
):
    order_id = order_id or f"order_{uuid4().hex[:14]}"
    idempotency_key = idempotency_key or f"idem-{uuid4().hex[:16]}"
    attempt = PaymentAttempt.objects.create(
        registration=registration,
        idempotency_key=idempotency_key,
    )
    attempt.provider_order_id = order_id
    if status != PaymentAttempt.Status.CREATED:
        attempt.status = status
    attempt.save()
    return attempt


def _payment_entity(*, payment_id, order_id, status="captured", amount=9900, currency="INR"):
    return {
        "id": payment_id,
        "entity": "payment",
        "order_id": order_id,
        "amount": amount,
        "currency": currency,
        "status": status,
    }


def _create_accepted_capture(registration, *, payment_id=None, order_id=None):
    payment_id = payment_id or f"pay_{uuid4().hex[:14]}"
    order_id = order_id or f"order_{uuid4().hex[:14]}"
    attempt = _create_attempt(registration, order_id=order_id)
    with transaction.atomic():
        result = _settle_provider_payment_locked(
            attempt_pk=attempt.pk,
            provider_payment=_payment_entity(
                payment_id=payment_id,
                order_id=order_id,
                status="captured",
            ),
            provider_mode="test",
            source="checkout_verify",
        )
    registration.refresh_from_db()
    attempt.refresh_from_db()
    tx = PaymentTransaction.objects.get(provider_payment_id=payment_id)
    return result, attempt, tx


@override_settings(**PHASE5_SETTINGS)
class ConfirmationEmailEligibilityAndIdempotencyTests(TestCase):
    def setUp(self):
        cache.clear()
        mail.outbox.clear()
        self.client = APIClient()

    def test_accepted_capture_enqueues_exactly_one_outbox_record_without_sending(self):
        reg = _create_registration()
        result, _attempt, tx = _create_accepted_capture(reg)

        self.assertEqual(result.outcome, "captured_accepted")
        self.assertEqual(reg.status, Registration.Status.CONFIRMED)
        self.assertEqual(len(mail.outbox), 0)
        outbox = PaymentConfirmationOutbox.objects.get(registration=reg)
        self.assertEqual(outbox.payment_transaction_id, tx.pk)
        self.assertEqual(outbox.status, PaymentConfirmationOutbox.Status.PENDING)
        self.assertEqual(outbox.attempt_count, 0)
        self.assertEqual(outbox.attempt_limit, 3)

    def test_failed_authorized_and_non_captured_payments_create_no_outbox(self):
        for provider_status in ("failed", "authorized", "created"):
            with self.subTest(provider_status=provider_status):
                reg = _create_registration()
                attempt = _create_attempt(reg)
                with transaction.atomic():
                    _settle_provider_payment_locked(
                        attempt_pk=attempt.pk,
                        provider_payment=_payment_entity(
                            payment_id=f"pay_{uuid4().hex[:14]}",
                            order_id=attempt.provider_order_id,
                            status=provider_status,
                        ),
                        provider_mode="test",
                        source="webhook",
                    )
                self.assertEqual(
                    PaymentConfirmationOutbox.objects.filter(registration=reg).count(),
                    0,
                )

    def test_duplicate_capture_creates_no_second_outbox(self):
        reg = _create_registration()
        first_attempt = _create_attempt(reg, status=PaymentAttempt.Status.FAILED)
        second_attempt = _create_attempt(reg, status=PaymentAttempt.Status.ORDER_CREATED)
        with transaction.atomic():
            first_result = _settle_provider_payment_locked(
                attempt_pk=first_attempt.pk,
                provider_payment=_payment_entity(
                    payment_id=f"pay_{uuid4().hex[:14]}",
                    order_id=first_attempt.provider_order_id,
                    status="captured",
                ),
                provider_mode="test",
                source="checkout_verify",
            )
        self.assertEqual(first_result.outcome, "captured_accepted")
        second_attempt.refresh_from_db()
        self.assertEqual(
            second_attempt.status,
            PaymentAttempt.Status.RECONCILIATION_REQUIRED,
        )
        with transaction.atomic():
            dup_result = _settle_provider_payment_locked(
                attempt_pk=second_attempt.pk,
                provider_payment=_payment_entity(
                    payment_id=f"pay_{uuid4().hex[:14]}",
                    order_id=second_attempt.provider_order_id,
                    status="captured",
                ),
                provider_mode="test",
                source="webhook",
            )
        self.assertEqual(dup_result.outcome, "duplicate_capture")
        self.assertEqual(
            PaymentConfirmationOutbox.objects.filter(registration=reg).count(),
            1,
        )

    def test_cancelled_and_expired_manual_reconciliation_captures_create_no_outbox(self):
        for closed_status in (
            PaymentAttempt.Status.CANCELLED,
            PaymentAttempt.Status.EXPIRED,
        ):
            with self.subTest(closed_status=closed_status):
                reg = _create_registration()
                attempt = _create_attempt(reg, status=closed_status)
                with transaction.atomic():
                    result = _settle_provider_payment_locked(
                        attempt_pk=attempt.pk,
                        provider_payment=_payment_entity(
                            payment_id=f"pay_{uuid4().hex[:14]}",
                            order_id=attempt.provider_order_id,
                            status="captured",
                        ),
                        provider_mode="test",
                        source="checkout_verify",
                    )
                self.assertEqual(result.outcome, "capture_requires_reconciliation")
                attempt.refresh_from_db()
                self.assertTrue(attempt.manual_reconciliation_required)
                self.assertEqual(
                    PaymentConfirmationOutbox.objects.filter(registration=reg).count(),
                    0,
                )

    def test_cancelled_registration_capture_creates_no_outbox(self):
        reg = _create_registration(status=Registration.Status.CANCELLED)
        attempt = _create_attempt(reg)
        with transaction.atomic():
            result = _settle_provider_payment_locked(
                attempt_pk=attempt.pk,
                provider_payment=_payment_entity(
                    payment_id=f"pay_{uuid4().hex[:14]}",
                    order_id=attempt.provider_order_id,
                    status="captured",
                ),
                provider_mode="test",
                source="webhook",
            )
        self.assertEqual(result.outcome, "registration_cancelled")
        self.assertEqual(
            PaymentConfirmationOutbox.objects.filter(registration=reg).count(),
            0,
        )

    def test_historical_confirmed_registration_without_outbox_stays_untouched(self):
        reg = _create_registration()
        attempt = _create_attempt(reg)
        attempt.status = PaymentAttempt.Status.PAID
        attempt.save(update_fields=("status",))
        tx = PaymentTransaction.objects.create(
            payment_attempt=attempt,
            registration=reg,
            amount_paise=9900,
            currency="INR",
            mode="test",
            status=PaymentTransaction.Status.CAPTURED,
            provider_payment_id="pay_Historical001",
            provider_order_id=attempt.provider_order_id,
            provider_status="captured",
            is_accepted=True,
        )
        reg.status = Registration.Status.CONFIRMED
        reg.save(update_fields=("status",))

        with transaction.atomic():
            result = _settle_provider_payment_locked(
                attempt_pk=attempt.pk,
                provider_payment=_payment_entity(
                    payment_id=tx.provider_payment_id,
                    order_id=attempt.provider_order_id,
                    status="captured",
                ),
                provider_mode="test",
                source="checkout_verify",
            )
        self.assertEqual(result.outcome, "already_accepted")
        self.assertEqual(queue_confirmation_email_retry(reg.pk), "no_existing_outbox")
        self.assertEqual(
            PaymentConfirmationOutbox.objects.filter(registration=reg).count(),
            0,
        )

    @patch("apps.registrations.services.payments.verification.get_razorpay_provider")
    def test_repeated_checkout_and_duplicate_webhook_create_one_outbox(self, get_provider):
        reg = _create_registration()
        attempt = _create_attempt(reg, order_id="order_Phase5Combo1")
        _grant, raw_token = issue_registration_access_grant(reg)
        payment_id = "pay_Phase5Combo001"
        entity = _payment_entity(
            payment_id=payment_id,
            order_id=attempt.provider_order_id,
            status="captured",
        )

        provider = MagicMock()
        provider.mode = "test"
        provider.verify_checkout_signature.return_value = True
        provider.verify_webhook_signature.return_value = True
        provider.fetch_payment.return_value = entity
        get_provider.return_value = provider

        sig = _sign_checkout(attempt.provider_order_id, payment_id)
        for _ in range(2):
            resp = self.client.post(
                VERIFY_URL,
                {
                    "razorpay_order_id": attempt.provider_order_id,
                    "razorpay_payment_id": payment_id,
                    "razorpay_signature": sig,
                },
                format="json",
                HTTP_AUTHORIZATION=f"Bearer {raw_token}",
            )
            self.assertEqual(resp.status_code, 200)

        body = json.dumps(
            {
                "event": "payment.captured",
                "payload": {"payment": {"entity": entity}},
            }
        ).encode("utf-8")
        for evt_id in ("evt_phase5_1", "evt_phase5_1", "evt_phase5_2"):
            resp = self.client.post(
                WEBHOOK_URL,
                data=body,
                content_type="application/json",
                HTTP_X_RAZORPAY_SIGNATURE=_sign_webhook(body),
                HTTP_X_RAZORPAY_EVENT_ID=evt_id,
            )
            self.assertEqual(resp.status_code, 200)

        self.assertEqual(
            PaymentConfirmationOutbox.objects.filter(registration=reg).count(),
            1,
        )
        self.assertEqual(len(mail.outbox), 0)

    def test_db_uniqueness_prevents_multiple_outbox_rows_per_registration(self):
        reg = _create_registration()
        _result, _attempt, tx = _create_accepted_capture(reg)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PaymentConfirmationOutbox.objects.create(
                    registration=reg,
                    payment_transaction=tx,
                )

    def test_direct_enqueue_rejects_unaccepted_transaction(self):
        reg = _create_registration(status=Registration.Status.CONFIRMED)
        attempt = _create_attempt(reg)
        tx = PaymentTransaction.objects.create(
            payment_attempt=attempt,
            registration=reg,
            amount_paise=9900,
            currency="INR",
            mode="test",
            status=PaymentTransaction.Status.CAPTURED,
            provider_payment_id="pay_Unaccepted01",
            provider_order_id=attempt.provider_order_id,
            is_accepted=False,
        )
        with self.assertRaises(ConfirmationEmailIneligibleError):
            with transaction.atomic():
                enqueue_confirmation_email_locked(
                    registration=reg,
                    payment_transaction=tx,
                )


@override_settings(**PHASE5_SETTINGS)
class ConfirmationEmailWorkerTests(TestCase):
    def setUp(self):
        mail.outbox.clear()

    def test_worker_sends_confirmation_and_syncs_registration(self):
        reg = _create_registration(full_name="Ananya Sharma")
        _result, _attempt, tx = _create_accepted_capture(reg)

        batch = process_confirmation_emails(limit=10)
        self.assertEqual(batch.processed, 1)
        self.assertEqual(batch.sent, 1)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, [reg.college_email])
        self.assertIn(str(reg.registration_id), message.body)
        self.assertIn(reg.student_number, message.body)
        self.assertIn("INR 99.00", message.body)
        self.assertIn(tx.provider_payment_id, message.body)
        self.assertEqual(len(message.alternatives), 1)
        self.assertEqual(message.alternatives[0][1], "text/html")

        outbox = PaymentConfirmationOutbox.objects.get(registration=reg)
        reg.refresh_from_db()
        self.assertEqual(outbox.status, PaymentConfirmationOutbox.Status.SENT)
        self.assertIsNotNone(outbox.sent_at)
        self.assertIsNone(outbox.claim_token)
        self.assertIsNone(outbox.claim_lease_expires_at)
        self.assertEqual(outbox.attempt_count, 1)
        self.assertEqual(
            reg.confirmation_email_status,
            Registration.ConfirmationEmailStatus.SENT,
        )
        self.assertEqual(reg.confirmation_email_attempts, 1)
        self.assertEqual(reg.confirmation_email_sent_at, outbox.sent_at)

    def test_provider_failure_schedules_exponential_backoff_without_unconfirming(self):
        reg = _create_registration()
        _create_accepted_capture(reg)
        t0 = timezone.now()

        with patch(
            "django.core.mail.EmailMultiAlternatives.send",
            side_effect=RequestTimeout("secret-provider-timeout-body"),
        ):
            r1 = process_confirmation_emails(now=t0)
        self.assertEqual(r1.retried, 1)
        reg.refresh_from_db()
        outbox = PaymentConfirmationOutbox.objects.get(registration=reg)
        self.assertEqual(reg.status, Registration.Status.CONFIRMED)
        self.assertEqual(outbox.status, PaymentConfirmationOutbox.Status.PENDING)
        self.assertEqual(outbox.attempt_count, 1)
        self.assertEqual(outbox.last_error_code, "provider_timeout")
        self.assertEqual(outbox.next_attempt_at, t0 + timedelta(seconds=60))
        self.assertEqual(
            reg.confirmation_email_status,
            Registration.ConfirmationEmailStatus.PENDING,
        )

        # Not due yet before backoff elapses.
        self.assertEqual(
            process_confirmation_emails(now=t0 + timedelta(seconds=59)).processed,
            0,
        )

        t1 = t0 + timedelta(seconds=60)
        with patch(
            "django.core.mail.EmailMultiAlternatives.send",
            side_effect=AnymailAPIError("provider boom"),
        ):
            r2 = process_confirmation_emails(now=t1)
        self.assertEqual(r2.retried, 1)
        outbox.refresh_from_db()
        self.assertEqual(outbox.attempt_count, 2)
        self.assertEqual(outbox.last_error_code, "provider_error")
        self.assertEqual(outbox.next_attempt_at, t1 + timedelta(seconds=120))

        t2 = t1 + timedelta(seconds=120)
        with patch(
            "django.core.mail.EmailMultiAlternatives.send",
            side_effect=AnymailAPIError("still down"),
        ):
            r3 = process_confirmation_emails(now=t2)
        self.assertEqual(r3.failed, 1)
        outbox.refresh_from_db()
        reg.refresh_from_db()
        self.assertEqual(outbox.status, PaymentConfirmationOutbox.Status.FAILED)
        self.assertEqual(outbox.attempt_count, 3)
        self.assertEqual(
            reg.confirmation_email_status,
            Registration.ConfirmationEmailStatus.FAILED,
        )
        self.assertEqual(reg.confirmation_email_attempts, 3)
        self.assertEqual(reg.status, Registration.Status.CONFIRMED)

        # Further runs do not exceed max retry policy.
        self.assertEqual(
            process_confirmation_emails(now=t2 + timedelta(hours=10)).processed,
            0,
        )

    def test_expired_claim_is_recovered_and_stale_worker_is_fenced(self):
        reg = _create_registration()
        _create_accepted_capture(reg)
        t0 = timezone.now()

        first_claim = claim_next_confirmation_email(now=t0, lease_seconds=60)
        self.assertIsNotNone(first_claim)
        # While active, no second worker can claim it.
        self.assertIsNone(
            claim_next_confirmation_email(now=t0 + timedelta(seconds=30))
        )

        # After expiry, a new worker reclaims with a fresh token.
        t1 = t0 + timedelta(seconds=61)
        second_claim = claim_next_confirmation_email(now=t1, lease_seconds=60)
        self.assertIsNotNone(second_claim)
        self.assertNotEqual(first_claim.claim_token, second_claim.claim_token)
        self.assertEqual(second_claim.attempt_count, 2)

        # Stale worker attempts to mark sent or failed -> fenced out.
        self.assertFalse(_finalize_outbox_sent(first_claim, now=t1))
        self.assertEqual(
            _finalize_outbox_failure(first_claim, error_code="late_error", now=t1),
            "fenced",
        )
        outbox = PaymentConfirmationOutbox.objects.get(registration=reg)
        self.assertEqual(outbox.status, PaymentConfirmationOutbox.Status.PROCESSING)
        self.assertEqual(outbox.claim_token, second_claim.claim_token)

        # Winning worker finishes cleanly.
        self.assertTrue(_finalize_outbox_sent(second_claim, now=t1))
        outbox.refresh_from_db()
        self.assertEqual(outbox.status, PaymentConfirmationOutbox.Status.SENT)

    def test_expired_claim_at_max_attempts_marks_failed_instead_of_resending(self):
        reg = _create_registration()
        _create_accepted_capture(reg)
        outbox = PaymentConfirmationOutbox.objects.get(registration=reg)
        t0 = timezone.now()
        outbox.status = PaymentConfirmationOutbox.Status.PROCESSING
        outbox.attempt_count = outbox.attempt_limit
        outbox.claim_token = uuid4()
        outbox.claim_lease_expires_at = t0 - timedelta(seconds=1)
        outbox.save()

        self.assertIsNone(claim_next_confirmation_email(now=t0))
        outbox.refresh_from_db()
        reg.refresh_from_db()
        self.assertEqual(outbox.status, PaymentConfirmationOutbox.Status.FAILED)
        self.assertEqual(
            reg.confirmation_email_status,
            Registration.ConfirmationEmailStatus.FAILED,
        )
        self.assertEqual(len(mail.outbox), 0)

    def test_brevo_single_message_does_not_claim_provider_idempotency(self):
        reg = _create_registration()
        _result, _attempt, tx = _create_accepted_capture(reg)

        with override_settings(EMAIL_BACKEND=BREVO_EMAIL_BACKEND):
            message = _build_confirmation_message(
                registration=reg,
                payment_transaction=tx,
            )
            self.assertNotIn("idempotencyKey", message.extra_headers)

    def test_provider_duplicate_parameter_error_is_retried_as_failure(self):
        reg = _create_registration()
        _create_accepted_capture(reg)
        outbox = PaymentConfirmationOutbox.objects.get(registration=reg)
        dup_response = MagicMock()
        dup_response.json.return_value = {
            "code": "duplicate_parameter",
            "message": "Duplicate idempotencyKey provided",
        }
        dup_error = AnymailAPIError(
            "dup",
            status_code=400,
            response=dup_response,
        )
        with override_settings(EMAIL_BACKEND=BREVO_EMAIL_BACKEND):
            with patch(
                "django.core.mail.EmailMultiAlternatives.send",
                side_effect=dup_error,
            ):
                result = process_confirmation_emails(limit=5)
        self.assertEqual(result.retried, 1)
        outbox.refresh_from_db()
        self.assertEqual(outbox.status, PaymentConfirmationOutbox.Status.PENDING)
        self.assertEqual(outbox.last_error_code, "provider_error")

    def test_management_command_dry_run_and_process(self):
        reg = _create_registration()
        _create_accepted_capture(reg)

        stdout = StringIO()
        call_command("process_confirmation_emails", "--dry-run", stdout=stdout)
        self.assertIn("Due confirmation emails: 1", stdout.getvalue())
        self.assertEqual(len(mail.outbox), 0)

        with self.assertRaises(CommandError):
            call_command("process_confirmation_emails", "--limit", "0")

        stdout = StringIO()
        call_command("process_confirmation_emails", "--limit", "10", stdout=stdout)
        self.assertIn("processed=1 sent=1", stdout.getvalue())
        self.assertNotIn(reg.college_email, stdout.getvalue())
        self.assertEqual(len(mail.outbox), 1)

    def test_direct_send_confirmation_email_is_disabled(self):
        reg = _create_registration()
        _create_accepted_capture(reg)
        with self.assertRaises(ConfirmationEmailError):
            send_confirmation_email(reg)


@override_settings(**PHASE5_SETTINGS)
class AdminSafeguardsAndRetryTests(TestCase):
    def setUp(self):
        mail.outbox.clear()
        self.site = AdminSite()
        self.factory = RequestFactory()
        self.unauthorized_staff = User.objects.create_user(
            username="staff_no_retry",
            password="test-password",
            is_staff=True,
        )
        self.authorized_staff = User.objects.create_user(
            username="staff_with_retry",
            password="test-password",
            is_staff=True,
        )
        group = Group.objects.create(name="Email Retry Operators")
        group.permissions.add(
            Permission.objects.get(codename="retry_confirmation_email")
        )
        self.authorized_staff.groups.add(group)

    def test_sensitive_hashes_and_tokens_hidden_and_admin_models_readonly(self):
        request = self.factory.get("/admin/")
        request.user = self.unauthorized_staff
        for model, admin_cls, hidden_fields in (
            (EmailVerificationChallenge, EmailVerificationChallengeAdmin, ("otp_hash",)),
            (RegistrationAccessGrant, RegistrationAccessGrantAdmin, ("token_hash",)),
            (PaymentWebhookEvent, PaymentWebhookEventAdmin, ("processing_claim_token",)),
            (PaymentConfirmationOutbox, PaymentConfirmationOutboxAdmin, ("claim_token",)),
        ):
            model_admin = admin_cls(model, self.site)
            with self.subTest(model=model.__name__):
                self.assertFalse(model_admin.has_add_permission(request))
                self.assertFalse(model_admin.has_change_permission(request))
                self.assertFalse(model_admin.has_delete_permission(request))
                fields = model_admin.get_fields(request)
                for hidden in hidden_fields:
                    self.assertNotIn(hidden, fields)

        for model, admin_cls in (
            (Registration, RegistrationAdmin),
            (PaymentAttempt, PaymentAttemptAdmin),
            (PaymentTransaction, PaymentTransactionAdmin),
        ):
            model_admin = admin_cls(model, self.site)
            with self.subTest(model=model.__name__):
                self.assertFalse(model_admin.has_add_permission(request))
                self.assertFalse(model_admin.has_change_permission(request))
                self.assertFalse(model_admin.has_delete_permission(request))
                self.assertNotIn("delete_selected", model_admin.get_actions(request))

        reg_admin = RegistrationAdmin(Registration, self.site)
        for identity_field in (
            "full_name",
            "student_number",
            "college_email",
            "phone_number",
            "branch",
            "gender",
            "residence",
            "status",
        ):
            self.assertIn(identity_field, reg_admin.get_readonly_fields(request))

    def test_unauthorized_staff_cannot_retry_via_registration_or_outbox_admin(self):
        reg = _create_registration()
        _create_accepted_capture(reg)
        outbox = PaymentConfirmationOutbox.objects.get(registration=reg)
        outbox.status = PaymentConfirmationOutbox.Status.FAILED
        outbox.attempt_count = 3
        outbox.save(update_fields=("status", "attempt_count"))

        req = self.factory.post("/admin/")
        req.user = self.unauthorized_staff

        reg_admin = RegistrationAdmin(Registration, self.site)
        outbox_admin = PaymentConfirmationOutboxAdmin(
            PaymentConfirmationOutbox, self.site
        )
        self.assertFalse(reg_admin.has_retry_confirmation_email_permission(req))
        self.assertFalse(outbox_admin.has_retry_confirmation_email_permission(req))
        self.assertNotIn("retry_confirmation_emails", reg_admin.get_actions(req))
        self.assertNotIn("retry_confirmation_emails", outbox_admin.get_actions(req))

        with patch.object(reg_admin, "message_user") as msg:
            reg_admin.retry_confirmation_emails(
                req, Registration.objects.filter(pk=reg.pk)
            )
            self.assertIn("do not have permission", msg.call_args.args[1])

        outbox.refresh_from_db()
        self.assertEqual(outbox.status, PaymentConfirmationOutbox.Status.FAILED)
        self.assertEqual(len(mail.outbox), 0)

    def test_authorized_group_can_retry_failed_delivery_idempotently_without_sending(self):
        reg = _create_registration()
        _create_accepted_capture(reg)
        outbox = PaymentConfirmationOutbox.objects.get(registration=reg)
        outbox.status = PaymentConfirmationOutbox.Status.FAILED
        outbox.attempt_count = 3
        outbox.attempt_limit = 3
        outbox.last_error_code = "provider_error"
        outbox.save()

        req = self.factory.post("/admin/")
        req.user = self.authorized_staff
        outbox_admin = PaymentConfirmationOutboxAdmin(
            PaymentConfirmationOutbox, self.site
        )
        self.assertTrue(outbox_admin.has_retry_confirmation_email_permission(req))
        self.assertIn("retry_confirmation_emails", outbox_admin.get_actions(req))

        with patch.object(outbox_admin, "message_user") as msg:
            outbox_admin.retry_confirmation_emails(
                req, PaymentConfirmationOutbox.objects.filter(pk=outbox.pk)
            )
            self.assertIn("Queued 1", msg.call_args.args[1])

        outbox.refresh_from_db()
        reg.refresh_from_db()
        self.assertEqual(outbox.status, PaymentConfirmationOutbox.Status.PENDING)
        self.assertEqual(outbox.attempt_count, 3)
        self.assertEqual(outbox.attempt_limit, 4)
        self.assertEqual(outbox.last_error_code, "")
        self.assertEqual(reg.status, Registration.Status.CONFIRMED)
        self.assertEqual(
            reg.confirmation_email_status,
            Registration.ConfirmationEmailStatus.PENDING,
        )
        self.assertEqual(len(mail.outbox), 0)

        # Repeating retry is idempotent and does NOT bump attempt_limit again.
        self.assertEqual(queue_confirmation_email_retry(reg.pk), "already_queued")
        outbox.refresh_from_db()
        self.assertEqual(outbox.attempt_limit, 4)

    def test_registration_admin_can_retry_existing_failed_outbox(self):
        reg = _create_registration()
        _create_accepted_capture(reg)
        outbox = PaymentConfirmationOutbox.objects.get(registration=reg)
        outbox.status = PaymentConfirmationOutbox.Status.FAILED
        outbox.attempt_count = 2
        outbox.attempt_limit = 2
        outbox.save(update_fields=("status", "attempt_count", "attempt_limit"))

        req = self.factory.post("/admin/")
        req.user = self.authorized_staff
        reg_admin = RegistrationAdmin(Registration, self.site)
        with patch.object(reg_admin, "message_user") as msg:
            reg_admin.retry_confirmation_emails(
                req, Registration.objects.filter(pk=reg.pk)
            )
        self.assertIn("Queued 1", msg.call_args.args[1])
        outbox.refresh_from_db()
        reg.refresh_from_db()
        self.assertEqual(outbox.status, PaymentConfirmationOutbox.Status.PENDING)
        self.assertEqual(outbox.attempt_limit, 3)
        self.assertEqual(reg.status, Registration.Status.CONFIRMED)
        self.assertEqual(len(mail.outbox), 0)

    def test_admin_retry_never_creates_a_missing_outbox(self):
        reg = _create_registration()
        _create_accepted_capture(reg)
        PaymentConfirmationOutbox.objects.filter(registration=reg).delete()

        self.assertEqual(queue_confirmation_email_retry(reg.pk), "no_existing_outbox")
        self.assertFalse(
            PaymentConfirmationOutbox.objects.filter(registration=reg).exists()
        )

        req = self.factory.post("/admin/")
        req.user = self.authorized_staff
        reg_admin = RegistrationAdmin(Registration, self.site)
        with patch.object(reg_admin, "message_user") as msg:
            reg_admin.retry_confirmation_emails(
                req, Registration.objects.filter(pk=reg.pk)
            )
        self.assertIn("No existing outbox: 1", msg.call_args.args[1])
        self.assertFalse(
            PaymentConfirmationOutbox.objects.filter(registration=reg).exists()
        )
        self.assertEqual(reg.status, Registration.Status.CONFIRMED)
        self.assertEqual(len(mail.outbox), 0)

        # The outbox Admin action only receives outbox rows, and its shared
        # retry service cannot recreate one after a row is missing.
        outbox_admin = PaymentConfirmationOutboxAdmin(
            PaymentConfirmationOutbox, self.site
        )
        with patch.object(outbox_admin, "message_user") as outbox_msg:
            outbox_admin.retry_confirmation_emails(
                req, PaymentConfirmationOutbox.objects.none()
            )
        self.assertIn("No registrations selected", outbox_msg.call_args.args[1])
        self.assertFalse(
            PaymentConfirmationOutbox.objects.filter(registration=reg).exists()
        )

    def test_admin_retry_skips_already_sent_and_in_progress(self):
        reg_sent = _create_registration()
        _create_accepted_capture(reg_sent)
        outbox_sent = PaymentConfirmationOutbox.objects.get(registration=reg_sent)
        outbox_sent.status = PaymentConfirmationOutbox.Status.SENT
        outbox_sent.sent_at = timezone.now()
        outbox_sent.save(update_fields=("status", "sent_at"))
        self.assertEqual(queue_confirmation_email_retry(reg_sent.pk), "already_sent")

        reg_busy = _create_registration()
        _create_accepted_capture(reg_busy)
        outbox_busy = PaymentConfirmationOutbox.objects.get(registration=reg_busy)
        outbox_busy.status = PaymentConfirmationOutbox.Status.PROCESSING
        outbox_busy.claim_token = uuid4()
        outbox_busy.claim_lease_expires_at = timezone.now() + timedelta(minutes=2)
        outbox_busy.save()
        self.assertEqual(queue_confirmation_email_retry(reg_busy.pk), "in_progress")

    def test_admin_retry_refuses_manual_reconciliation_or_unpaid(self):
        unpaid = _create_registration()
        self.assertEqual(queue_confirmation_email_retry(unpaid.pk), "ineligible")

        confirmed_manual = _create_registration()
        attempt = _create_attempt(confirmed_manual, status=PaymentAttempt.Status.CANCELLED)
        with transaction.atomic():
            _settle_provider_payment_locked(
                attempt_pk=attempt.pk,
                provider_payment=_payment_entity(
                    payment_id=f"pay_{uuid4().hex[:14]}",
                    order_id=attempt.provider_order_id,
                    status="captured",
                ),
                provider_mode="test",
                source="checkout_verify",
            )
        confirmed_manual.status = Registration.Status.CONFIRMED
        confirmed_manual.save(update_fields=("status",))
        self.assertEqual(
            queue_confirmation_email_retry(confirmed_manual.pk),
            "ineligible",
        )


@skipIf(
    connection.vendor != "postgresql",
    "PostgreSQL row-locking and SKIP LOCKED concurrency tests require PostgreSQL.",
)
@override_settings(**PHASE5_SETTINGS)
class ConfirmationEmailPostgreSQLConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    def test_concurrent_workers_cannot_claim_same_outbox_delivery(self):
        reg = _create_registration()
        _create_accepted_capture(reg)
        barrier = Barrier(2)

        def worker():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return claim_next_confirmation_email()
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            claims = list(executor.map(lambda _: worker(), range(2)))

        non_none = [c for c in claims if c is not None]
        self.assertEqual(len(non_none), 1)
        self.assertEqual(
            PaymentConfirmationOutbox.objects.get(registration=reg).attempt_count,
            1,
        )

    def test_concurrent_captures_create_single_outbox_record(self):
        reg = _create_registration()
        attempt = _create_attempt(reg)
        payment_id = f"pay_{uuid4().hex[:14]}"
        entity = _payment_entity(
            payment_id=payment_id,
            order_id=attempt.provider_order_id,
            status="captured",
        )
        barrier = Barrier(2)

        def settle():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                with transaction.atomic():
                    return _settle_provider_payment_locked(
                        attempt_pk=attempt.pk,
                        provider_payment=entity,
                        provider_mode="test",
                        source="webhook",
                    ).outcome
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(lambda _: settle(), range(2)))

        self.assertCountEqual(outcomes, ["captured_accepted", "already_accepted"])
        self.assertEqual(
            PaymentConfirmationOutbox.objects.filter(registration=reg).count(),
            1,
        )
