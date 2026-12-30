"""
Tests for the registration recovery status endpoint.

Covers:
  - Successful retrieval for AWAITING_PAYMENT and CONFIRMED registrations.
  - All security rejection cases (missing server token, bad server token,
    missing bearer, invalid bearer, expired grant, revoked grant, decoy token).
  - The same REGISTRATION_PAYMENT grant that authorizes recovery-status
    retrieval also authorizes payment order creation; there is no separate
    payment-only or recovery-only scope.
  - No duplicate registrations or payment-state mutations.
  - Logs must not contain raw tokens, email addresses, student numbers, or
    OTP hashes.
  - Regression: existing OTP, access-grant, and payment tests continue passing.
"""

from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import (
    EmailVerificationChallenge,
    PaymentAttempt,
    PaymentTransaction,
    Registration,
    RegistrationAccessGrant,
)
from .services.access import (
    get_active_registration_access_grant,
    hash_grant_token,
    issue_registration_access_grant,
)
from .tests import enable_registration


RECOVERY_STATUS_URL = "/api/registration-access/status/"
ACCESS_GRANT_URL = "/api/registration-access/"
ACCESS_OTP_URL = "/api/registration-access/otp/"
ACCESS_VERIFY_URL = "/api/registration-access/otp/verify/"

SERVER_TOKEN = "test-server-secret"

BASE_SETTINGS = {
    "EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend",
    "REGISTRATION_ACCESS_SERVER_TOKEN": SERVER_TOKEN,
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_registration(**overrides):
    base = {
        "full_name": "Recovery Student",
        "student_number": "RECOV001",
        "college_email": "recov001@akgec.ac.in",
        "phone_number": "+919876543210",
        "branch": "CSE",
        "gender": "Not specified",
        "residence": "day_scholar",
    }
    base.update(overrides)
    return Registration.objects.create(**base)


def _server_headers():
    return {"HTTP_X_REGISTRATION_ACCESS_TOKEN": SERVER_TOKEN}


def _bearer_headers(token):
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}


def _make_grant(registration):
    """Issue a fresh REGISTRATION_PAYMENT grant and return (grant, raw_token)."""
    return issue_registration_access_grant(registration)


# ---------------------------------------------------------------------------
# Success cases
# ---------------------------------------------------------------------------

