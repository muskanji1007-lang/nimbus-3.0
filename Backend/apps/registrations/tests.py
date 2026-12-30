import json
import re
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from anymail.exceptions import AnymailAPIError
from django.contrib.auth.hashers import make_password
from django.contrib.admin.sites import AdminSite
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core import mail
from django.core.cache import cache
from django.db import OperationalError, close_old_connections
from django.db import IntegrityError, transaction
from django.test import RequestFactory, TestCase, TransactionTestCase, override_settings
from django.utils import timezone as django_timezone
from requests.exceptions import ConnectionError as RequestConnectionError
from rest_framework.test import APIClient

from config.email import (
    BREVO_EMAIL_BACKEND,
    CONSOLE_EMAIL_BACKEND,
    SMTP_EMAIL_BACKEND,
    validate_email_backend_configuration,
)

from .admin import RegistrationAdmin, RegistrationAvailabilityAdmin
from .email_validation import normalize_akgec_email
from .models import (
    EmailVerificationChallenge,
    Registration,
    RegistrationAvailability,
)
from .serializers import RegistrationCreateSerializer
from .services.confirmation_email import (
    ConfirmationEmailError,
    ConfirmationEmailIneligibleError,
    deliver_confirmation_email,
    send_confirmation_email,
)
from .services.availability import is_registration_open
from .services.verification import (
    OTPServiceError,
    generate_otp,
    get_verified_email_challenge,
)


def enable_registration():
    now = django_timezone.now()
    availability, _ = RegistrationAvailability.objects.get_or_create(pk=1)
    availability.is_registration_enabled = True
    availability.opens_at = now - timedelta(hours=1)
    availability.closes_at = now + timedelta(hours=1)
    availability.save()
    return availability


