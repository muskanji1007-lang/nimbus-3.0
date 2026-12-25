from contextlib import redirect_stdout
from io import StringIO
import re
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.hashers import make_password
from django.contrib.admin.sites import AdminSite
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core import mail
from django.core.cache import cache
from django.db import close_old_connections
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import RequestFactory, TestCase, TransactionTestCase, override_settings
from django.utils import timezone as django_timezone
from rest_framework.test import APIClient

from apps.events.models import Event
from config.email import (
    CONSOLE_EMAIL_BACKEND,
    SMTP_EMAIL_BACKEND,
    validate_email_backend_configuration,
)

from .admin import RegistrationAdmin
from .email_validation import normalize_akgec_email
from .models import EmailVerificationChallenge, Registration
from .serializers import RegistrationCreateSerializer
from .services.confirmation_email import (
    PaymentVerificationUnavailable,
    deliver_confirmation_email,
    send_confirmation_email,
)
from .services.verification import (
    OTPServiceError,
    generate_otp,
    get_verified_email_challenge,
)


class RegistrationModelTests(TestCase):
    def setUp(self):
        self.event = Event.objects.create(name="Test event")

    def create_registration(self, **overrides):
        details = {
            "event": self.event,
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

    def test_registration_normalizes_email_and_has_unique_id(self):
        registration = self.create_registration(
            college_email="  PARTICIPANT@AKGEC.AC.IN "
        )

        self.assertEqual(registration.college_email, "participant@akgec.ac.in")
        self.assertIsNotNone(registration.registration_id)
        self.assertEqual(registration.status, Registration.Status.AWAITING_PAYMENT)
        self.assertEqual(registration.event, self.event)

    def test_email_is_unique_per_event_case_insensitively(self):
        self.create_registration()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_registration(
                    student_number="AKG999",
                    college_email="PARTICIPANT@AKGEC.AC.IN",
                )

    def test_student_number_is_unique_per_event(self):
        self.create_registration()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_registration(college_email="another@akgec.ac.in")

    def test_same_email_can_register_for_a_different_event(self):
        self.create_registration()
        another_event = Event.objects.create(name="Another event")

        second_registration = self.create_registration(
            event=another_event,
            student_number="AKG123",
        )

        self.assertEqual(second_registration.event, another_event)


class AKGECEmailValidationTests(TestCase):
    def test_valid_akgec_email_is_normalized(self):
        self.assertEqual(
            normalize_akgec_email(" Student01@AKGEC.AC.IN "),
            "student01@akgec.ac.in",
        )

    def test_gmail_and_other_domains_are_rejected(self):
        for email in (
            "student@gmail.com",
            "student@akgec.org",
            "student@akgec.ac.in.example.com",
        ):
            with self.subTest(email=email):
                with self.assertRaises(ValidationError):
                    normalize_akgec_email(email)

    def test_registration_serializer_rejects_invalid_format(self):
        serializer = RegistrationCreateSerializer(
            data={
                "full_name": "Test Participant",
                "student_number": "AKG123",
                "college_email": "student@gmail.com",
                "phone_number": "+911234567890",
                "branch": "Computer Science",
                "gender": "Not specified",
                "residence": "day_scholar",
                "verification_session_id": str(uuid4()),
            }
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("college_email", serializer.errors)


class EmailVerificationChallengeModelTests(TestCase):
    def setUp(self):
        self.event = Event.objects.create(name="Test event")

    def create_challenge(self, **overrides):
        details = {
            "event": self.event,
            "email": "participant@akgec.ac.in",
            "otp_hash": make_password("test otp"),
            "expires_at": datetime(2027, 1, 1, tzinfo=timezone.utc),
        }
        details.update(overrides)
        return EmailVerificationChallenge.objects.create(**details)

    def test_otp_is_stored_as_a_hash_and_can_be_checked(self):
        challenge = EmailVerificationChallenge(
            event=self.event,
            email="participant@akgec.ac.in",
            expires_at=datetime(2027, 1, 1, tzinfo=timezone.utc),
        )
        challenge.set_otp("123456")
        challenge.save()

        self.assertNotEqual(challenge.otp_hash, "123456")
        self.assertTrue(challenge.check_otp("123456"))
        self.assertFalse(challenge.check_otp("654321"))

    def test_plain_text_otp_cannot_be_saved_as_a_hash(self):
        challenge = EmailVerificationChallenge(
            event=self.event,
            email="participant@akgec.ac.in",
            otp_hash="123456",
            expires_at=datetime(2027, 1, 1, tzinfo=timezone.utc),
        )

        with self.assertRaises(ValueError):
            challenge.save()

    def test_email_is_normalized_and_session_id_is_unique(self):
        challenge = self.create_challenge(email=" PARTICIPANT@AKGEC.AC.IN ")

        self.assertEqual(challenge.email, "participant@akgec.ac.in")
        self.assertIsNotNone(challenge.session_id)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_challenge(session_id=challenge.session_id)

    def test_challenge_protects_its_event_from_deletion(self):
        self.create_challenge()

        with self.assertRaises(ProtectedError):
            self.event.delete()


class EmailBackendConfigurationTests(TestCase):
    def test_console_backend_is_allowed_in_development(self):
        validate_email_backend_configuration(
            debug=True,
            backend=CONSOLE_EMAIL_BACKEND,
            host="",
            username="",
            password="",
            use_tls=False,
            use_ssl=False,
        )

    def test_console_backend_is_rejected_in_production(self):
        with self.assertRaisesMessage(
            ImproperlyConfigured,
            "console email backend cannot be used",
        ):
            validate_email_backend_configuration(
                debug=False,
                backend=CONSOLE_EMAIL_BACKEND,
                host="",
                username="",
                password="",
                use_tls=False,
                use_ssl=False,
            )

    def test_production_smtp_requires_credentials_and_encryption(self):
        with self.assertRaisesMessage(
            ImproperlyConfigured,
            "Production SMTP requires",
        ):
            validate_email_backend_configuration(
                debug=False,
                backend=SMTP_EMAIL_BACKEND,
                host="smtp.example.edu",
                username="",
                password="",
                use_tls=False,
                use_ssl=False,
            )

        with self.assertRaisesMessage(
            ImproperlyConfigured,
            "must use TLS or SSL",
        ):
            validate_email_backend_configuration(
                debug=False,
                backend=SMTP_EMAIL_BACKEND,
                host="smtp.example.edu",
                username="smtp-user",
                password="smtp-password",
                use_tls=False,
                use_ssl=False,
            )

    def test_properly_configured_production_smtp_is_allowed(self):
        validate_email_backend_configuration(
            debug=False,
            backend=SMTP_EMAIL_BACKEND,
            host="smtp.example.edu",
            username="smtp-user",
            password="smtp-password",
            use_tls=True,
            use_ssl=False,
        )


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class EmailVerificationAPITests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.event = Event.objects.create(
            name="Test event",
            registration_status=Event.RegistrationStatus.OPEN,
        )
        self.request_url = (
            f"/api/events/{self.event.pk}/email-verifications/"
        )

    def request_challenge(self, email="participant@akgec.ac.in"):
        response = self.client.post(
            self.request_url,
            {"email": email},
            format="json",
        )
        self.assertEqual(response.status_code, 202)
        challenge = EmailVerificationChallenge.objects.get(
            session_id=response.data["verification_session_id"]
        )
        return response, challenge, self.code_from_email(mail.outbox[-1])

    @staticmethod
    def code_from_email(message):
        match = re.search(r"(?<!\d)([0-9]{6})(?!\d)", message.body)
        if match is None:
            raise AssertionError("The verification email did not contain a six-digit code.")
        return match.group(1)

    @staticmethod
    def verification_payload(challenge, otp):
        return {
            "verification_session_id": str(challenge.session_id),
            "otp": otp,
        }

    def test_otp_generation_uses_six_ascii_digits(self):
        for _ in range(10):
            self.assertRegex(generate_otp(), r"^[0-9]{6}$")

    def test_request_stores_hash_and_prepares_email_without_returning_otp(self):
        response, challenge, otp = self.request_challenge(
            email=" PARTICIPANT@AKGEC.AC.IN "
        )

        self.assertEqual(challenge.email, "participant@akgec.ac.in")
        self.assertNotEqual(challenge.otp_hash, otp)
        self.assertNotIn(otp, str(response.data))
        self.assertNotIn(challenge.otp_hash, str(response.data))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(otp, mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].to, ["participant@akgec.ac.in"])

    def test_console_backend_sends_email_to_development_output(self):
        with override_settings(
            EMAIL_BACKEND=CONSOLE_EMAIL_BACKEND,
        ), redirect_stdout(StringIO()) as console_output:
            response = self.client.post(
                self.request_url,
                {"email": "participant@akgec.ac.in"},
                format="json",
            )

        self.assertEqual(response.status_code, 202)
        self.assertNotIn("otp", response.data)
        self.assertRegex(console_output.getvalue(), r"(?<!\d)[0-9]{6}(?!\d)")

    def test_valid_otp_verifies_challenge(self):
        _, challenge, otp = self.request_challenge()

        response = self.client.post(
            "/api/email-verifications/verify/",
            self.verification_payload(challenge, otp),
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["verified"])
        challenge.refresh_from_db()
        self.assertTrue(challenge.is_verified)
        self.assertFalse(challenge.is_consumed)

    def test_incorrect_otp_increments_attempt_count(self):
        _, challenge, correct_otp = self.request_challenge()
        incorrect_otp = "000000" if correct_otp != "000000" else "000001"

        response = self.client.post(
            "/api/email-verifications/verify/",
            self.verification_payload(challenge, incorrect_otp),
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        challenge.refresh_from_db()
        self.assertEqual(challenge.attempt_count, 1)
        self.assertFalse(challenge.is_verified)

    def test_expired_otp_is_rejected(self):
        _, challenge, otp = self.request_challenge()
        EmailVerificationChallenge.objects.filter(pk=challenge.pk).update(
            expires_at=django_timezone.now() - timedelta(seconds=1)
        )

        response = self.client.post(
            "/api/email-verifications/verify/",
            self.verification_payload(challenge, otp),
            format="json",
        )

        self.assertEqual(response.status_code, 410)

    def test_maximum_incorrect_attempts_lock_the_challenge(self):
        _, challenge, correct_otp = self.request_challenge()
        incorrect_otp = "000000" if correct_otp != "000000" else "000001"

        for _ in range(4):
            response = self.client.post(
                "/api/email-verifications/verify/",
                self.verification_payload(challenge, incorrect_otp),
                format="json",
            )
            self.assertEqual(response.status_code, 400)

        response = self.client.post(
            "/api/email-verifications/verify/",
            self.verification_payload(challenge, incorrect_otp),
            format="json",
        )
        self.assertEqual(response.status_code, 429)

        challenge.refresh_from_db()
        self.assertEqual(challenge.attempt_count, 5)
        response = self.client.post(
            "/api/email-verifications/verify/",
            self.verification_payload(challenge, correct_otp),
            format="json",
        )
        self.assertEqual(response.status_code, 429)

    def test_resend_cooldown_is_enforced(self):
        _, challenge, _ = self.request_challenge()

        response = self.client.post(
            "/api/email-verifications/resend/",
            {"verification_session_id": str(challenge.session_id)},
            format="json",
        )

        self.assertEqual(response.status_code, 429)
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(OTP_RESEND_COOLDOWN_SECONDS=0)
    @patch(
        "apps.registrations.services.verification.generate_otp",
        side_effect=["123456", "654321"],
    )
    def test_resend_invalidates_previous_code(self, _generate_otp_mock):
        _, challenge, previous_otp = self.request_challenge()
        response = self.client.post(
            "/api/email-verifications/resend/",
            {"verification_session_id": str(challenge.session_id)},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 2)
        replacement_otp = self.code_from_email(mail.outbox[-1])
        self.assertEqual(replacement_otp, "654321")
        self.assertNotEqual(previous_otp, replacement_otp)

        old_code_response = self.client.post(
            "/api/email-verifications/verify/",
            self.verification_payload(challenge, "123456"),
            format="json",
        )
        self.assertEqual(old_code_response.status_code, 400)

        new_code_response = self.client.post(
            "/api/email-verifications/verify/",
            self.verification_payload(challenge, replacement_otp),
            format="json",
        )
        self.assertEqual(new_code_response.status_code, 200)

    def test_consumed_challenge_cannot_be_reused_or_resent(self):
        _, challenge, otp = self.request_challenge()
        challenge.is_verified = True
        challenge.is_consumed = True
        challenge.consumed_at = django_timezone.now()
        challenge.save(
            update_fields=("is_verified", "is_consumed", "consumed_at")
        )

        verify_response = self.client.post(
            "/api/email-verifications/verify/",
            self.verification_payload(challenge, otp),
            format="json",
        )
        resend_response = self.client.post(
            "/api/email-verifications/resend/",
            {"verification_session_id": str(challenge.session_id)},
            format="json",
        )

        self.assertEqual(verify_response.status_code, 409)
        self.assertEqual(resend_response.status_code, 409)

    def test_unknown_event_is_rejected(self):
        response = self.client.post(
            "/api/events/999999/email-verifications/",
            {"email": "participant@akgec.ac.in"},
            format="json",
        )

        self.assertEqual(response.status_code, 404)

    def test_otp_request_rejects_non_akgec_domains(self):
        for email in (
            "student@gmail.com",
            "student@akgec.org",
            "student@akgec.ac.in.example.com",
        ):
            with self.subTest(email=email):
                response = self.client.post(
                    self.request_url,
                    {"email": email},
                    format="json",
                )
                self.assertEqual(response.status_code, 400)

        self.assertEqual(len(mail.outbox), 0)

    def test_closed_registration_rejects_otp_requests(self):
        self.event.registration_status = Event.RegistrationStatus.CLOSED
        self.event.save(update_fields=("registration_status",))

        response = self.client.post(
            self.request_url,
            {"email": "participant@akgec.ac.in"},
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(len(mail.outbox), 0)

    def test_unverified_session_cannot_authorize_registration(self):
        _, challenge, otp = self.request_challenge()

        with self.assertRaises(OTPServiceError):
            get_verified_email_challenge(
                self.event.pk,
                challenge.email,
                challenge.session_id,
            )

        self.client.post(
            "/api/email-verifications/verify/",
            self.verification_payload(challenge, otp),
            format="json",
        )
        verified_challenge = get_verified_email_challenge(
            self.event.pk,
            challenge.email,
            challenge.session_id,
        )

        self.assertEqual(verified_challenge.pk, challenge.pk)
        with self.assertRaises(OTPServiceError):
            get_verified_email_challenge(
                self.event.pk,
                "another@akgec.ac.in",
                challenge.session_id,
            )

    def test_request_endpoint_is_rate_limited(self):
        for request_number in range(5):
            response = self.client.post(
                self.request_url,
                {"email": f"participant{request_number}@akgec.ac.in"},
                format="json",
            )
            self.assertEqual(response.status_code, 202)

        throttled_response = self.client.post(
            self.request_url,
            {"email": "sixth@akgec.ac.in"},
            format="json",
        )

        self.assertEqual(throttled_response.status_code, 429)

    def test_verify_endpoint_is_rate_limited(self):
        payload = {
            "verification_session_id": str(uuid4()),
            "otp": "000000",
        }

        for _ in range(10):
            response = self.client.post(
                "/api/email-verifications/verify/",
                payload,
                format="json",
            )
            self.assertEqual(response.status_code, 404)

        throttled_response = self.client.post(
            "/api/email-verifications/verify/",
            payload,
            format="json",
        )
        self.assertEqual(throttled_response.status_code, 429)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class RegistrationAPITests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.event = Event.objects.create(
            name="Configurable Test Event",
            description="Event description",
            registration_status=Event.RegistrationStatus.OPEN,
            additional_information={"venue": "Configured venue"},
        )
        self.url = f"/api/events/{self.event.pk}/registrations/"

    def create_verified_challenge(self, email="participant@akgec.ac.in", **overrides):
        challenge = EmailVerificationChallenge(
            event=overrides.pop("event", self.event),
            email=email,
            expires_at=overrides.pop(
                "expires_at",
                django_timezone.now() + timedelta(minutes=5),
            ),
            is_verified=overrides.pop("is_verified", True),
            is_consumed=overrides.pop("is_consumed", False),
            consumed_at=overrides.pop("consumed_at", None),
            **overrides,
        )
        challenge.set_otp("123456")
        challenge.save()
        return challenge

    def registration_payload(self, challenge, **overrides):
        payload = {
            "full_name": "Test Participant",
            "student_number": "AKG123",
            "college_email": challenge.email,
            "phone_number": "+911234567890",
            "branch": "Computer Science",
            "gender": "Not specified",
            "residence": "day_scholar",
            "verification_session_id": str(challenge.session_id),
        }
        payload.update(overrides)
        return payload

    def test_successful_registration_consumes_session_without_confirmation_email(self):
        challenge = self.create_verified_challenge()

        response = self.client.post(
            self.url,
            self.registration_payload(
                challenge,
                college_email=" PARTICIPANT@AKGEC.AC.IN ",
            ),
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        registration = Registration.objects.get()
        challenge.refresh_from_db()
        self.assertEqual(registration.college_email, "participant@akgec.ac.in")
        self.assertEqual(
            registration.status,
            Registration.Status.AWAITING_PAYMENT,
        )
        self.assertEqual(str(registration.registration_id), response.data["registration_id"])
        self.assertEqual(
            response.data["status"],
            Registration.Status.AWAITING_PAYMENT,
        )
        self.assertTrue(challenge.is_consumed)
        self.assertIsNotNone(challenge.consumed_at)
        self.assertEqual(
            response.data["confirmation_email_status"],
            Registration.ConfirmationEmailStatus.PENDING,
        )
        self.assertEqual(len(mail.outbox), 0)

    def test_admin_cannot_edit_registration_status(self):
        admin_instance = RegistrationAdmin(Registration, AdminSite())
        request = RequestFactory().get("/admin/")

        self.assertIn("status", admin_instance.get_readonly_fields(request))
        self.assertNotIn("status", admin_instance.get_form(request).base_fields)

    def test_missing_and_invalid_registration_fields_are_rejected(self):
        challenge = self.create_verified_challenge()

        missing_response = self.client.post(
            self.url,
            {"verification_session_id": str(challenge.session_id)},
            format="json",
        )
        invalid_response = self.client.post(
            self.url,
            self.registration_payload(challenge, residence="Team"),
            format="json",
        )

        self.assertEqual(missing_response.status_code, 400)
        self.assertIn("full_name", missing_response.data)
        self.assertEqual(invalid_response.status_code, 400)
        self.assertIn("residence", invalid_response.data)
        self.assertEqual(Registration.objects.count(), 0)
        challenge.refresh_from_db()
        self.assertFalse(challenge.is_consumed)

    def test_missing_invalid_unverified_and_consumed_sessions_are_rejected(self):
        missing_response = self.client.post(
            self.url,
            self.registration_payload(
                self.create_verified_challenge(),
                verification_session_id=str(uuid4()),
            ),
            format="json",
        )
        self.assertEqual(missing_response.status_code, 403)

        unverified = self.create_verified_challenge(
            email="unverified@akgec.ac.in",
            is_verified=False,
        )
        unverified_response = self.client.post(
            self.url,
            self.registration_payload(unverified),
            format="json",
        )
        self.assertEqual(unverified_response.status_code, 403)

        consumed = self.create_verified_challenge(
            email="consumed@akgec.ac.in",
            is_consumed=True,
            consumed_at=django_timezone.now(),
        )
        consumed_response = self.client.post(
            self.url,
            self.registration_payload(consumed),
            format="json",
        )
        self.assertEqual(consumed_response.status_code, 409)
        self.assertEqual(Registration.objects.count(), 0)

    def test_expired_verified_session_is_rejected(self):
        challenge = self.create_verified_challenge(
            expires_at=django_timezone.now() - timedelta(seconds=1),
        )

        response = self.client.post(
            self.url,
            self.registration_payload(challenge),
            format="json",
        )

        self.assertEqual(response.status_code, 410)
        self.assertEqual(Registration.objects.count(), 0)

    def test_session_must_match_event_and_email(self):
        challenge = self.create_verified_challenge()
        other_event = Event.objects.create(
            name="Other event",
            registration_status=Event.RegistrationStatus.OPEN,
        )

        wrong_email_response = self.client.post(
            self.url,
            self.registration_payload(
                challenge,
                college_email="other@akgec.ac.in",
            ),
            format="json",
        )
        other_event_response = self.client.post(
            f"/api/events/{other_event.pk}/registrations/",
            self.registration_payload(challenge),
            format="json",
        )

        self.assertEqual(wrong_email_response.status_code, 403)
        self.assertEqual(other_event_response.status_code, 403)
        self.assertEqual(Registration.objects.count(), 0)

    def test_duplicate_email_and_student_number_are_rejected_by_database_constraints(self):
        first_challenge = self.create_verified_challenge()
        first_response = self.client.post(
            self.url,
            self.registration_payload(first_challenge),
            format="json",
        )
        self.assertEqual(first_response.status_code, 201)

        duplicate_email_challenge = self.create_verified_challenge()
        duplicate_email_response = self.client.post(
            self.url,
            self.registration_payload(
                duplicate_email_challenge,
                student_number="AKG999",
                college_email="PARTICIPANT@akgec.ac.in",
            ),
            format="json",
        )
        self.assertEqual(duplicate_email_response.status_code, 409)

        duplicate_student_challenge = self.create_verified_challenge(
            email="another@akgec.ac.in",
        )
        duplicate_student_response = self.client.post(
            self.url,
            self.registration_payload(
                duplicate_student_challenge,
                college_email=duplicate_student_challenge.email,
            ),
            format="json",
        )
        self.assertEqual(duplicate_student_response.status_code, 409)
        self.assertEqual(Registration.objects.count(), 1)
        duplicate_student_challenge.refresh_from_db()
        self.assertFalse(duplicate_student_challenge.is_consumed)

    def test_closed_registration_rejects_submission(self):
        challenge = self.create_verified_challenge()
        self.event.registration_status = Event.RegistrationStatus.CLOSED
        self.event.save(update_fields=("registration_status",))

        response = self.client.post(
            self.url,
            self.registration_payload(challenge),
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(Registration.objects.count(), 0)

    @patch("apps.registrations.services.confirmation_email.send_confirmation_email")
    def test_unpaid_registration_cannot_send_confirmation_email(self, send_email):
        challenge = self.create_verified_challenge()

        response = self.client.post(
            self.url,
            self.registration_payload(challenge),
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        registration = Registration.objects.get()
        with self.assertRaisesRegex(
            PaymentVerificationUnavailable,
            "Payment verification has not been implemented",
        ):
            deliver_confirmation_email(registration.pk)
        challenge.refresh_from_db()
        registration.refresh_from_db()
        self.assertEqual(
            registration.confirmation_email_status,
            Registration.ConfirmationEmailStatus.PENDING,
        )
        self.assertEqual(registration.confirmation_email_attempts, 0)
        send_email.assert_not_called()
        self.assertTrue(challenge.is_consumed)

    def test_confirmed_status_alone_cannot_send_confirmation_email(self):
        challenge = self.create_verified_challenge()
        self.client.post(
            self.url,
            self.registration_payload(challenge),
            format="json",
        )
        registration = Registration.objects.get()
        registration.status = Registration.Status.CONFIRMED
        registration.save(update_fields=("status",))

        with self.assertRaisesRegex(
            PaymentVerificationUnavailable,
            "Payment verification has not been implemented",
        ):
            send_confirmation_email(registration)
        with self.assertRaises(PaymentVerificationUnavailable):
            deliver_confirmation_email(registration.pk)

        registration.refresh_from_db()
        self.assertEqual(registration.confirmation_email_attempts, 0)
        self.assertEqual(
            registration.confirmation_email_status,
            Registration.ConfirmationEmailStatus.PENDING,
        )
        self.assertEqual(len(mail.outbox), 0)

    @patch(
        "apps.registrations.services.confirmation_email.send_confirmation_email",
    )
    def test_admin_retry_refuses_confirmed_registration_without_payment_verification(
        self,
        send_email,
    ):
        challenge = self.create_verified_challenge()
        response = self.client.post(
            self.url,
            self.registration_payload(challenge),
            format="json",
        )
        registration = Registration.objects.get()
        registration.status = Registration.Status.CONFIRMED
        registration.confirmation_email_status = (
            Registration.ConfirmationEmailStatus.FAILED
        )
        registration.save(
            update_fields=("status", "confirmation_email_status")
        )
        admin_instance = RegistrationAdmin(Registration, AdminSite())
        request = RequestFactory().post("/admin/")
        with patch.object(admin_instance, "message_user") as message_user:
            admin_instance.retry_confirmation_emails(
                request,
                Registration.objects.filter(pk=registration.pk),
            )

        registration.refresh_from_db()
        self.assertEqual(Registration.objects.count(), 1)
        self.assertEqual(
            registration.confirmation_email_status,
            Registration.ConfirmationEmailStatus.FAILED,
        )
        self.assertEqual(registration.confirmation_email_attempts, 0)
        send_email.assert_not_called()
        self.assertIn(
            "Payment verification has not been implemented",
            message_user.call_args.args[1],
        )
        self.assertEqual(response.status_code, 201)

    def test_admin_retry_refuses_unpaid_registration(self):
        challenge = self.create_verified_challenge()
        response = self.client.post(
            self.url,
            self.registration_payload(challenge),
            format="json",
        )
        registration = Registration.objects.get()
        registration.confirmation_email_status = (
            Registration.ConfirmationEmailStatus.FAILED
        )
        registration.save(update_fields=("confirmation_email_status",))

        admin_instance = RegistrationAdmin(Registration, AdminSite())
        request = RequestFactory().post("/admin/")
        with patch.object(admin_instance, "message_user") as message_user:
            admin_instance.retry_confirmation_emails(
                request,
                Registration.objects.filter(pk=registration.pk),
            )

        registration.refresh_from_db()
        self.assertEqual(registration.confirmation_email_attempts, 0)
        self.assertEqual(registration.status, Registration.Status.AWAITING_PAYMENT)
        self.assertEqual(
            registration.confirmation_email_status,
            Registration.ConfirmationEmailStatus.FAILED,
        )
        self.assertIn(
            "Payment verification has not been implemented",
            message_user.call_args.args[1],
        )
        self.assertEqual(response.status_code, 201)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class ConcurrentRegistrationAPITests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        cache.clear()
        self.event = Event.objects.create(
            name="Concurrent Test Event",
            registration_status=Event.RegistrationStatus.OPEN,
        )
        self.challenge = EmailVerificationChallenge(
            event=self.event,
            email="participant@akgec.ac.in",
            expires_at=django_timezone.now() + timedelta(minutes=5),
            is_verified=True,
        )
        self.challenge.set_otp("123456")
        self.challenge.save()

    def test_concurrent_submissions_cannot_reuse_one_verified_session(self):
        barrier = Barrier(2)
        payload = {
            "full_name": "Test Participant",
            "student_number": "AKG123",
            "college_email": self.challenge.email,
            "phone_number": "+911234567890",
            "branch": "Computer Science",
            "gender": "Not specified",
            "residence": "day_scholar",
            "verification_session_id": str(self.challenge.session_id),
        }
        url = f"/api/events/{self.event.pk}/registrations/"

        def submit_registration():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return APIClient().post(url, payload, format="json").status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(lambda _: submit_registration(), range(2)))

        self.assertCountEqual(responses, [201, 409])
        self.assertEqual(Registration.objects.count(), 1)
        self.challenge.refresh_from_db()
        self.assertTrue(self.challenge.is_consumed)
