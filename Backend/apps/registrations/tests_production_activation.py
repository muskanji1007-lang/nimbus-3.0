import os
from contextlib import contextmanager
from datetime import datetime, timedelta
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core.management import CommandError, call_command
from django.db import DatabaseError, connections, transaction
from django.test import TestCase
from django.utils import timezone

from apps.registrations.management.commands.activate_nimbus_production import (
    Command,
    database_url_identity,
    validate_neon_database_identity,
)
from apps.registrations.models import RegistrationAvailability


_EXPECTED_NEON_HOST = "ep-example-pooler.region.aws.neon.tech"
_EXPECTED_NEON_TARGET = (
    _EXPECTED_NEON_HOST,
    "nimbus",
    _EXPECTED_NEON_HOST,
    "nimbus",
)


def _mock_live_database(
    *,
    host=_EXPECTED_NEON_HOST,
    row=("nimbus", "public"),
    ssl_in_use=True,
    psycopg_tls_api_supported=True,
):
    cursor = SimpleNamespace(
        execute=lambda *args: None,
        fetchone=lambda: row,
    )
    pgconn = (
        SimpleNamespace(ssl_in_use=ssl_in_use)
        if psycopg_tls_api_supported
        else SimpleNamespace()
    )
    return SimpleNamespace(
        vendor="postgresql",
        settings_dict={
            "HOST": _EXPECTED_NEON_HOST,
            "NAME": "nimbus",
        },
        in_atomic_block=True,
        connection=SimpleNamespace(
            info=SimpleNamespace(host=host),
            pgconn=pgconn,
        ),
        cursor=lambda: _CursorContext(cursor),
    )