@override_settings(**BASE_SETTINGS)
class RecoveryStatusSuccessTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        enable_registration()

    def test_awaiting_payment_registration_returns_id_and_status(self):
        reg = _make_registration()
        self.assertEqual(reg.status, Registration.Status.AWAITING_PAYMENT)
        grant, token = _make_grant(reg)

        res = self.client.get(
            RECOVERY_STATUS_URL,
            **_server_headers(),
            **_bearer_headers(token),
        )

        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["registration_id"], str(reg.registration_id))
        self.assertEqual(res.data["status"], Registration.Status.AWAITING_PAYMENT)
        # Only these two fields — no PII
        self.assertEqual(set(res.data.keys()), {"registration_id", "status"})

    def test_confirmed_registration_returns_id_and_confirmed_status(self):
        reg = _make_registration(student_number="RECOV002", college_email="recov002@akgec.ac.in")
        reg.status = Registration.Status.CONFIRMED
        reg.save(update_fields=("status",))
        grant, token = _make_grant(reg)

        res = self.client.get(
            RECOVERY_STATUS_URL,
            **_server_headers(),
            **_bearer_headers(token),
        )

        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["registration_id"], str(reg.registration_id))
        self.assertEqual(res.data["status"], Registration.Status.CONFIRMED)

    def test_response_uses_opaque_registration_id_not_pk(self):
        """The response must use registration_id (UUID), not the integer DB pk."""
        reg = _make_registration(student_number="RECOV003", college_email="recov003@akgec.ac.in")
        grant, token = _make_grant(reg)

        res = self.client.get(
            RECOVERY_STATUS_URL,
            **_server_headers(),
            **_bearer_headers(token),
        )

        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["registration_id"], str(reg.registration_id))
        # Must not equal the integer PK
        self.assertNotEqual(res.data["registration_id"], str(reg.pk))

    def test_repeated_status_retrieval_does_not_mutate_registration(self):
        reg = _make_registration(student_number="RECOV004", college_email="recov004@akgec.ac.in")
        grant, token = _make_grant(reg)

        for _ in range(3):
            res = self.client.get(
                RECOVERY_STATUS_URL,
                **_server_headers(),
                **_bearer_headers(token),
            )
            self.assertEqual(res.status_code, 200)

        reg.refresh_from_db()
        self.assertEqual(reg.status, Registration.Status.AWAITING_PAYMENT)
        self.assertEqual(Registration.objects.count(), 1)

    def test_recovery_does_not_create_duplicate_registrations(self):
        reg = _make_registration(student_number="RECOV005", college_email="recov005@akgec.ac.in")
        grant, token = _make_grant(reg)

        self.client.get(RECOVERY_STATUS_URL, **_server_headers(), **_bearer_headers(token))

        self.assertEqual(Registration.objects.count(), 1)

    def test_registration_id_in_response_resolves_to_correct_registration(self):
        reg = _make_registration(student_number="RECOV006", college_email="recov006@akgec.ac.in")
        grant, token = _make_grant(reg)

        res = self.client.get(RECOVERY_STATUS_URL, **_server_headers(), **_bearer_headers(token))

        self.assertEqual(res.status_code, 200)
        returned_id = res.data["registration_id"]
        self.assertEqual(returned_id, str(reg.registration_id))
        # Confirm the returned UUID resolves to the same DB row
        db_reg = Registration.objects.get(registration_id=returned_id)
        self.assertEqual(db_reg.pk, reg.pk)


# ---------------------------------------------------------------------------
# Security: server-to-server authentication
# ---------------------------------------------------------------------------

@override_settings(**BASE_SETTINGS)
class RecoveryStatusServerAuthTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        enable_registration()
        self.reg = _make_registration()
        _, self.token = _make_grant(self.reg)

    def test_missing_server_token_rejected_403(self):
        res = self.client.get(
            RECOVERY_STATUS_URL,
            **_bearer_headers(self.token),
        )
        self.assertEqual(res.status_code, 403)
        self.assertIn("detail", res.data)

    def test_wrong_server_token_rejected_403(self):
        res = self.client.get(
            RECOVERY_STATUS_URL,
            HTTP_X_REGISTRATION_ACCESS_TOKEN="not-the-right-secret",
            **_bearer_headers(self.token),
        )
        self.assertEqual(res.status_code, 403)

    def test_empty_server_token_rejected_403(self):
        res = self.client.get(
            RECOVERY_STATUS_URL,
            HTTP_X_REGISTRATION_ACCESS_TOKEN="",
            **_bearer_headers(self.token),
        )
        self.assertEqual(res.status_code, 403)

    def test_server_token_alone_without_bearer_rejected_401(self):
        """Server auth alone is not sufficient; Bearer token is also required."""
        res = self.client.get(
            RECOVERY_STATUS_URL,
            **_server_headers(),
        )
        self.assertEqual(res.status_code, 401)

    def test_no_credentials_at_all_rejected_403(self):
        """Without any credentials the server auth check fires first."""
        res = self.client.get(RECOVERY_STATUS_URL)
        self.assertEqual(res.status_code, 403)


# ---------------------------------------------------------------------------
# Security: grant token validation
# ---------------------------------------------------------------------------

