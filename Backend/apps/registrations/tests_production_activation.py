from datetime import datetime, timedelta
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core.management import CommandError, call_command
from django.db import connections
from django.test import TestCase
from django.utils import timezone

from apps.registrations.management.commands.activate_nimbus_production import (
    Command,
    validate_neon_database_identity,
)
from apps.registrations.models import RegistrationAvailability


class NeonDatabaseIdentityTests(TestCase):
    def test_exact_expected_neon_database_is_accepted(self):
        validate_neon_database_identity(
            vendor="postgresql",
            host="ep-example-pooler.region.aws.neon.tech",
            database_name="nimbus",
            expected_host="ep-example-pooler.region.aws.neon.tech",
            expected_database="nimbus",
        )

    def test_non_neon_or_unexpected_database_is_rejected(self):
        cases = (
            {
                "vendor": "postgresql",
                "host": "localhost",
                "database_name": "nimbus",
                "expected_host": "localhost",
                "expected_database": "nimbus",
            },
            {
                "vendor": "postgresql",
                "host": "ep-other.region.aws.neon.tech",
                "database_name": "nimbus",
                "expected_host": "ep-production.region.aws.neon.tech",
                "expected_database": "nimbus",
            },
            {
                "vendor": "postgresql",
                "host": "ep-production.region.aws.neon.tech",
                "database_name": "other",
                "expected_host": "ep-production.region.aws.neon.tech",
                "expected_database": "nimbus",
            },
            {
                "vendor": "sqlite",
                "host": "ep-production.region.aws.neon.tech",
                "database_name": "nimbus",
                "expected_host": "ep-production.region.aws.neon.tech",
                "expected_database": "nimbus",
            },
        )

        for case in cases:
            with self.subTest(case=case):
                with self.assertRaises(CommandError):
                    validate_neon_database_identity(**case)