class NeonDatabaseIdentityTests(TestCase):
    def test_database_url_identity_extracts_neon_endpoint_and_database(self):
        self.assertEqual(
            database_url_identity(
                "postgresql://role:password@ep-example-pooler.region.aws.neon.tech/"
                "nimbus?sslmode=require"
            ),
            (
                "ep-example-pooler.region.aws.neon.tech",
                "nimbus",
            ),
        )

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

    def test_process_database_url_is_required_and_local_url_is_rejected(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesMessage(
                CommandError,
                "DATABASE_URL must be explicitly set",
            ):
                Command()._validate_database_configuration()

        with patch.dict(
            os.environ,
            {
                "DATABASE_URL": (
                    "postgresql://role:password@localhost/nimbus"
                    "?sslmode=require"
                ),
                "NIMBUS_EXPECTED_NEON_HOST": "localhost",
                "NIMBUS_EXPECTED_NEON_DATABASE": "nimbus",
            },
            clear=True,
        ):
            with self.assertRaisesMessage(
                CommandError,
                "not a Neon PostgreSQL target",
            ):
                Command()._validate_database_configuration()

    def test_live_database_target_must_match_explicit_neon_url(self):
        database = SimpleNamespace(
            vendor="postgresql",
            settings_dict={
                "HOST": "ep-example-pooler.region.aws.neon.tech",
                "NAME": "nimbus",
            },
            in_atomic_block=True,
            connection=SimpleNamespace(
                info=SimpleNamespace(
                    host="ep-example-pooler.region.aws.neon.tech",
                ),
                pgconn=SimpleNamespace(ssl_in_use=True),
            ),
        )
        cursor = SimpleNamespace(
            execute=lambda *args: None,
            fetchone=lambda: ("other_database", "public"),
        )
        database.cursor = lambda: _CursorContext(cursor)

        with patch(
            "apps.registrations.management.commands."
            "activate_nimbus_production.connections"
        ) as connections_mock:
            connections_mock.__getitem__.return_value = database
            with self.assertRaisesMessage(
                CommandError,
                "database name does not match",
            ):
                Command()._verify_live_database_target(
                    (
                        "ep-example-pooler.region.aws.neon.tech",
                        "nimbus",
                        "ep-example-pooler.region.aws.neon.tech",
                        "nimbus",
                    )
                )

    def test_client_side_tls_enabled_passes(self):
        database = SimpleNamespace(
            vendor="postgresql",
            settings_dict={
                "HOST": "ep-example-pooler.region.aws.neon.tech",
                "NAME": "nimbus",
            },
            in_atomic_block=True,
            connection=SimpleNamespace(
                info=SimpleNamespace(
                    host="ep-example-pooler.region.aws.neon.tech",
                ),
                pgconn=SimpleNamespace(ssl_in_use=True),
            ),
        )
        cursor = SimpleNamespace(
            execute=lambda *args: None,
            fetchone=lambda: ("nimbus", "public"),
        )
        database.cursor = lambda: _CursorContext(cursor)

        with patch(
            "apps.registrations.management.commands."
            "activate_nimbus_production.connections"
        ) as connections_mock:
            connections_mock.__getitem__.return_value = database
            command = Command()
            command.stdout = StringIO()
            command._verify_live_database_target(
                (
                    "ep-example-pooler.region.aws.neon.tech",
                    "nimbus",
                    "ep-example-pooler.region.aws.neon.tech",
                    "nimbus",
                )
            )

    def test_client_side_tls_disabled_is_rejected(self):
        database = _mock_live_database(ssl_in_use=False)
        with patch(
            "apps.registrations.management.commands."
            "activate_nimbus_production.connections"
        ) as connections_mock:
            connections_mock.__getitem__.return_value = database
            with self.assertRaises(CommandError):
                Command()._verify_live_database_target(_EXPECTED_NEON_TARGET)

    def test_unsupported_psycopg_tls_api_fails_closed(self):
        database = _mock_live_database(psycopg_tls_api_supported=False)
        with patch(
            "apps.registrations.management.commands."
            "activate_nimbus_production.connections"
        ) as connections_mock:
            connections_mock.__getitem__.return_value = database
            with self.assertRaisesMessage(
                CommandError,
                "Could not verify the live Neon database and client TLS session",
            ):
                Command()._verify_live_database_target(_EXPECTED_NEON_TARGET)

    def test_connection_url_and_effective_django_ssl_modes_must_be_secure(self):
        database = SimpleNamespace(
            vendor="postgresql",
            settings_dict={
                "HOST": "ep-example-pooler.region.aws.neon.tech",
                "NAME": "nimbus",
                "OPTIONS": {"sslmode": "require"},
            },
        )
        environment = {
            "DATABASE_URL": (
                "postgresql://role:password@ep-example-pooler.region.aws.neon.tech/"
                "nimbus?sslmode=require"
            ),
            "NIMBUS_EXPECTED_NEON_HOST": (
                "ep-example-pooler.region.aws.neon.tech"
            ),
            "NIMBUS_EXPECTED_NEON_DATABASE": "nimbus",
        }
        with (
            patch.dict(os.environ, environment, clear=True),
            patch(
                "apps.registrations.management.commands."
                "activate_nimbus_production.connections"
            ) as connections_mock,
        ):
            connections_mock.__getitem__.return_value = database
            self.assertEqual(
                Command()._validate_database_configuration(),
                _EXPECTED_NEON_TARGET,
            )

        for ssl_mode in ("verify-ca", "verify-full"):
            with self.subTest(ssl_mode=ssl_mode):
                database.settings_dict["OPTIONS"]["sslmode"] = ssl_mode
                environment["DATABASE_URL"] = (
                    "postgresql://role:password@"
                    "ep-example-pooler.region.aws.neon.tech/nimbus"
                    f"?sslmode={ssl_mode}"
                )
                with (
                    patch.dict(os.environ, environment, clear=True),
                    patch(
                        "apps.registrations.management.commands."
                        "activate_nimbus_production.connections"
                    ) as connections_mock,
                ):
                    connections_mock.__getitem__.return_value = database
                    Command()._validate_database_configuration()

        database.settings_dict["OPTIONS"]["sslmode"] = "require"
        for ssl_query in (
            "",
            "?sslmode=disable",
            "?sslmode=prefer",
            "?sslmode=require&SSLMode=disable",
        ):
            with self.subTest(ssl_query=ssl_query):
                environment["DATABASE_URL"] = (
                    "postgresql://role:password@"
                    "ep-example-pooler.region.aws.neon.tech/nimbus"
                    f"{ssl_query}"
                )
                with (
                    patch.dict(os.environ, environment, clear=True),
                    patch(
                        "apps.registrations.management.commands."
                        "activate_nimbus_production.connections"
                    ) as connections_mock,
                ):
                    connections_mock.__getitem__.return_value = database
                    with self.assertRaisesMessage(
                        CommandError,
                        "sslmode=require",
                    ):
                        Command()._validate_database_configuration()

    def test_live_connection_host_must_match_expected_neon_host(self):
        database = _mock_live_database(
            host="ep-unexpected.region.aws.neon.tech",
        )
        with patch(
            "apps.registrations.management.commands."
            "activate_nimbus_production.connections"
        ) as connections_mock:
            connections_mock.__getitem__.return_value = database
            with self.assertRaisesMessage(
                CommandError,
                "does not match",
            ):
                Command()._verify_live_database_target(_EXPECTED_NEON_TARGET)


class _CursorContext:
    def __init__(self, cursor):
        self.cursor = cursor

    def __enter__(self):
        return self.cursor

    def __exit__(self, exc_type, exc_value, traceback):
        return False


class ProductionActivationCommandTests(TestCase):
    def setUp(self):
        self.availability = RegistrationAvailability.objects.get(pk=1)
        self.availability.is_registration_enabled = False
        self.availability.opens_at = None
        self.availability.closes_at = None
        self.availability.save()

    @patch.object(Command, "_show_migrations")
    @patch.object(Command, "_migration_plan", return_value=[])
    def test_plan_only_does_not_change_availability(
        self,
        migration_plan,
        show_migrations,
    ):
        output = StringIO()

        with (
            patch.object(
                Command,
                "_validate_database_configuration",
                return_value=_EXPECTED_NEON_TARGET,
            ),
            patch.object(Command, "_verify_live_database_target"),
            patch.object(Command, "_verify_migration_safety"),
            patch(
                "apps.registrations.management.commands."
                "activate_nimbus_production.call_command"
            ) as run_migrations,
        ):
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
        run_migrations.assert_not_called()

    def test_live_target_is_verified_under_lock_before_planning(self):
        events = []
        original_atomic = transaction.atomic

        @contextmanager
        def tracked_atomic(*args, **kwargs):
            with original_atomic(*args, **kwargs):
                events.append("transaction")
                yield

        command = Command()
        with (
            patch.object(
                Command,
                "_validate_database_configuration",
                return_value=_EXPECTED_NEON_TARGET,
            ),
            patch.object(
                Command,
                "_acquire_activation_lock",
                side_effect=lambda: events.append("lock"),
            ),
            patch.object(
                Command,
                "_assert_activation_lock",
                side_effect=lambda: events.append("lock-check"),
            ),
            patch.object(
                Command,
                "_verify_live_database_target",
                side_effect=lambda target: events.append("live-target"),
            ),
            patch.object(
                Command,
                "_show_migrations",
                side_effect=lambda **kwargs: events.append("show-migrations"),
            ),
            patch.object(
                Command,
                "_migration_plan",
                side_effect=lambda: events.append("plan") or [],
            ),
            patch.object(Command, "_verify_migration_safety"),
            patch(
                "apps.registrations.management.commands."
                "activate_nimbus_production.transaction.atomic",
                side_effect=tracked_atomic,
            ),
        ):
            command.handle(plan_only=True)

        self.assertEqual(
            events,
            [
                "transaction",
                "lock",
                "lock-check",
                "live-target",
                "lock-check",
                "show-migrations",
                "plan",
            ],
        )

    def test_live_identity_or_tls_failure_stops_before_migrations(self):
        cases = (
            (
                "wrong live database",
                _mock_live_database(row=("other_database", "public")),
            ),
            (
                "wrong live host",
                _mock_live_database(
                    host="ep-unexpected.region.aws.neon.tech",
                ),
            ),
            (
                "TLS disabled",
                _mock_live_database(ssl_in_use=False),
            ),
            (
                "TLS unverifiable",
                _mock_live_database(row=None),
            ),
        )

        for label, database in cases:
            with self.subTest(label=label):
                with (
                    patch.object(
                        Command,
                        "_validate_database_configuration",
                        return_value=_EXPECTED_NEON_TARGET,
                    ),
                    patch.object(Command, "_acquire_activation_lock"),
                    patch.object(Command, "_assert_activation_lock"),
                    patch(
                        "apps.registrations.management.commands."
                        "activate_nimbus_production.connections"
                    ) as connections_mock,
                    patch.object(Command, "_migration_plan") as migration_plan,
                    patch.object(Command, "_show_migrations") as show_migrations,
                    patch(
                        "apps.registrations.management.commands."
                        "activate_nimbus_production.call_command"
                    ) as run_migrations,
                ):
                    connections_mock.__getitem__.return_value = database
                    with self.assertRaises(CommandError):
                        Command().handle(plan_only=False)

                migration_plan.assert_not_called()
                show_migrations.assert_not_called()
                run_migrations.assert_not_called()

    def test_pending_migrations_are_applied_and_verified_before_activation(self):
        planned_migration = SimpleNamespace(
            app_label="registrations",
            name="0004_registrationavailability_and_more",
        )
        execution_order = []
        with (
            patch.object(
                Command,
                "_validate_database_configuration",
                return_value=_EXPECTED_NEON_TARGET,
            ),
            patch.object(Command, "_verify_live_database_target") as verify_live,
            patch.object(Command, "_acquire_activation_lock"),
            patch.object(Command, "_assert_activation_lock"),
            patch.object(Command, "_show_migrations"),
            patch.object(
                Command,
                "_migration_plan",
                side_effect=[[(planned_migration, False)], []],
            ) as migration_plan,
            patch.object(Command, "_verify_migration_safety"),
            patch.object(
                Command,
                "_activate_registration",
                side_effect=lambda **kwargs: (
                    execution_order.append("activate")
                    or "Registration availability: enabled=True"
                ),
            ) as activate,
            patch(
                "apps.registrations.management.commands."
                "activate_nimbus_production.call_command"
            ) as run_migrations,
        ):
            run_migrations.side_effect = lambda *args, **kwargs: execution_order.append(
                "migrate"
            )
            call_command("activate_nimbus_production", stdout=StringIO())

        run_migrations.assert_called_once()
        self.assertEqual(
            run_migrations.call_args.args[0],
            "migrate",
        )
        self.assertEqual(migration_plan.call_count, 2)
        self.assertEqual(verify_live.call_count, 2)
        activate.assert_called_once()
        kwargs = activate.call_args.kwargs
        self.assertTrue(kwargs["availability_created_by_this_run"])
        self.assertTrue(timezone.is_aware(kwargs["activation_started_at"]))
        self.assertEqual(execution_order, ["migrate", "activate"])

    def test_migration_failure_is_reported_and_activation_is_skipped(self):
        planned_migration = SimpleNamespace(
            app_label="events",
            name="0002_remove_event_event_registration_window_order_and_more",
        )
        with (
            patch.object(
                Command,
                "_validate_database_configuration",
                return_value=_EXPECTED_NEON_TARGET,
            ),
            patch.object(Command, "_verify_live_database_target"),
            patch.object(Command, "_acquire_activation_lock"),
            patch.object(Command, "_assert_activation_lock"),
            patch.object(Command, "_show_migrations"),
            patch.object(
                Command,
                "_migration_plan",
                return_value=[(planned_migration, False)],
            ),
            patch.object(Command, "_verify_migration_safety"),
            patch.object(Command, "_activate_registration") as activate,
            patch(
                "apps.registrations.management.commands."
                "activate_nimbus_production.call_command",
                side_effect=RuntimeError("private connection detail"),
            ),
        ):
            with self.assertRaisesMessage(
                CommandError,
                "Production database outcome is UNKNOWN",
            ) as error:
                call_command("activate_nimbus_production", stdout=StringIO())

        self.assertNotIn("private connection detail", str(error.exception))
        activate.assert_not_called()
        self.availability.refresh_from_db()
        self.assertFalse(self.availability.is_registration_enabled)

    def test_commit_error_reports_unknown_outcome_without_claiming_rollback(self):
        @contextmanager
        def commit_fails(*args, **kwargs):
            yield
            raise DatabaseError("private connection detail")

        with (
            patch.object(
                Command,
                "_validate_database_configuration",
                return_value=_EXPECTED_NEON_TARGET,
            ),
            patch.object(Command, "_acquire_activation_lock"),
            patch.object(Command, "_assert_activation_lock"),
            patch.object(Command, "_verify_live_database_target"),
            patch.object(Command, "_show_migrations"),
            patch.object(Command, "_migration_plan", return_value=[]),
            patch.object(Command, "_verify_migration_safety"),
            patch.object(
                Command,
                "_activate_registration",
                return_value="Registration availability: enabled=True",
            ),
            patch(
                "apps.registrations.management.commands."
                "activate_nimbus_production.call_command"
            ),
            patch(
                "apps.registrations.management.commands."
                "activate_nimbus_production.transaction.atomic",
                side_effect=commit_fails,
            ),
        ):
            with self.assertRaisesMessage(
                CommandError,
                "Production database outcome is UNKNOWN",
            ) as error:
                Command().handle(plan_only=False)

        self.assertIn("Do not rerun APPLY", str(error.exception))
        self.assertNotIn("private connection detail", str(error.exception))

    def test_reverse_migration_plan_is_rejected(self):
        planned_migration = SimpleNamespace(
            app_label="events",
            name="0002_remove_event_event_registration_window_order_and_more",
        )
        with (
            patch.object(
                Command,
                "_validate_database_configuration",
                return_value=_EXPECTED_NEON_TARGET,
            ),
            patch.object(Command, "_verify_live_database_target"),
            patch.object(Command, "_acquire_activation_lock"),
            patch.object(Command, "_assert_activation_lock"),
            patch.object(Command, "_show_migrations"),
            patch.object(
                Command,
                "_migration_plan",
                return_value=[(planned_migration, True)],
            ),
            patch(
                "apps.registrations.management.commands."
                "activate_nimbus_production.call_command"
            ) as run_migrations,
        ):
            with self.assertRaisesMessage(
                CommandError,
                "includes a reverse operation",
            ):
                call_command("activate_nimbus_production", stdout=StringIO())

        run_migrations.assert_not_called()

    def test_non_atomic_migration_plan_is_rejected(self):
        planned_migration = SimpleNamespace(
            app_label="registrations",
            name="0005_non_atomic",
            atomic=False,
        )
        with (
            patch.object(
                Command,
                "_validate_database_configuration",
                return_value=_EXPECTED_NEON_TARGET,
            ),
            patch.object(Command, "_verify_live_database_target"),
            patch.object(Command, "_acquire_activation_lock"),
            patch.object(Command, "_assert_activation_lock"),
            patch.object(Command, "_show_migrations"),
            patch.object(
                Command,
                "_migration_plan",
                return_value=[(planned_migration, False)],
            ),
            patch(
                "apps.registrations.management.commands."
                "activate_nimbus_production.call_command"
            ) as run_migrations,
        ):
            with self.assertRaisesMessage(
                CommandError,
                "non-atomic migrations",
            ):
                call_command("activate_nimbus_production", stdout=StringIO())

        run_migrations.assert_not_called()

    @patch.object(
        Command,
        "_validate_database_configuration",
        return_value=_EXPECTED_NEON_TARGET,
    )
    @patch.object(Command, "_verify_live_database_target")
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
        verify_live,
        validate_configuration,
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
        self.assertEqual(verify_live.call_count, 2)

    @patch.object(
        Command,
        "_validate_database_configuration",
        return_value=_EXPECTED_NEON_TARGET,
    )
    @patch.object(Command, "_verify_live_database_target")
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
        verify_live,
        validate_configuration,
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
        self.assertEqual(verify_live.call_count, 2)

    @patch.object(
        Command,
        "_validate_database_configuration",
        return_value=_EXPECTED_NEON_TARGET,
    )
    @patch.object(Command, "_verify_live_database_target")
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
        verify_live,
        validate_configuration,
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

        with self.assertRaisesMessage(
            CommandError,
            "Registration is manually disabled",
        ):
            call_command("activate_nimbus_production", stdout=StringIO())

        self.availability.refresh_from_db()
        self.assertFalse(self.availability.is_registration_enabled)
        self.assertEqual(verify_live.call_count, 2)

    @patch.object(
        Command,
        "_validate_database_configuration",
        return_value=_EXPECTED_NEON_TARGET,
    )
    @patch.object(Command, "_verify_live_database_target")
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
        verify_live,
        validate_configuration,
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
        self.assertEqual(verify_live.call_count, 2)

    def test_failed_availability_verification_rolls_back_activation(self):
        with patch(
            "apps.registrations.management.commands."
            "activate_nimbus_production.is_registration_open",
            return_value=False,
        ):
            with self.assertRaisesMessage(
                CommandError,
                "the update was rolled back",
            ):
                Command()._activate_registration(
                    availability_created_by_this_run=True,
                    activation_started_at=timezone.now(),
                )

        self.availability.refresh_from_db()
        self.assertFalse(self.availability.is_registration_enabled)
        self.assertIsNone(self.availability.opens_at)
        self.assertIsNone(self.availability.closes_at)

    def test_concurrent_activation_lock_is_rejected(self):
        cursor = SimpleNamespace(
            execute=lambda *args: None,
            fetchone=lambda: (False, 1234),
        )
        database = SimpleNamespace(
            cursor=lambda: _CursorContext(cursor),
            in_atomic_block=True,
        )
        with patch(
            "apps.registrations.management.commands."
            "activate_nimbus_production.connections"
        ) as connections_mock:
            connections_mock.__getitem__.return_value = database
            with self.assertRaisesMessage(
                CommandError,
                "Another production activation operation is already running",
            ):
                Command()._acquire_activation_lock()

    def test_postgresql_transaction_scoped_lock_is_verified(self):
        command = Command()
        with transaction.atomic(using="default"):
            command._acquire_activation_lock()
            command._assert_activation_lock()

    def test_pending_event_migration_aborts_when_legacy_rows_exist(self):
        command = Command()
        database = connections["default"]
        migration = (
            SimpleNamespace(
                app_label="registrations",
                name="0004_registrationavailability_and_more",
            ),
            False,
        )

        for table in (
            "events_event",
            "registrations_registration",
            "registrations_emailverificationchallenge",
        ):
            with self.subTest(table=table):
                with (
                    patch.object(
                        database.introspection,
                        "table_names",
                        return_value=[table],
                    ),
                    patch.object(database, "cursor") as cursor,
                ):
                    cursor.return_value.__enter__.return_value.fetchone.return_value = (
                        1,
                    )
                    with self.assertRaisesMessage(
                        CommandError,
                        f"Affected tables: {table}",
                    ):
                        command._verify_migration_safety([migration])