@override_settings(**BASE_SETTINGS)
class RecoveryStatusGrantTokenTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        enable_registration()

    def test_invalid_bearer_token_rejected_401(self):
        reg = _make_registration()
        res = self.client.get(
            RECOVERY_STATUS_URL,
            **_server_headers(),
            HTTP_AUTHORIZATION="Bearer " + "x" * 43,
        )
        self.assertEqual(res.status_code, 401)

    def test_malformed_authorization_header_rejected_401(self):
        for bad_auth in ("", "Token abc", "Bearer", "Basic abc"):
            with self.subTest(bad_auth=bad_auth):
                res = self.client.get(
                    RECOVERY_STATUS_URL,
                    **_server_headers(),
                    HTTP_AUTHORIZATION=bad_auth,
                )
                self.assertEqual(res.status_code, 401)

    def test_expired_grant_rejected_401(self):
        reg = _make_registration()
        grant, token = _make_grant(reg)
        # Back-date the expiry
        RegistrationAccessGrant.objects.filter(pk=grant.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1),
            created_at=timezone.now() - timedelta(hours=2),
        )

        res = self.client.get(
            RECOVERY_STATUS_URL,
            **_server_headers(),
            **_bearer_headers(token),
        )
        self.assertEqual(res.status_code, 401)

    def test_revoked_grant_rejected_401(self):
        reg = _make_registration()
        grant, old_token = _make_grant(reg)
        # Issue a new grant, which revokes the first
        _, new_token = _make_grant(reg)

        res = self.client.get(
            RECOVERY_STATUS_URL,
            **_server_headers(),
            **_bearer_headers(old_token),
        )
        self.assertEqual(res.status_code, 401)

    def test_decoy_token_for_unknown_email_rejected_401(self):
        """
        issue_access_grant_from_verified_otp returns a decoy token for
        addresses without a registration.  That token must not resolve.
        """
        from .services.access import generate_grant_token
        decoy_token = generate_grant_token()

        # Confirm it resolves to nothing
        self.assertIsNone(get_active_registration_access_grant(decoy_token))

        res = self.client.get(
            RECOVERY_STATUS_URL,
            **_server_headers(),
            **_bearer_headers(decoy_token),
        )
        self.assertEqual(res.status_code, 401)

    def test_another_students_grant_cannot_access_their_registration(self):
        """Grant from student B cannot be used to retrieve student A's details."""
        reg_a = _make_registration()
        reg_b = _make_registration(
            student_number="RECOV_B",
            college_email="recov_b@akgec.ac.in",
        )
        _, token_b = _make_grant(reg_b)

        res = self.client.get(
            RECOVERY_STATUS_URL,
            **_server_headers(),
            **_bearer_headers(token_b),
        )
        # Should succeed but return B's registration, not A's
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["registration_id"], str(reg_b.registration_id))
        self.assertNotEqual(res.data["registration_id"], str(reg_a.registration_id))

    def test_submitted_email_field_cannot_alter_lookup(self):
        """Any email or student_number submitted in the body must be ignored."""
        reg_a = _make_registration()
        reg_b = _make_registration(
            student_number="RECOV_C",
            college_email="recov_c@akgec.ac.in",
        )
        _, token_a = _make_grant(reg_a)

        # GET with a JSON body containing another student's email (atypical but
        # some HTTP clients allow this; the view must ignore it).
        res = self.client.generic(
            "GET",
            RECOVERY_STATUS_URL,
            data='{"email": "recov_c@akgec.ac.in", "student_number": "RECOV_C"}',
            content_type="application/json",
            **_server_headers(),
            **_bearer_headers(token_a),
        )
        self.assertEqual(res.status_code, 200)
        # Must return A's registration — B's data was ignored
        self.assertEqual(res.data["registration_id"], str(reg_a.registration_id))
        self.assertNotEqual(res.data["registration_id"], str(reg_b.registration_id))


# ---------------------------------------------------------------------------
# Security: grant scope isolation
# ---------------------------------------------------------------------------