class RegistrationModelTests(TestCase):
    def create_registration(self, **overrides):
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

    def test_registration_normalizes_email_and_has_unique_id(self):
        registration = self.create_registration(
            college_email="  PARTICIPANT@AKGEC.AC.IN "
        )

        self.assertEqual(registration.college_email, "participant@akgec.ac.in")
        self.assertIsNotNone(registration.registration_id)
        self.assertEqual(registration.status, Registration.Status.AWAITING_PAYMENT)

    def test_email_is_globally_unique_case_insensitively(self):
        self.create_registration()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_registration(
                    student_number="AKG999",
                    college_email="PARTICIPANT@AKGEC.AC.IN",
                )

    def test_student_number_is_globally_unique(self):
        self.create_registration()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_registration(college_email="another@akgec.ac.in")

    def test_student_number_uniqueness_preserves_case_sensitive_comparison(self):
        self.create_registration()

        lower_case_registration = self.create_registration(
            student_number="akg123",
            college_email="another@akgec.ac.in",
        )

        self.assertEqual(lower_case_registration.student_number, "akg123")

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
    def create_challenge(self, **overrides):
        details = {
            "email": "participant@akgec.ac.in",
            "otp_hash": make_password("test otp"),
            "expires_at": datetime(2027, 1, 1, tzinfo=timezone.utc),
        }
        details.update(overrides)
        return EmailVerificationChallenge.objects.create(**details)

    def test_otp_is_stored_as_a_hash_and_can_be_checked(self):
        challenge = EmailVerificationChallenge(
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

class RegistrationAvailabilityTests(TestCase):
    def setUp(self):
        self.availability, _ = RegistrationAvailability.objects.get_or_create(
            pk=1,
        )

    def test_availability_defaults_to_closed(self):
        self.assertFalse(self.availability.is_registration_enabled)
        self.assertIsNone(self.availability.opens_at)
        self.assertIsNone(self.availability.closes_at)

    def test_enabled_availability_requires_both_dates(self):
        self.availability.is_registration_enabled = True

        with self.assertRaises(ValidationError):
            self.availability.full_clean()

    def test_closing_date_must_follow_opening_date(self):
        now = django_timezone.now()
        self.availability.opens_at = now
        self.availability.closes_at = now

        with self.assertRaises(ValidationError):
            self.availability.full_clean()

    def test_availability_is_inclusive_and_invalid_configuration_fails_closed(self):
        now = django_timezone.now()
        self.availability.is_registration_enabled = True
        self.availability.opens_at = now
        self.availability.closes_at = now + timedelta(minutes=1)

        self.assertTrue(is_registration_open(self.availability, now))
        self.assertFalse(
            is_registration_open(
                self.availability,
                self.availability.opens_at - timedelta(seconds=1),
            )
        )
        self.assertTrue(
            is_registration_open(
                self.availability,
                self.availability.closes_at,
            )
        )
        self.assertFalse(
            is_registration_open(
                self.availability,
                self.availability.closes_at + timedelta(seconds=1),
            )
        )

        self.availability.closes_at = self.availability.opens_at
        self.assertFalse(is_registration_open(self.availability, now))

    def test_admin_manages_one_configuration_without_delete(self):
        admin_instance = RegistrationAvailabilityAdmin(
            RegistrationAvailability,
            AdminSite(),
        )
        request = RequestFactory().get("/admin/")

        self.assertFalse(admin_instance.has_add_permission(request))
        self.assertFalse(admin_instance.has_delete_permission(request))
        self.assertEqual(
            set(admin_instance.get_fields(request)),
            {"is_registration_enabled", "opens_at", "closes_at"},
        )


class EmailBackendConfigurationTests(TestCase):
    @staticmethod
    def validate_brevo_configuration(api_key, sender):
        validate_email_backend_configuration(
            debug=False,
            backend=BREVO_EMAIL_BACKEND,
            host="",
            username="",
            password="",
            use_tls=False,
            use_ssl=False,
            brevo_api_key=api_key,
            default_from_email=sender,
        )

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

    def test_production_brevo_requires_api_key_and_sender(self):
        with self.assertRaisesMessage(
            ImproperlyConfigured,
            "Production Brevo requires: BREVO_API_KEY, DEFAULT_FROM_EMAIL",
        ):
            self.validate_brevo_configuration("", "")

    def test_production_brevo_rejects_local_sender(self):
        with self.assertRaisesMessage(
            ImproperlyConfigured,
            "valid, non-local DEFAULT_FROM_EMAIL",
        ):
            self.validate_brevo_configuration(
                "test-api-key",
                "webmaster@localhost",
            )

    def test_valid_production_brevo_configuration_is_allowed(self):
        self.validate_brevo_configuration(
            "test-api-key",
            "NIMBUS <nimbus@example.test>",
        )

    def test_unknown_production_email_backend_is_rejected(self):
        with self.assertRaisesMessage(
            ImproperlyConfigured,
            "Unsupported production email backend",
        ):
            validate_email_backend_configuration(
                debug=False,
                backend="unknown.email.Backend",
                host="",
                username="",
                password="",
                use_tls=False,
                use_ssl=False,
            )


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class EmailVerificationAPITests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        enable_registration()
        self.request_url = "/api/email-verifications/"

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
        self.assertIn("Hello Participant,", mail.outbox[0].body)
        self.assertIn("NIMBUS 3.0", mail.outbox[0].body)
        self.assertIn("valid for 5 minutes", mail.outbox[0].body)
        self.assertEqual(len(mail.outbox[0].alternatives), 1)
        html_body, content_type = mail.outbox[0].alternatives[0]
        self.assertEqual(content_type, "text/html")
        self.assertIn("Hello Participant,", html_body)
        self.assertIn("YOUR VERIFICATION CODE", html_body)
        self.assertIn(otp, html_body)
        self.assertIn("valid for 5 minutes", html_body)
        self.assertEqual(mail.outbox[0].to, ["participant@akgec.ac.in"])

    @patch(
        "apps.registrations.services.email.EmailMultiAlternatives.send",
        return_value=1,
    )
    def test_accepted_email_submission_returns_202(self, send_email):
        response = self.client.post(
            self.request_url,
            {"email": "participant@akgec.ac.in"},
            format="json",
        )

        self.assertEqual(response.status_code, 202)
        self.assertIn("accepted for delivery", response.data["detail"])
        self.assertNotIn("otp", response.data)
        send_email.assert_called_once()

    def test_request_logs_share_correlation_id_without_sensitive_values(self):
        request_id = str(uuid4())
        email = "sentinel.student@akgec.ac.in"
        otp = "654321"

        with self.assertLogs("apps.registrations", level="INFO") as captured:
            with patch(
                "apps.registrations.services.verification.generate_otp",
                return_value=otp,
            ):
                response = self.client.post(
                    self.request_url,
                    {"email": email},
                    format="json",
                    HTTP_X_REQUEST_ID=request_id,
                )

        self.assertEqual(response.status_code, 202)
        self.assertFalse(response.has_header("X-Request-ID"))
        challenge = EmailVerificationChallenge.objects.get(
            session_id=response.data["verification_session_id"]
        )
        output = "\n".join(captured.output)
        events = [json.loads(record.getMessage()) for record in captured.records]

        self.assertIn('"request_id":"' + request_id + '"', output)
        self.assertTrue(
            any(event["event"] == "otp.validation_completed" for event in events)
        )
        self.assertTrue(
            any(
                event["event"] == "otp.database_operations_completed"
                and event["operation"] == "otp.request"
                for event in events
            )
        )
        self.assertTrue(
            any(
                event["event"] == "otp.email_send_completed"
                and event["outcome"] == "accepted"
                for event in events
            )
        )
        self.assertTrue(
            all(event["request_id"] == request_id for event in events)
        )
        for sensitive_value in (
            email,
            otp,
            challenge.otp_hash,
            str(challenge.session_id),
            "sentinel-api-key",
            "sentinel-database-url",
            "sentinel-access-token",
        ):
            self.assertNotIn(sensitive_value, output)

    def test_database_failure_logs_safe_category_and_preserves_server_error(self):
        request_id = str(uuid4())
        self.client.raise_request_exception = False

        with self.assertLogs("apps.registrations", level="ERROR") as captured:
            with patch(
                "apps.registrations.services.verification.lock_registration_availability",
                side_effect=OperationalError("sentinel-database-url"),
            ):
                response = self.client.post(
                    self.request_url,
                    {"email": "sentinel.student@akgec.ac.in"},
                    format="json",
                    HTTP_X_REQUEST_ID=request_id,
                )

        self.assertEqual(response.status_code, 500)
        output = "\n".join(captured.output)
        events = [json.loads(record.getMessage()) for record in captured.records]
        self.assertTrue(
            any(
                event["event"] == "otp.database_failed"
                and event["error_category"] == "database_error"
                and event["request_id"] == request_id
                and isinstance(event["request_elapsed_ms"], int)
                for event in events
            )
        )
        self.assertNotIn("sentinel-database-url", output)
        self.assertNotIn("sentinel.student@akgec.ac.in", output)

    @patch(
        "apps.registrations.services.email.EmailMultiAlternatives.send",
        side_effect=AnymailAPIError("sensitive provider response"),
    )
    def test_provider_rejection_returns_generic_503(self, send_email):
        request_id = str(uuid4())
        with patch(
            "apps.registrations.services.verification.generate_otp",
            return_value="012345",
        ):
            with self.assertLogs(
                "apps.registrations",
                level="INFO",
            ) as captured:
                response = self.client.post(
                    self.request_url,
                    {"email": "participant@akgec.ac.in"},
                    format="json",
                    HTTP_X_REQUEST_ID=request_id,
                )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.data,
            {
                "detail": (
                    "Verification email could not be sent. "
                    "Please try again later."
                )
            },
        )
        self.assertNotIn(
            "sensitive provider response",
            response.content.decode(),
        )
        self.assertNotIn("012345", response.content.decode())
        self.assertEqual(EmailVerificationChallenge.objects.count(), 0)
        send_email.assert_called_once()
        output = "\n".join(captured.output)
        events = [json.loads(record.getMessage()) for record in captured.records]
        self.assertTrue(
            any(
                event["event"] == "otp.email_send_failed"
                and event["error_category"] == "provider_error"
                and event["request_id"] == request_id
                for event in events
            )
        )
        self.assertNotIn("sensitive provider response", output)
        self.assertNotIn("participant@akgec.ac.in", output)
        self.assertNotIn("012345", output)

    @patch(
        "apps.registrations.services.email.EmailMultiAlternatives.send",
        side_effect=RequestConnectionError("sensitive transport details"),
    )
    def test_transport_failure_returns_generic_503(self, send_email):
        response = self.client.post(
            self.request_url,
            {"email": "participant@akgec.ac.in"},
            format="json",
        )

        self.assertEqual(response.status_code, 503)
        self.assertNotIn(
            "sensitive transport details",
            response.content.decode(),
        )
        self.assertEqual(EmailVerificationChallenge.objects.count(), 0)
        send_email.assert_called_once()

    @patch(
        "apps.registrations.services.email.EmailMultiAlternatives.send",
        side_effect=RuntimeError("sensitive provider response and credential"),
    )
    def test_unexpected_email_failure_logs_safe_details_and_suppresses_traceback(
        self,
        send_email,
    ):
        self.client.raise_request_exception = False
        request_id = str(uuid4())
        sensitive_detail = "sensitive provider response and credential"

        with patch(
            "apps.registrations.services.verification.generate_otp",
            return_value="654321",
        ), self.assertLogs(
            "apps.registrations",
            level="ERROR",
        ) as app_logs, self.assertLogs(
            "django.request",
            level="ERROR",
        ) as request_logs:
            response = self.client.post(
                self.request_url,
                {"email": "sentinel.student@akgec.ac.in"},
                format="json",
                HTTP_X_REQUEST_ID=request_id,
            )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(EmailVerificationChallenge.objects.count(), 0)
        self.assertNotIn(sensitive_detail, response.content.decode())
        self.assertNotIn("654321", response.content.decode())
        app_output = "\n".join(app_logs.output)
        self.assertIn('"error_category":"unexpected_send_error"', app_output)
        self.assertIn('"request_id":"' + request_id + '"', app_output)
        self.assertRegex(app_output, r'"elapsed_ms":\d+')
        for output in (app_output, "\n".join(request_logs.output)):
            self.assertNotIn(sensitive_detail, output)
            self.assertNotIn("sentinel.student@akgec.ac.in", output)
            self.assertNotIn("654321", output)
        send_email.assert_called_once()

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

    def test_missing_availability_configuration_fails_closed(self):
        RegistrationAvailability.objects.filter(pk=1).delete()

        response = self.client.post(
            self.request_url,
            {"email": "participant@akgec.ac.in"},
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(len(mail.outbox), 0)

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

    def test_disabled_registration_rejects_otp_requests(self):
        availability = RegistrationAvailability.objects.get(pk=1)
        availability.is_registration_enabled = False
        availability.save()

        response = self.client.post(
            self.request_url,
            {"email": "participant@akgec.ac.in"},
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(len(mail.outbox), 0)

    def test_otp_request_is_rejected_before_opening_time(self):
        availability = RegistrationAvailability.objects.get(pk=1)
        now = django_timezone.now()
        availability.opens_at = now + timedelta(minutes=1)
        availability.closes_at = now + timedelta(hours=1)
        availability.save()

        response = self.client.post(
            self.request_url,
            {"email": "participant@akgec.ac.in"},
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(len(mail.outbox), 0)

    def test_otp_request_is_rejected_after_closing_time(self):
        availability = RegistrationAvailability.objects.get(pk=1)
        now = django_timezone.now()
        availability.opens_at = now - timedelta(hours=1)
        availability.closes_at = now - timedelta(minutes=1)
        availability.save()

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
                challenge.email,
                challenge.session_id,
            )

        self.client.post(
            "/api/email-verifications/verify/",
            self.verification_payload(challenge, otp),
            format="json",
        )
        verified_challenge = get_verified_email_challenge(
            challenge.email,
            challenge.session_id,
        )

        self.assertEqual(verified_challenge.pk, challenge.pk)
        with self.assertRaises(OTPServiceError):
            get_verified_email_challenge(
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
    REGISTRATION_ACCESS_SERVER_TOKEN="test-server-secret",
)
class RegistrationAPITests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.client.credentials(
            HTTP_X_REGISTRATION_ACCESS_TOKEN="test-server-secret"
        )
        enable_registration()
        self.url = "/api/registrations/"

    def create_verified_challenge(self, email="participant@akgec.ac.in", **overrides):
        challenge = EmailVerificationChallenge(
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

    def test_registration_logs_safe_diagnostics_with_request_correlation(self):
        challenge = self.create_verified_challenge(
            email="sentinel.student@akgec.ac.in",
        )
        request_id = str(uuid4())
        payload = self.registration_payload(
            challenge,
            full_name="Sentinel Personal Name",
            student_number="SENTINEL123",
            phone_number="+919876543210",
        )

        with self.assertLogs("apps.registrations", level="INFO") as captured:
            response = self.client.post(
                self.url,
                payload,
                format="json",
                HTTP_X_REQUEST_ID=request_id,
            )

        self.assertEqual(response.status_code, 201)
        events = [json.loads(record.getMessage()) for record in captured.records]
        self.assertTrue(
            any(event["event"] == "registration.request_received" for event in events)
        )
        self.assertTrue(
            any(
                event["event"] == "registration.validation_completed"
                and event["outcome"] == "valid"
                for event in events
            )
        )
        self.assertTrue(
            any(
                event["event"] == "registration.service_completed"
                and event["outcome"] == "created"
                and event["http_status"] == 201
                and isinstance(event["elapsed_ms"], int)
                for event in events
            )
        )
        self.assertTrue(
            any(
                event["event"] == "registration.request_completed"
                and event["http_status"] == 201
                for event in events
            )
        )
        self.assertTrue(all(event["request_id"] == request_id for event in events))
        output = "\n".join(captured.output)
        for sensitive_value in (
            "Sentinel Personal Name",
            "SENTINEL123",
            "sentinel.student@akgec.ac.in",
            "+919876543210",
            str(challenge.session_id),
            challenge.otp_hash,
        ):
            self.assertNotIn(sensitive_value, output)

    def test_registration_generates_request_id_and_logs_invalid_validation_safely(self):
        payload = {
            "full_name": "Sentinel Personal Name",
            "student_number": "SENTINEL123",
            "college_email": "sentinel.student@akgec.ac.in",
            "phone_number": "+919876543210",
            "branch": "Computer Science",
            "gender": "Not specified",
            "residence": "invalid-sentinel-residence",
            "verification_session_id": str(uuid4()),
        }

        with self.assertLogs("apps.registrations", level="INFO") as captured:
            response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, 400)
        events = [json.loads(record.getMessage()) for record in captured.records]
        request_ids = {event["request_id"] for event in events}
        self.assertEqual(len(request_ids), 1)
        request_id = request_ids.pop()
        self.assertRegex(
            request_id,
            r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
        )
        self.assertTrue(
            any(
                event["event"] == "registration.validation_completed"
                and event["outcome"] == "invalid"
                for event in events
            )
        )
        self.assertTrue(
            any(
                event["event"] == "registration.request_completed"
                and event["http_status"] == 400
                for event in events
            )
        )
        output = "\n".join(captured.output)
        for sensitive_value in (
            "Sentinel Personal Name",
            "SENTINEL123",
            "sentinel.student@akgec.ac.in",
            "+919876543210",
            "invalid-sentinel-residence",
            payload["verification_session_id"],
        ):
            self.assertNotIn(sensitive_value, output)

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

    def test_session_must_match_email(self):
        challenge = self.create_verified_challenge()

        wrong_email_response = self.client.post(
            self.url,
            self.registration_payload(
                challenge,
                college_email="other@akgec.ac.in",
            ),
            format="json",
        )

        self.assertEqual(wrong_email_response.status_code, 403)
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

    def test_disabled_registration_rejects_submission(self):
        challenge = self.create_verified_challenge()
        availability = RegistrationAvailability.objects.get(pk=1)
        availability.is_registration_enabled = False
        availability.save()

        response = self.client.post(
            self.url,
            self.registration_payload(challenge),
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(Registration.objects.count(), 0)

    def test_registration_is_rejected_before_opening_time(self):
        challenge = self.create_verified_challenge()
        availability = RegistrationAvailability.objects.get(pk=1)
        now = django_timezone.now()
        availability.opens_at = now + timedelta(minutes=1)
        availability.closes_at = now + timedelta(hours=1)
        availability.save()

        response = self.client.post(
            self.url,
            self.registration_payload(challenge),
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(Registration.objects.count(), 0)
        challenge.refresh_from_db()
        self.assertFalse(challenge.is_consumed)

    def test_registration_is_rejected_after_closing_time(self):
        challenge = self.create_verified_challenge()
        availability = RegistrationAvailability.objects.get(pk=1)
        now = django_timezone.now()
        availability.opens_at = now - timedelta(hours=1)
        availability.closes_at = now - timedelta(minutes=1)
        availability.save()

        response = self.client.post(
            self.url,
            self.registration_payload(challenge),
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(Registration.objects.count(), 0)
        challenge.refresh_from_db()
        self.assertFalse(challenge.is_consumed)

    def test_missing_availability_configuration_fails_closed(self):
        challenge = self.create_verified_challenge()
        RegistrationAvailability.objects.filter(pk=1).delete()

        response = self.client.post(
            self.url,
            self.registration_payload(challenge),
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(Registration.objects.count(), 0)
        challenge.refresh_from_db()
        self.assertFalse(challenge.is_consumed)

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
            ConfirmationEmailIneligibleError,
            "no accepted captured payment",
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
            ConfirmationEmailError,
            "Direct confirmation email sending is disabled",
        ):
            send_confirmation_email(registration)
        with self.assertRaises(ConfirmationEmailIneligibleError):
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
        from django.contrib.auth.models import Permission, User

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
        user = User.objects.create_user(
            username="retry_tester_confirmed",
            password="test-password",
            is_staff=True,
        )
        user.user_permissions.add(
            Permission.objects.get(codename="retry_confirmation_email")
        )
        admin_instance = RegistrationAdmin(Registration, AdminSite())
        request = RequestFactory().post("/admin/")
        request.user = user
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
            "Ineligible (skipped): 1",
            message_user.call_args.args[1],
        )
        self.assertEqual(response.status_code, 201)

    def test_admin_retry_refuses_unpaid_registration(self):
        from django.contrib.auth.models import Permission, User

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

        user = User.objects.create_user(
            username="retry_tester_unpaid",
            password="test-password",
            is_staff=True,
        )
        user.user_permissions.add(
            Permission.objects.get(codename="retry_confirmation_email")
        )
        admin_instance = RegistrationAdmin(Registration, AdminSite())
        request = RequestFactory().post("/admin/")
        request.user = user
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
            "Ineligible (skipped): 1",
            message_user.call_args.args[1],
        )
        self.assertEqual(response.status_code, 201)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    REGISTRATION_ACCESS_SERVER_TOKEN="test-server-secret",
)
class ConcurrentRegistrationAPITests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        cache.clear()
        enable_registration()
        self.challenge = EmailVerificationChallenge(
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
        url = "/api/registrations/"

        def submit_registration():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return APIClient().post(
                    url,
                    payload,
                    format="json",
                    HTTP_X_REGISTRATION_ACCESS_TOKEN="test-server-secret",
                ).status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(lambda _: submit_registration(), range(2)))

        self.assertCountEqual(responses, [201, 409])
        self.assertEqual(Registration.objects.count(), 1)
        self.challenge.refresh_from_db()
        self.assertTrue(self.challenge.is_consumed)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class ConcurrentOTPRequestAPITests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        enable_registration()

    def test_concurrent_requests_for_one_email_enforce_cooldown(self):
        barrier = Barrier(2)
        url = "/api/email-verifications/"
        payload = {"email": "concurrent@akgec.ac.in"}

        def request_otp_concurrently():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return APIClient().post(url, payload, format="json").status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(
                executor.map(
                    lambda _: request_otp_concurrently(),
                    range(2),
                )
            )

        self.assertCountEqual(responses, [202, 429])
        self.assertEqual(
            EmailVerificationChallenge.objects.filter(
                email=payload["email"],
            ).count(),
            1,
        )