class ProductionActivationCommandTests(TestCase):
    def setUp(self):
        self.availability = RegistrationAvailability.objects.get(pk=1)
        self.availability.is_registration_enabled = False
        self.availability.opens_at = None
        self.availability.closes_at = None
        self.availability.save()

    @patch.object(Command, "_verify_database_target")
    @patch.object(Command, "_show_migrations")
    @patch.object(Command, "_migration_plan", return_value=[])
    def test_plan_only_does_not_change_availability(
        self,
        migration_plan,
        show_migrations,
        verify_target,
    ):
        output = StringIO()

        call_command(
            "activate_nimbus_production",
            "--plan-only",
            stdout=output,
        )

        self.availability.refresh_from_db()
        self.assertFalse(self.availability.is_registration_enabled)
        self.assertIsNone(self.availability.opens_at)
        self.assertIsNone(self.availability.closes_at)
        self.assertIn("no database changes were made", output.getvalue())
        verify_target.assert_called_once()

    @patch.object(Command, "_verify_database_target")
    @patch.object(Command, "_show_migrations")
    @patch.object(Command, "_migration_plan", return_value=[])
    @patch.object(Command, "_verify_migration_safety")
    @patch(
        "apps.registrations.management.commands."
        "activate_nimbus_production.call_command"
    )
    def test_command_activates_with_aware_ist_window(
        self,
        run_migrate,
        verify_migration_safety,
        migration_plan,
        show_migrations,
        verify_target,
    ):
        migration_plan.side_effect = [
            [
                (
                    SimpleNamespace(
                        app_label="registrations",
                        name="0004_registrationavailability_and_more",
                    ),
                    False,
                )
            ],
            [],
        ]
        now = datetime(2026, 12, 26, 5, 30, tzinfo=ZoneInfo("UTC"))
        with patch(
            "apps.registrations.management.commands."
            "activate_nimbus_production.timezone.now",
            return_value=now,
        ):
            call_command(
                "activate_nimbus_production",
                stdout=StringIO(),
            )

        self.availability.refresh_from_db()
        self.assertTrue(self.availability.is_registration_enabled)
        self.assertEqual(
            self.availability.opens_at,
            now.astimezone(ZoneInfo("Asia/Kolkata")),
        )
        self.assertEqual(
            self.availability.closes_at,
            datetime(2027, 1, 31, 23, 59, tzinfo=ZoneInfo("Asia/Kolkata")),
        )
        self.assertTrue(timezone.is_aware(self.availability.opens_at))
        self.assertTrue(timezone.is_aware(self.availability.closes_at))
        self.assertEqual(verify_target.call_count, 2)

    @patch.object(Command, "_verify_database_target")
    @patch.object(Command, "_show_migrations")
    @patch.object(Command, "_migration_plan", return_value=[])
    @patch(
        "apps.registrations.management.commands."
        "activate_nimbus_production.call_command"
    )
    def test_rerun_does_not_reset_opening_time(
        self,
        run_migrate,
        migration_plan,
        show_migrations,
        verify_target,
    ):
        original_open = timezone.now() - timedelta(minutes=1)
        self.availability.is_registration_enabled = True
        self.availability.opens_at = original_open
        self.availability.closes_at = datetime(
            2027,
            1,
            31,
            23,
            59,
            tzinfo=ZoneInfo("Asia/Kolkata"),
        )
        self.availability.save()

        call_command("activate_nimbus_production", stdout=StringIO())

        self.availability.refresh_from_db()
        self.assertEqual(self.availability.opens_at, original_open)
        self.assertTrue(self.availability.is_registration_enabled)
        self.assertEqual(verify_target.call_count, 2)

    @patch.object(Command, "_verify_database_target")
    @patch.object(Command, "_show_migrations")
    @patch.object(Command, "_migration_plan", return_value=[])
    @patch(
        "apps.registrations.management.commands."
        "activate_nimbus_production.call_command"
    )
    def test_rerun_preserves_manual_off_switch(
        self,
        run_migrate,
        migration_plan,
        show_migrations,
        verify_target,
    ):
        self.availability.opens_at = timezone.now() - timedelta(minutes=1)
        self.availability.closes_at = datetime(
            2027,
            1,
            31,
            23,
            59,
            tzinfo=ZoneInfo("Asia/Kolkata"),
        )
        self.availability.save()

        call_command("activate_nimbus_production", stdout=StringIO())

        self.availability.refresh_from_db()
        self.assertFalse(self.availability.is_registration_enabled)
        self.assertEqual(verify_target.call_count, 2)

    @patch.object(Command, "_verify_database_target")
    @patch.object(Command, "_show_migrations")
    @patch.object(Command, "_migration_plan", return_value=[])
    @patch(
        "apps.registrations.management.commands."
        "activate_nimbus_production.call_command"
    )
    def test_empty_disabled_state_is_not_reactivated_on_rerun(
        self,
        run_migrate,
        migration_plan,
        show_migrations,
        verify_target,
    ):
        with self.assertRaisesMessage(
            CommandError,
            "refusing to infer that activation is intended",
        ):
            call_command("activate_nimbus_production", stdout=StringIO())

        self.availability.refresh_from_db()
        self.assertFalse(self.availability.is_registration_enabled)
        self.assertIsNone(self.availability.opens_at)
        self.assertIsNone(self.availability.closes_at)
        self.assertEqual(verify_target.call_count, 2)

    def test_pending_event_migration_aborts_when_legacy_rows_exist(self):
        command = Command()
        database = connections["default"]
        migration = (
            SimpleNamespace(
                app_label="events",
                name="0002_remove_event_event_registration_window_order_and_more",
            ),
            False,
        )

        with (
            patch.object(
                database.introspection,
                "table_names",
                return_value=["events_event"],
            ),
            patch.object(database, "cursor") as cursor,
        ):
            cursor.return_value.__enter__.return_value.fetchone.return_value = (1,)
            with self.assertRaisesMessage(
                CommandError,
                "Affected tables: events_event",
            ):
                command._verify_migration_safety([migration])