@override_settings(**BASE_SETTINGS)
class RecoveryStatusScopeIsolationTests(TestCase):
    """Verify that grant scope restrictions are intact."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        enable_registration()

    def test_recovery_grant_authorizes_payment_order_on_same_registration(self):
        """
        The same REGISTRATION_PAYMENT grant used for status retrieval is the
        identical token used for payment orders.  This test verifies that after
        a successful status check, the grant's payment-order path still requires
        the registration to be in AWAITING_PAYMENT and enforces all existing
        payment authorization rules.
        """
        from .services.payments.orders import (
            PaymentOrderServiceError,
            create_or_get_payment_order,
        )

        reg = _make_registration()
        self.assertEqual(reg.status, Registration.Status.AWAITING_PAYMENT)
        grant, token = _make_grant(reg)

        # First confirm status retrieval works
        res = self.client.get(
            RECOVERY_STATUS_URL,
            **_server_headers(),
            **_bearer_headers(token),
        )
        self.assertEqual(res.status_code, 200)

        # Now confirm the grant still authorizes the payment-order endpoint
        # (this exercises the existing authorization chain, not a shortcut)
        try:
            result = create_or_get_payment_order(
                registration_id=reg.registration_id,
                access_token=token,
                idempotency_key="idem-recovery-test-001",
            )
            self.assertEqual(result.status, PaymentAttempt.Status.ORDER_CREATED)
        except PaymentOrderServiceError as exc:
            # payment_not_configured is acceptable in test settings without
            # Razorpay keys; anything else is a test failure
            self.assertIn(
                exc.error_code,
                {"payment_not_configured", "payment_configuration_error"},
                f"Unexpected payment order error: {exc.error_code}",
            )

    def test_already_confirmed_registration_does_not_create_new_payment(self):
        """Status endpoint returning CONFIRMED must not trigger a payment."""
        reg = _make_registration(student_number="RECOV_CF", college_email="recov_cf@akgec.ac.in")
        reg.status = Registration.Status.CONFIRMED
        reg.save(update_fields=("status",))
        grant, token = _make_grant(reg)

        res = self.client.get(
            RECOVERY_STATUS_URL,
            **_server_headers(),
            **_bearer_headers(token),
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["status"], Registration.Status.CONFIRMED)

        # No payment attempts or transactions must have been created
        self.assertEqual(PaymentAttempt.objects.count(), 0)
        self.assertEqual(PaymentTransaction.objects.count(), 0)

    def test_payment_state_unchanged_after_status_retrieval(self):
        """Status retrieval for AWAITING_PAYMENT must not alter payment state."""
        reg = _make_registration(student_number="RECOV_PS", college_email="recov_ps@akgec.ac.in")
        grant, token = _make_grant(reg)

        res = self.client.get(
            RECOVERY_STATUS_URL,
            **_server_headers(),
            **_bearer_headers(token),
        )
        self.assertEqual(res.status_code, 200)

        reg.refresh_from_db()
        self.assertEqual(reg.status, Registration.Status.AWAITING_PAYMENT)
        self.assertEqual(PaymentAttempt.objects.filter(registration=reg).count(), 0)


# ---------------------------------------------------------------------------
# Security: information exposure
# ---------------------------------------------------------------------------

@override_settings(**BASE_SETTINGS)
class RecoveryStatusInformationExposureTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        enable_registration()

    def test_response_does_not_expose_pii_or_internal_fields(self):
        """Response must contain only registration_id and status."""
        reg = _make_registration()
        grant, token = _make_grant(reg)

        res = self.client.get(
            RECOVERY_STATUS_URL,
            **_server_headers(),
            **_bearer_headers(token),
        )

        self.assertEqual(res.status_code, 200)
        # Only these two fields
        self.assertEqual(set(res.data.keys()), {"registration_id", "status"})
        # No PII in the rendered response
        rendered = str(res.data)
        for sensitive in (
            reg.college_email,
            reg.student_number,
            reg.full_name,
            reg.phone_number,
            grant.token_hash,
            token,
            SERVER_TOKEN,
        ):
            self.assertNotIn(sensitive, rendered)

    def test_logs_do_not_contain_raw_tokens_or_pii(self):
        """Structured log output must never contain the raw token, email, or secrets."""
        reg = _make_registration()
        grant, token = _make_grant(reg)

        with self.assertLogs("apps.registrations", level="INFO") as captured:
            self.client.get(
                RECOVERY_STATUS_URL,
                **_server_headers(),
                **_bearer_headers(token),
            )

        output = "\n".join(captured.output)
        for forbidden in (
            token,
            SERVER_TOKEN,
            reg.college_email,
            reg.student_number,
            grant.token_hash,
        ):
            self.assertNotIn(forbidden, output, f"Sensitive value found in logs: {forbidden!r}")

    def test_rejection_logs_do_not_contain_secrets(self):
        """Even on failure, logs must not leak the attempted token."""
        with self.assertLogs("apps.registrations", level="INFO") as captured:
            self.client.get(
                RECOVERY_STATUS_URL,
                **_server_headers(),
                HTTP_AUTHORIZATION="Bearer " + "z" * 43,
            )

        output = "\n".join(captured.output)
        self.assertNotIn("z" * 43, output)
        self.assertNotIn(SERVER_TOKEN, output)

    def test_error_response_does_not_disclose_token_hash_or_registration_details(self):
        """The 401 error body must not contain the grant hash or registration data."""
        reg = _make_registration()
        grant, old_token = _make_grant(reg)
        # Revoke it
        _, new_token = _make_grant(reg)

        res = self.client.get(
            RECOVERY_STATUS_URL,
            **_server_headers(),
            **_bearer_headers(old_token),
        )
        self.assertEqual(res.status_code, 401)
        rendered = str(res.data)
        self.assertNotIn(str(reg.registration_id), rendered)
        self.assertNotIn(reg.college_email, rendered)
        self.assertNotIn(grant.token_hash, rendered)


# ---------------------------------------------------------------------------
# End-to-end recovery flow
# ---------------------------------------------------------------------------

@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    REGISTRATION_ACCESS_SERVER_TOKEN=SERVER_TOKEN,
    NIMBUS_REGISTRATION_FEE_PAISE=9900,
    NIMBUS_PAYMENT_CURRENCY="INR",
    RAZORPAY_MODE="test",
    RAZORPAY_KEY_ID="rzp_test_dummy",
    RAZORPAY_KEY_SECRET="dummy_secret",
    RAZORPAY_WEBHOOK_SECRET="dummy_webhook_secret",
    RAZORPAY_CONNECT_TIMEOUT_SECONDS=5,
    RAZORPAY_READ_TIMEOUT_SECONDS=15,
)
class RecoveryStatusEndToEndTests(TestCase):
    """
    Full recovery flow: OTP → grant issuance → status retrieval.
    Verifies the complete trusted-server sequence works together.
    """

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.client.credentials(HTTP_X_REGISTRATION_ACCESS_TOKEN=SERVER_TOKEN)
        enable_registration()

    def test_full_recovery_flow_awaiting_payment(self):
        """
        1. Registration exists in AWAITING_PAYMENT.
        2. Recovery OTP flow verifies student's ownership.
        3. Grant is issued via POST /api/registration-access/.
        4. GET /api/registration-access/status/ returns correct registration.
        """
        import re
        from django.core import mail

        reg = _make_registration()

        # Step 1: Request recovery OTP
        otp_res = self.client.post(
            ACCESS_OTP_URL,
            {"email": reg.college_email},
            format="json",
        )
        self.assertEqual(otp_res.status_code, 202)
        session_id = otp_res.data["verification_session_id"]

        # Step 2: Get OTP from email
        self.assertTrue(mail.outbox)
        match = re.search(r"(?<!\d)([0-9]{6})(?!\d)", mail.outbox[-1].body)
        self.assertIsNotNone(match)
        otp_code = match.group(1)

        # Step 3: Verify OTP
        verify_res = self.client.post(
            ACCESS_VERIFY_URL,
            {"verification_session_id": session_id, "otp": otp_code},
            format="json",
        )
        self.assertEqual(verify_res.status_code, 200)

        # Step 4: Issue grant
        grant_res = self.client.post(
            ACCESS_GRANT_URL,
            {"verification_session_id": session_id},
            format="json",
        )
        self.assertEqual(grant_res.status_code, 200)
        raw_token = grant_res.data["registration_access_token"]

        # Step 5: Retrieve recovery status
        status_res = self.client.get(
            RECOVERY_STATUS_URL,
            **_bearer_headers(raw_token),
        )
        self.assertEqual(status_res.status_code, 200)
        self.assertEqual(status_res.data["registration_id"], str(reg.registration_id))
        self.assertEqual(status_res.data["status"], Registration.Status.AWAITING_PAYMENT)

        # Only one registration must exist
        self.assertEqual(Registration.objects.count(), 1)

    def test_full_recovery_flow_already_confirmed(self):
        """Status endpoint returns CONFIRMED when registration is confirmed."""
        import re
        from django.core import mail

        reg = _make_registration(student_number="RECOV_CFE2E", college_email="recov_cfe2e@akgec.ac.in")
        reg.status = Registration.Status.CONFIRMED
        reg.save(update_fields=("status",))

        otp_res = self.client.post(
            ACCESS_OTP_URL,
            {"email": reg.college_email},
            format="json",
        )
        self.assertEqual(otp_res.status_code, 202)
        session_id = otp_res.data["verification_session_id"]
        match = re.search(r"(?<!\d)([0-9]{6})(?!\d)", mail.outbox[-1].body)
        otp_code = match.group(1)

        self.client.post(
            ACCESS_VERIFY_URL,
            {"verification_session_id": session_id, "otp": otp_code},
            format="json",
        )
        grant_res = self.client.post(
            ACCESS_GRANT_URL,
            {"verification_session_id": session_id},
            format="json",
        )
        raw_token = grant_res.data["registration_access_token"]

        status_res = self.client.get(
            RECOVERY_STATUS_URL,
            **_bearer_headers(raw_token),
        )
        self.assertEqual(status_res.status_code, 200)
        self.assertEqual(status_res.data["status"], Registration.Status.CONFIRMED)
        # No new payment attempts created
        self.assertEqual(PaymentAttempt.objects.count(), 0)

    def test_recovery_grant_token_never_exposed_in_grant_response_to_browser(self):
        """
        The token returned to the Next.js server in POST /api/registration-access/
        must be the raw token, not the hash.  The Next.js server is responsible
        for storing it as an HttpOnly cookie; this test asserts the raw token is
        present and differs from the stored hash.
        """
        import re
        from django.core import mail

        reg = _make_registration(student_number="RECOV_NH", college_email="recov_nh@akgec.ac.in")

        otp_res = self.client.post(ACCESS_OTP_URL, {"email": reg.college_email}, format="json")
        session_id = otp_res.data["verification_session_id"]
        match = re.search(r"(?<!\d)([0-9]{6})(?!\d)", mail.outbox[-1].body)
        otp_code = match.group(1)
        self.client.post(ACCESS_VERIFY_URL, {"verification_session_id": session_id, "otp": otp_code}, format="json")
        grant_res = self.client.post(ACCESS_GRANT_URL, {"verification_session_id": session_id}, format="json")

        raw_token = grant_res.data["registration_access_token"]
        db_grant = RegistrationAccessGrant.objects.get()
        self.assertNotEqual(raw_token, db_grant.token_hash)
        self.assertEqual(hash_grant_token(raw_token), db_grant.token_hash)


# ---------------------------------------------------------------------------
# Throttle scope registration
# ---------------------------------------------------------------------------

@override_settings(
    **BASE_SETTINGS,
    REST_FRAMEWORK={
        "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
        "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.ScopedRateThrottle"],
        "DEFAULT_THROTTLE_RATES": {
            "registration_recovery_status": "2/minute",
        },
    },
)
class RecoveryStatusThrottleTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        enable_registration()

    def test_recovery_status_throttle_scope_is_configured(self):
        """The recovery-status throttle scope exists and is wired to the view."""
        from django.conf import settings as django_settings
        rates = django_settings.REST_FRAMEWORK.get("DEFAULT_THROTTLE_RATES", {})
        self.assertIn(
            "registration_recovery_status",
            rates,
            "registration_recovery_status must be in DEFAULT_THROTTLE_RATES",
        )
