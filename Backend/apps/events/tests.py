from datetime import datetime, timezone

from django.db import IntegrityError, transaction
from django.test import TestCase

from .models import Event


class EventModelTests(TestCase):
    def test_event_defaults_are_safe_and_configurable(self):
        first_event = Event.objects.create(name="First event")
        second_event = Event.objects.create(name="Second event")

        self.assertEqual(first_event.registration_status, Event.RegistrationStatus.DRAFT)
        self.assertIsNone(first_event.event_date)
        self.assertEqual(first_event.additional_information, {})
        self.assertIsNot(first_event.additional_information, second_event.additional_information)

    def test_registration_end_cannot_precede_start(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Event.objects.create(
                    name="Event",
                    registration_start=datetime(2026, 12, 2, tzinfo=timezone.utc),
                    registration_end=datetime(2026, 12, 1, tzinfo=timezone.utc),
                )
