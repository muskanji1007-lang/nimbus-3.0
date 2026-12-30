import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.core import mail
from django.core.cache import cache
from django.db import close_old_connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import (
    EmailVerificationChallenge,
    Registration,
    RegistrationAccessGrant,
)
from .services.access import (
    get_active_registration_access_grant,
    grant_token_matches,
    hash_grant_token,
)
from .tests import enable_registration


ACCESS_OTP_URL = "/api/registration-access/otp/"
ACCESS_RESEND_URL = "/api/registration-access/otp/resend/"
ACCESS_VERIFY_URL = "/api/registration-access/otp/verify/"
ACCESS_GRANT_URL = "/api/registration-access/"
SIGNUP_OTP_URL = "/api/email-verifications/"
SIGNUP_VERIFY_URL = "/api/email-verifications/verify/"
REGISTRATION_URL = "/api/registrations/"


def code_from_email(message):
    match = re.search(r"(?<!\d)([0-9]{6})(?!\d)", message.body)
    if match is None:
        raise AssertionError("The verification email did not contain a six-digit code.")
    return match.group(1)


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


def create_challenge(*, purpose, email="participant@akgec.ac.in", **overrides):
    challenge = EmailVerificationChallenge(
        email=email,
        purpose=purpose,
        expires_at=overrides.pop(
            "expires_at",
            timezone.now() + timedelta(minutes=5),
        ),
        is_verified=overrides.pop("is_verified", False),
        is_consumed=overrides.pop("is_consumed", False),
        consumed_at=overrides.pop("consumed_at", None),
        **overrides,
    )
    challenge.set_otp(overrides.get("otp") or "123456")
    if "otp" in overrides:
        challenge.set_otp(overrides["otp"])
    challenge.save()
    return challenge


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    REGISTRATION_ACCESS_SERVER_TOKEN="test-server-secret",
)
class RegistrationAccessAPITests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.client.credentials(
            HTTP_X_REGISTRATION_ACCESS_TOKEN="test-server-secret"
        )
        enable_registration()

    def request_access_otp(self, email="participant@akgec.ac.in"):
        response = self.client.post(ACCESS_OTP_URL, {"email": email}, format="json")
        self.assertEqual(response.status_code, 202)
        challenge = EmailVerificationChallenge.objects.get(
            session_id=response.data["verification_session_id"]
        )
        otp = None
        if mail.outbox:
            otp = code_from_email(mail.outbox[-1])
        return response, challenge, otp

    def test_signup_otp_defaults_to_signup_purpose(self):
        response = self.client.post(
            SIGNUP_OTP_URL,
            {"email": "participant@akgec.ac.in"},
            format="json",
        )
        self.assertEqual(response.status_code, 202)
        challenge = EmailVerificationChallenge.objects.get(
            session_id=response.data["verification_session_id"]
        )
        self.assertEqual(challenge.purpose, EmailVerificationChallenge.Purpose.SIGNUP)

    def test_access_otp_uses_isolated_purpose(self):
        create_registration_row()
        _, challenge, otp = self.request_access_otp()
        self.assertEqual(
            challenge.purpose,
            EmailVerificationChallenge.Purpose.ACCESS_RECOVERY,
        )
        self.assertIsNotNone(otp)
        self.assertNotEqual(challenge.otp_hash, otp)
        self.assertIn("continue your NIMBUS 3.0 registration", mail.outbox[-1].body)

    def test_signup_otp_cannot_issue_access_grant(self):
        create_registration_row()
        signup = self.client.post(
            SIGNUP_OTP_URL,
            {"email": "participant@akgec.ac.in"},
            format="json",
        )
        otp = code_from_email(mail.outbox[-1])
        verify = self.client.post(
            SIGNUP_VERIFY_URL,
            {
                "verification_session_id": signup.data["verification_session_id"],
                "otp": otp,
            },
            format="json",
        )
        self.assertEqual(verify.status_code, 200)

        grant_response = self.client.post(
            ACCESS_GRANT_URL,
            {"verification_session_id": signup.data["verification_session_id"]},
            format="json",
        )
        self.assertEqual(grant_response.status_code, 403)
        self.assertEqual(RegistrationAccessGrant.objects.count(), 0)

    def test_access_otp_cannot_create_registration(self):
        create_registration_row(student_number="OTHER1")
        _, challenge, otp = self.request_access_otp(email="newstudent@akgec.ac.in")
        # No registration for newstudent, so no email; forge a verified access challenge.
        access = create_challenge(
            purpose=EmailVerificationChallenge.Purpose.ACCESS_RECOVERY,
            email="access.only@akgec.ac.in",
            is_verified=True,
        )
        response = self.client.post(
            REGISTRATION_URL,
            {
                "full_name": "Access Only",
                "student_number": "AKGACCESS",
                "college_email": access.email,
                "phone_number": "+911234567890",
                "branch": "Computer Science",
                "gender": "Not specified",
                "residence": "day_scholar",
                "verification_session_id": str(access.session_id),
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            Registration.objects.filter(college_email=access.email).exists()
        )

    def test_access_otp_is_available_when_registration_is_closed(self):
        create_registration_row()
        availability = enable_registration()
        availability.is_registration_enabled = False
        availability.save()

        signup_response = self.client.post(
            SIGNUP_OTP_URL,
            {"email": "participant@akgec.ac.in"},
            format="json",
        )
        self.assertEqual(signup_response.status_code, 409)

        _, challenge, otp = self.request_access_otp()
        self.assertEqual(
            challenge.purpose,
            EmailVerificationChallenge.Purpose.ACCESS_RECOVERY,
        )
        verify = self.client.post(
            ACCESS_VERIFY_URL,
            {
                "verification_session_id": str(challenge.session_id),
                "otp": otp,
            },
            format="json",
        )
        self.assertEqual(verify.status_code, 200)

    def test_known_and_unknown_recovery_requests_have_same_generic_response(self):
        known_response = self.client.post(
            ACCESS_OTP_URL,
            {"email": "unknown@akgec.ac.in"},
            format="json",
        )
        create_registration_row()
        existing_response = self.client.post(
            ACCESS_OTP_URL,
            {"email": "participant@akgec.ac.in"},
            format="json",
        )

        self.assertEqual(known_response.status_code, 202)
        self.assertEqual(existing_response.status_code, 202)
        self.assertEqual(known_response.data["detail"], existing_response.data["detail"])
        self.assertIn("accepted for delivery", known_response.data["detail"])
        self.assertNotIn("registration", known_response.data["detail"].lower())
        unknown_challenge = EmailVerificationChallenge.objects.get(
            session_id=known_response.data["verification_session_id"]
        )
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(mail.outbox[0].to, ["unknown@akgec.ac.in"])
        self.assertEqual(mail.outbox[1].to, ["participant@akgec.ac.in"])
        self.assertEqual(
            unknown_challenge.purpose,
            EmailVerificationChallenge.Purpose.ACCESS_RECOVERY,
        )

    @patch("apps.registrations.services.verification.send_verification_email")
    def test_recovery_delivery_failure_is_same_for_known_and_unknown(self, send):
        from .services.email import EmailDeliveryError

        send.side_effect = EmailDeliveryError("provider detail must not escape")
        create_registration_row()
        known = self.client.post(
            ACCESS_OTP_URL,
            {"email": "participant@akgec.ac.in"},
            format="json",
        )
        unknown = self.client.post(
            ACCESS_OTP_URL,
            {"email": "unknown@akgec.ac.in"},
            format="json",
        )
        self.assertEqual(known.status_code, unknown.status_code)
        self.assertEqual(known.data, unknown.data)
        self.assertEqual(known.status_code, 503)

    @patch("apps.registrations.services.verification.send_verification_email")
    def test_recovery_resend_delivery_failure_is_same_for_known_and_unknown(self, send):
        from .services.email import EmailDeliveryError

        send.side_effect = EmailDeliveryError("provider detail must not escape")
        create_registration_row()
        challenges = [
            create_challenge(
                purpose=EmailVerificationChallenge.Purpose.ACCESS_RECOVERY,
                email=email,
                last_sent_at=timezone.now() - timedelta(minutes=2),
            )
            for email in ("participant@akgec.ac.in", "unknown@akgec.ac.in")
        ]
        responses = [
            self.client.post(
                ACCESS_RESEND_URL,
                {"verification_session_id": str(challenge.session_id)},
                format="json",
            )
            for challenge in challenges
        ]
        self.assertEqual(responses[0].status_code, responses[1].status_code)
        self.assertEqual(responses[0].data, responses[1].data)
        self.assertEqual(responses[0].status_code, 503)

    def test_access_grant_requires_verified_unconsumed_access_otp(self):
        create_registration_row()
        _, challenge, otp = self.request_access_otp()

        unverified = self.client.post(
            ACCESS_GRANT_URL,
            {"verification_session_id": str(challenge.session_id)},
            format="json",
        )
        self.assertEqual(unverified.status_code, 403)

        verify = self.client.post(
            ACCESS_VERIFY_URL,
            {
                "verification_session_id": str(challenge.session_id),
                "otp": otp,
            },
            format="json",
        )
        self.assertEqual(verify.status_code, 200)

        granted = self.client.post(
            ACCESS_GRANT_URL,
            {"verification_session_id": str(challenge.session_id)},
            format="json",
        )
        self.assertEqual(granted.status_code, 200)
        raw_token = granted.data["registration_access_token"]
        self.assertTrue(raw_token)
        grant = RegistrationAccessGrant.objects.get()
        self.assertNotEqual(grant.token_hash, raw_token)
        self.assertEqual(grant.token_hash, hash_grant_token(raw_token))
        self.assertTrue(grant_token_matches(grant, raw_token))
        self.assertEqual(
            grant.scope,
            RegistrationAccessGrant.Scope.REGISTRATION_PAYMENT,
        )
        self.assertIsNone(grant.revoked_at)
        self.assertGreater(grant.expires_at, timezone.now())
        challenge.refresh_from_db()
        self.assertTrue(challenge.is_consumed)

        reused = self.client.post(
            ACCESS_GRANT_URL,
            {"verification_session_id": str(challenge.session_id)},
            format="json",
        )
        self.assertEqual(reused.status_code, 409)

    def test_public_grant_responses_do_not_disclose_registration_existence(self):
        create_registration_row()
        known_challenge = create_challenge(
            purpose=EmailVerificationChallenge.Purpose.ACCESS_RECOVERY,
            is_verified=True,
        )
        unknown_challenge = create_challenge(
            purpose=EmailVerificationChallenge.Purpose.ACCESS_RECOVERY,
            email="unknown@akgec.ac.in",
            is_verified=True,
        )
        public_client = APIClient()
        responses = [
            public_client.post(
                ACCESS_GRANT_URL,
                {"verification_session_id": str(challenge.session_id)},
                format="json",
            )
            for challenge in (known_challenge, unknown_challenge)
        ]
        self.assertEqual(responses[0].status_code, responses[1].status_code)
        self.assertEqual(responses[0].data, responses[1].data)
        self.assertEqual(responses[0].status_code, 403)
        self.assertEqual(RegistrationAccessGrant.objects.count(), 0)

    def test_verified_unknown_address_never_receives_a_grant(self):
        challenge = create_challenge(
            purpose=EmailVerificationChallenge.Purpose.ACCESS_RECOVERY,
            email="unknown@akgec.ac.in",
            is_verified=True,
        )
        response = self.client.post(
            ACCESS_GRANT_URL,
            {"verification_session_id": str(challenge.session_id)},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("registration_access_token", response.data)
        self.assertIsNone(
            get_active_registration_access_grant(
                response.data["registration_access_token"]
            )
        )
        self.assertEqual(RegistrationAccessGrant.objects.count(), 0)

    def test_known_and_unknown_grant_issuance_have_the_same_response_shape(self):
        create_registration_row()
        known = create_challenge(
            purpose=EmailVerificationChallenge.Purpose.ACCESS_RECOVERY,
            is_verified=True,
        )
        unknown = create_challenge(
            purpose=EmailVerificationChallenge.Purpose.ACCESS_RECOVERY,
            email="unknown@akgec.ac.in",
            is_verified=True,
        )
        responses = [
            self.client.post(
                ACCESS_GRANT_URL,
                {"verification_session_id": str(challenge.session_id)},
                format="json",
            )
            for challenge in (known, unknown)
        ]
        self.assertEqual(responses[0].status_code, responses[1].status_code)
        self.assertEqual(set(responses[0].data), set(responses[1].data))
        self.assertEqual(
            responses[0].data["detail"],
            responses[1].data["detail"],
        )
        self.assertEqual(responses[0].status_code, 200)
        self.assertEqual(RegistrationAccessGrant.objects.count(), 1)

    def test_access_grant_does_not_log_raw_token(self):
        create_registration_row()
        _, challenge, otp = self.request_access_otp()
        self.client.post(
            ACCESS_VERIFY_URL,
            {
                "verification_session_id": str(challenge.session_id),
                "otp": otp,
            },
            format="json",
        )
        request_id = str(uuid4())
        with self.assertLogs("apps.registrations", level="INFO") as captured:
            response = self.client.post(
                ACCESS_GRANT_URL,
                {"verification_session_id": str(challenge.session_id)},
                format="json",
                HTTP_X_REQUEST_ID=request_id,
            )
        self.assertEqual(response.status_code, 200)
        output = "\n".join(captured.output)
        self.assertNotIn(response.data["registration_access_token"], output)
        self.assertNotIn(str(challenge.session_id), output)
        self.assertNotIn("participant@akgec.ac.in", output)

    def test_new_registration_issues_hashed_grant_in_same_transaction(self):
        signup = self.client.post(
            SIGNUP_OTP_URL,
            {"email": "participant@akgec.ac.in"},
            format="json",
        )
        otp = code_from_email(mail.outbox[-1])
        self.client.post(
            SIGNUP_VERIFY_URL,
            {
                "verification_session_id": signup.data["verification_session_id"],
                "otp": otp,
            },
            format="json",
        )
        response = self.client.post(
            REGISTRATION_URL,
            {
                "full_name": "Test Participant",
                "student_number": "AKG123",
                "college_email": "participant@akgec.ac.in",
                "phone_number": "+911234567890",
                "branch": "Computer Science",
                "gender": "Not specified",
                "residence": "day_scholar",
                "verification_session_id": signup.data["verification_session_id"],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        raw_token = response.data["registration_access_token"]
        registration = Registration.objects.get()
        grant = RegistrationAccessGrant.objects.get(registration=registration)
        self.assertEqual(registration.status, Registration.Status.AWAITING_PAYMENT)
        self.assertEqual(grant.token_hash, hash_grant_token(raw_token))
        self.assertNotEqual(grant.token_hash, raw_token)
        self.assertEqual(response.data["expires_at"], grant.expires_at)
        self.assertEqual(
            grant.scope,
            RegistrationAccessGrant.Scope.REGISTRATION_PAYMENT,
        )

    def test_duplicate_registration_does_not_reveal_existing_access(self):
        first_signup = self.client.post(
            SIGNUP_OTP_URL,
            {"email": "participant@akgec.ac.in"},
            format="json",
        )
        first_otp = code_from_email(mail.outbox[-1])
        self.client.post(
            SIGNUP_VERIFY_URL,
            {
                "verification_session_id": first_signup.data["verification_session_id"],
                "otp": first_otp,
            },
            format="json",
        )
        first = self.client.post(
            REGISTRATION_URL,
            {
                "full_name": "Test Participant",
                "student_number": "AKG123",
                "college_email": "participant@akgec.ac.in",
                "phone_number": "+911234567890",
                "branch": "Computer Science",
                "gender": "Not specified",
                "residence": "day_scholar",
                "verification_session_id": first_signup.data[
                    "verification_session_id"
                ],
            },
            format="json",
        )
        self.assertEqual(first.status_code, 201)

        second_signup = self.client.post(
            SIGNUP_OTP_URL,
            {"email": "participant@akgec.ac.in"},
            format="json",
        )
        second_otp = code_from_email(mail.outbox[-1])
        self.client.post(
            SIGNUP_VERIFY_URL,
            {
                "verification_session_id": second_signup.data["verification_session_id"],
                "otp": second_otp,
            },
            format="json",
        )
        duplicate = self.client.post(
            REGISTRATION_URL,
            {
                "full_name": "Test Participant",
                "student_number": "AKG999",
                "college_email": "PARTICIPANT@akgec.ac.in",
                "phone_number": "+911234567890",
                "branch": "Computer Science",
                "gender": "Not specified",
                "residence": "day_scholar",
                "verification_session_id": second_signup.data[
                    "verification_session_id"
                ],
            },
            format="json",
        )
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(
            duplicate.data,
            {"detail": "A registration already exists for this participant."},
        )
        self.assertNotIn("registration_access_token", duplicate.data)
        self.assertEqual(Registration.objects.count(), 1)
        self.assertEqual(RegistrationAccessGrant.objects.count(), 1)

    def test_revoked_and_expired_grants_are_not_active(self):
        registration = create_registration_row()
        from .services.access import issue_registration_access_grant

        grant, raw_token = issue_registration_access_grant(registration)
        self.assertTrue(grant_token_matches(grant, raw_token))
        self.assertEqual(get_active_registration_access_grant(raw_token), grant)
        replacement, new_token = issue_registration_access_grant(registration)
        grant.refresh_from_db()
        self.assertIsNotNone(grant.revoked_at)
        self.assertNotEqual(grant.token_hash, replacement.token_hash)
        self.assertTrue(grant_token_matches(replacement, new_token))
        self.assertFalse(grant_token_matches(grant, raw_token) and grant.revoked_at is None)
        self.assertIsNone(get_active_registration_access_grant(raw_token))

        self.assertIsNone(
            get_active_registration_access_grant(
                new_token,
                now=replacement.expires_at + timedelta(seconds=1),
            )
        )

    def test_access_otp_request_is_rate_limited_on_its_own_scope(self):
        for index in range(5):
            create_registration_row(
                student_number=f"AKG{index}",
                college_email=f"participant{index}@akgec.ac.in",
            )
            response = self.client.post(
                ACCESS_OTP_URL,
                {"email": f"participant{index}@akgec.ac.in"},
                format="json",
            )
            self.assertEqual(response.status_code, 202)

        throttled = self.client.post(
            ACCESS_OTP_URL,
            {"email": "sixth@akgec.ac.in"},
            format="json",
        )
        self.assertEqual(throttled.status_code, 429)
        signup = self.client.post(
            SIGNUP_OTP_URL,
            {"email": "signup.scope@akgec.ac.in"},
            format="json",
        )
        self.assertEqual(signup.status_code, 202)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    REGISTRATION_ACCESS_SERVER_TOKEN="test-server-secret",
)
class ConcurrentAccessGrantTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        cache.clear()
        enable_registration()
        self.registration = create_registration_row()
        self.challenge = create_challenge(
            purpose=EmailVerificationChallenge.Purpose.ACCESS_RECOVERY,
            email=self.registration.college_email,
            is_verified=True,
        )

    def test_concurrent_grant_issuance_consumes_one_session(self):
        barrier = Barrier(2)
        payload = {"verification_session_id": str(self.challenge.session_id)}

        def issue_grant():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return APIClient().post(
                    ACCESS_GRANT_URL,
                    payload,
                    format="json",
                    HTTP_X_REGISTRATION_ACCESS_TOKEN="test-server-secret",
                ).status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(lambda _: issue_grant(), range(2)))

        self.assertCountEqual(responses, [200, 409])
        self.assertEqual(RegistrationAccessGrant.objects.count(), 1)
        self.challenge.refresh_from_db()
        self.assertTrue(self.challenge.is_consumed)

    def test_registration_rollback_does_not_leave_a_grant(self):
        create_registration_row(
            student_number="OTHER",
            college_email="other@akgec.ac.in",
        )
        challenge = create_challenge(
            purpose=EmailVerificationChallenge.Purpose.SIGNUP,
            email="other@akgec.ac.in",
            is_verified=True,
        )
        from .services.registration import (
            RegistrationServiceError,
            create_registration,
        )

        with self.assertRaises(RegistrationServiceError):
            create_registration(
                {
                    "full_name": "Test Participant",
                    "student_number": "AKG123",
                    "college_email": "other@akgec.ac.in",
                    "phone_number": "+911234567890",
                    "branch": "Computer Science",
                    "gender": "Not specified",
                    "residence": "day_scholar",
                    "verification_session_id": challenge.session_id,
                }
            )

        self.assertEqual(
            RegistrationAccessGrant.objects.filter(
                registration__college_email="other@akgec.ac.in",
            ).count(),
            0,
        )
        challenge.refresh_from_db()
        self.assertFalse(challenge.is_consumed)
