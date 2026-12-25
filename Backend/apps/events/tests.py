from django.apps import apps
from django.test import SimpleTestCase


class EventRuntimeModelTests(SimpleTestCase):
    def test_event_model_is_not_registered(self):
        with self.assertRaises(LookupError):
            apps.get_model("events", "Event")
