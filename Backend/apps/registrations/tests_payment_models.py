from django.core.exceptions import ValidationError
from django.contrib.admin.sites import AdminSite
from django.db import IntegrityError, connection, transaction
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone
from datetime import timedelta

from .admin import PaymentAttemptAdmin
from .models import (
    PaymentAttempt,
    PaymentTransaction,
    PaymentWebhookEvent,
    Registration,
    RegistrationAccessGrant,
)


def create_registration_row(**overrides):
    details = {
        "full_name": "Test Participant",
        "student_number": "AKG123",
        "college_email": "participant@akgec.ac.in",
        "phone_number": "+911234567890",
        "branch": "Computer Science",
        "gender": "Not specified",
        "residence": "day_scholar",
    }
    details.update(overrides)
    return Registration.objects.create(**details)


class PaymentModelTests(TestCase):
    def setUp(self):
        self.registration = create_registration_row()

    def test_payment_attempt_snapshots_configured_fee_and_currency(self):
        attempt = PaymentAttempt.objects.create(
            registration=self.registration,
            idempotency_key="attempt-1",
            amount_paise=1,
            currency="USD",
            mode=PaymentAttempt.Mode.LIVE,
        )
        self.assertEqual(attempt.amount_paise, 9900)
        self.assertEqual(attempt.currency, "INR")
        self.assertEqual(attempt.mode, "test")
        self.assertEqual(attempt.status, PaymentAttempt.Status.CREATED)
        self.assertIsNone(attempt.provider_order_id)
        self.registration.refresh_from_db()
        self.assertEqual(
            self.registration.status,
            Registration.Status.AWAITING_PAYMENT,
        )

    def test_new_payment_attempt_must_start_created(self):
        attempt = PaymentAttempt.objects.create(
            registration=self.registration,
            idempotency_key="initial-created-status",
            status=PaymentAttempt.Status.CREATED,
        )
        self.assertEqual(attempt.status, PaymentAttempt.Status.CREATED)

        for status_value, _label in PaymentAttempt.Status.choices:
            if status_value == PaymentAttempt.Status.CREATED:
                continue
            with self.subTest(status=status_value):
                with self.assertRaises(ValidationError):
                    PaymentAttempt.objects.create(
                        registration=self.registration,
                        idempotency_key=f"initial-{status_value}",
                        status=status_value,
                        provider_order_id=(
                            "order_InitialStatus001"
                            if status_value == PaymentAttempt.Status.ORDER_CREATED
                            else None
                        ),
                    )

    def test_payment_attempt_admin_disables_single_and_bulk_delete(self):
        model_admin = PaymentAttemptAdmin(PaymentAttempt, AdminSite())
        request = RequestFactory().get("/admin/")

        self.assertFalse(model_admin.has_delete_permission(request))
        self.assertNotIn("delete_selected", model_admin.get_actions(request))

    def test_manual_reconciliation_marker_cannot_be_cleared_or_admin_edited(self):
        attempt = PaymentAttempt.objects.create(
            registration=self.registration,
            idempotency_key="manual-reconciliation-marker",
        )
        attempt.status = PaymentAttempt.Status.CANCELLED
        attempt.save(update_fields=("status",))
        attempt.status = PaymentAttempt.Status.RECONCILIATION_REQUIRED
        attempt.manual_reconciliation_required = True
        attempt.save(
            update_fields=("status", "manual_reconciliation_required")
        )

        model_admin = PaymentAttemptAdmin(PaymentAttempt, AdminSite())
        request = RequestFactory().get("/admin/")
        self.assertIn(
            "manual_reconciliation_required",
            model_admin.get_readonly_fields(request, attempt),
        )
        with self.assertRaises(ValidationError):
            PaymentAttempt.objects.filter(pk=attempt.pk).update(
                manual_reconciliation_required=False
            )

        attempt.manual_reconciliation_required = False
        with self.assertRaises(ValidationError):
            attempt.save(update_fields=("manual_reconciliation_required",))

        attempt.refresh_from_db()
        self.assertEqual(
            attempt.status,
            PaymentAttempt.Status.RECONCILIATION_REQUIRED,
        )
        self.assertTrue(attempt.manual_reconciliation_required)

    @override_settings(
        NIMBUS_REGISTRATION_FEE_PAISE=9900,
        NIMBUS_PAYMENT_CURRENCY="INR",
        RAZORPAY_MODE="test",
    )
    def test_existing_attempt_is_not_resnapshotted_on_update(self):
        attempt = PaymentAttempt.objects.create(
            registration=self.registration,
            idempotency_key="attempt-update",
        )
        with self.assertRaises(ValidationError):
            PaymentAttempt.objects.filter(pk=attempt.pk).update(
                status=PaymentAttempt.Status.PENDING
            )
        attempt.status = PaymentAttempt.Status.PENDING
        attempt.save(update_fields=("status",))
        attempt.refresh_from_db()
        attempt.status = PaymentAttempt.Status.FAILED
        attempt.save(update_fields=("status",))
        attempt.refresh_from_db()
        self.assertEqual(attempt.amount_paise, 9900)
        self.assertEqual(attempt.status, PaymentAttempt.Status.FAILED)

    def test_payment_attempt_idempotency_is_unique_per_registration(self):
        PaymentAttempt.objects.create(
            registration=self.registration,
            idempotency_key="same-key",
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PaymentAttempt.objects.create(
                    registration=self.registration,
                    idempotency_key="same-key",
                )

        other = create_registration_row(
            student_number="AKG999",
            college_email="other@akgec.ac.in",
        )
        other_attempt = PaymentAttempt.objects.create(
            registration=other,
            idempotency_key="same-key",
        )
        self.assertEqual(other_attempt.idempotency_key, "same-key")

    def test_phase3_migration_rollback_guard_preserves_unresolved_state(self):
        from importlib import import_module
        from types import SimpleNamespace

        reject_unsafe_rollback = import_module(
            "apps.registrations.migrations.0006_paymentattempt_phase3_guards"
        ).reject_unsafe_rollback

        attempt = PaymentAttempt.objects.create(
            registration=self.registration,
            idempotency_key="rollback-reconciliation",
        )
        attempt.status = PaymentAttempt.Status.RECONCILIATION_REQUIRED
        attempt.save(update_fields=("status",))

        with self.assertRaisesRegex(RuntimeError, "No payment state was changed"):
            reject_unsafe_rollback(
                SimpleNamespace(get_model=lambda app, model: PaymentAttempt),
                SimpleNamespace(connection=connection),
            )
        attempt.refresh_from_db()
        self.assertEqual(
            attempt.status,
            PaymentAttempt.Status.RECONCILIATION_REQUIRED,
        )

    def test_provider_order_id_and_payment_id_are_unique(self):
        first = PaymentAttempt.objects.create(
            registration=self.registration,
            idempotency_key="order-1",
            provider_order_id="order_ABC",
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PaymentAttempt.objects.create(
                    registration=self.registration,
                    idempotency_key="order-2",
                    provider_order_id="order_ABC",
                )

        transaction_row = PaymentTransaction.objects.create(
            payment_attempt=first,
            registration=self.registration,
            amount_paise=9900,
            currency="INR",
            mode="test",
            status=PaymentTransaction.Status.CAPTURED,
            provider_payment_id="pay_ABC",
            provider_order_id="order_ABC",
        )
        with self.assertRaises((IntegrityError, ValidationError)):
            with transaction.atomic():
                PaymentTransaction.objects.create(
                    payment_attempt=first,
                    registration=self.registration,
                    amount_paise=9900,
                    currency="INR",
                    mode="test",
                    status=PaymentTransaction.Status.FAILED,
                    provider_payment_id="pay_ABC",
                )
        self.assertEqual(transaction_row.provider_payment_id, "pay_ABC")

    def test_webhook_event_id_is_unique(self):
        attempt = PaymentAttempt.objects.create(
            registration=self.registration,
            idempotency_key="hook-1",
        )
        PaymentWebhookEvent.objects.create(
            provider_event_id="evt_1",
            event_type="payment.captured",
            payload_digest="a" * 64,
            mode="test",
            payment_attempt=attempt,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PaymentWebhookEvent.objects.create(
                    provider_event_id="evt_1",
                    event_type="payment.failed",
                    payload_digest="b" * 64,
                    mode="test",
                )

    def test_amount_and_currency_constraints(self):
        attempt = PaymentAttempt.objects.create(
            registration=self.registration,
            idempotency_key="constraint-1",
        )
        with self.assertRaises((IntegrityError, ValidationError)):
            with transaction.atomic():
                PaymentTransaction.objects.create(
                    payment_attempt=attempt,
                    registration=self.registration,
                    amount_paise=0,
                    currency="INR",
                    mode="test",
                    status=PaymentTransaction.Status.FAILED,
                )
        with self.assertRaises((IntegrityError, ValidationError)):
            with transaction.atomic():
                PaymentTransaction.objects.create(
                    payment_attempt=attempt,
                    registration=self.registration,
                    amount_paise=9900,
                    currency="USD",
                    mode="test",
                    status=PaymentTransaction.Status.FAILED,
                )

    def test_creating_payment_models_does_not_confirm_registration(self):
        attempt = PaymentAttempt.objects.create(
            registration=self.registration,
            idempotency_key="no-confirm",
        )
        PaymentTransaction.objects.create(
            payment_attempt=attempt,
            registration=self.registration,
            amount_paise=9900,
            currency="INR",
            mode="test",
            status=PaymentTransaction.Status.CAPTURED,
            provider_payment_id="pay_NOCONFIRM",
        )
        self.registration.refresh_from_db()
        self.assertEqual(
            self.registration.status,
            Registration.Status.AWAITING_PAYMENT,
        )
        self.assertEqual(PaymentAttempt.objects.count(), 1)

    def test_transaction_must_match_attempt_registration_and_snapshot(self):
        attempt = PaymentAttempt.objects.create(
            registration=self.registration,
            idempotency_key="snapshot-match",
        )
        other = create_registration_row(
            student_number="AKG998",
            college_email="other@akgec.ac.in",
        )
        base = {
            "payment_attempt": attempt,
            "registration": self.registration,
            "amount_paise": attempt.amount_paise,
            "currency": attempt.currency,
            "mode": attempt.mode,
            "status": PaymentTransaction.Status.FAILED,
        }
        for changes in (
            {"registration": other},
            {"amount_paise": attempt.amount_paise + 1},
            {"currency": "USD"},
            {"mode": "live"},
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(ValidationError):
                    PaymentTransaction.objects.create(**(base | changes))

    def test_queryset_updates_cannot_mutate_payment_snapshots(self):
        attempt = PaymentAttempt.objects.create(
            registration=self.registration,
            idempotency_key="immutable-update",
        )
        row = PaymentTransaction.objects.create(
            payment_attempt=attempt,
            registration=self.registration,
            amount_paise=attempt.amount_paise,
            currency=attempt.currency,
            mode=attempt.mode,
            status=PaymentTransaction.Status.FAILED,
        )
        invalid_bulk_attempt = PaymentAttempt(
            registration=self.registration,
            idempotency_key="bulk-create-attempt",
            amount_paise=1,
            currency="USD",
            mode="live",
        )
        for manager in (PaymentAttempt.objects, PaymentAttempt._base_manager):
            with self.subTest(manager=manager.name):
                with self.assertRaises(ValidationError):
                    manager.filter(pk=attempt.pk).update(amount_paise=1)
                with self.assertRaises(ValidationError):
                    manager.filter(pk=attempt.pk).update(
                        status=PaymentAttempt.Status.PAID
                    )
                attempt.status = PaymentAttempt.Status.PAID
                with self.assertRaises(ValidationError):
                    manager.bulk_update([attempt], ["status"])
                attempt.amount_paise = 1
                with self.assertRaises(ValidationError):
                    manager.bulk_update([attempt], ["amount_paise"])
                with self.assertRaises(ValidationError):
                    manager.bulk_create([invalid_bulk_attempt])

        attempt.refresh_from_db()
        attempt.status = PaymentAttempt.Status.PENDING
        attempt.save(update_fields=("status",))
        attempt.status = PaymentAttempt.Status.PAID
        attempt.save(update_fields=("status",))
        attempt.refresh_from_db()
        attempt.status = PaymentAttempt.Status.FAILED
        with self.assertRaises(ValidationError):
            attempt.save(update_fields=("status",))

        with self.assertRaises(ValidationError):
            PaymentTransaction.objects.filter(pk=row.pk).update(registration_id=999)
        with self.assertRaises(ValidationError):
            PaymentTransaction.objects.bulk_update([row], ["amount_paise"])
        invalid_bulk_row = PaymentTransaction(
            payment_attempt=attempt,
            registration=self.registration,
            amount_paise=attempt.amount_paise + 1,
            currency=attempt.currency,
            mode=attempt.mode,
            status=PaymentTransaction.Status.FAILED,
        )
        with self.assertRaises(ValidationError):
            PaymentTransaction.objects.bulk_create([invalid_bulk_row])

    def test_grant_expiry_and_scope_lifecycle_are_validated(self):
        with self.assertRaises(ValidationError):
            RegistrationAccessGrant.objects.create(
                registration=self.registration,
                token_hash="a" * 64,
                expires_at=timezone.now() - timedelta(seconds=1),
            )
        with self.assertRaises(ValidationError):
            RegistrationAccessGrant.objects.create(
                registration=self.registration,
                token_hash="b" * 64,
                scope="other_scope",
                expires_at=timezone.now() + timedelta(minutes=5),
            )
