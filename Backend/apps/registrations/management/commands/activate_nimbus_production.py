import os
from datetime import datetime
from io import StringIO
from urllib.parse import parse_qs, unquote, urlsplit
from zoneinfo import ZoneInfo

from django.core.management import BaseCommand, CommandError, call_command
from django.db import DatabaseError, connections, transaction
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from apps.registrations.models import RegistrationAvailability
from apps.registrations.services.availability import is_registration_open


EXPECTED_HOST_ENV = "NIMBUS_EXPECTED_NEON_HOST"
EXPECTED_DATABASE_ENV = "NIMBUS_EXPECTED_NEON_DATABASE"
ACTIVATION_LOCK_ID = 78123481235001
ACTIVATION_LOCK_CLASS_ID = (ACTIVATION_LOCK_ID >> 32) & 0xFFFFFFFF
ACTIVATION_LOCK_OBJECT_ID = ACTIVATION_LOCK_ID & 0xFFFFFFFF
IST = ZoneInfo("Asia/Kolkata")
REGISTRATION_CLOSES_AT = datetime(2027, 1, 31, 23, 59, tzinfo=IST)
DATA_AFFECTING_MIGRATIONS = {
    ("registrations", "0004_registrationavailability_and_more"),
    ("events", "0002_remove_event_event_registration_window_order_and_more"),
}
AVAILABILITY_MIGRATION = (
    "registrations",
    "0004_registrationavailability_and_more",
)
LEGACY_TABLES = (
    "events_event",
    "registrations_registration",
    "registrations_emailverificationchallenge",
)
AVAILABILITY_TABLE = "registrations_registrationavailability"
SECURE_SSL_MODES = {"require", "verify-ca", "verify-full"}
UNKNOWN_OUTCOME_MESSAGE = (
    "Production database outcome is UNKNOWN. Do not rerun APPLY until "
    "migration records and RegistrationAvailability have been inspected."
)


def validate_neon_database_identity(
    *,
    vendor,
    host,
    database_name,
    expected_host,
    expected_database,
):
    normalized_host = (host or "").strip().lower().rstrip(".")
    normalized_expected_host = (expected_host or "").strip().lower().rstrip(".")
    normalized_database = (database_name or "").strip()
    normalized_expected_database = (expected_database or "").strip()

    if vendor != "postgresql" or not normalized_host.endswith(".neon.tech"):
        raise CommandError("The configured database is not a Neon PostgreSQL target.")
    if not normalized_expected_host or normalized_host != normalized_expected_host:
        raise CommandError(
            "The configured Neon host does not match "
            f"{EXPECTED_HOST_ENV}; refusing to continue."
        )
    if (
        not normalized_expected_database
        or normalized_database != normalized_expected_database
    ):
        raise CommandError(
            "The configured database name does not match "
            f"{EXPECTED_DATABASE_ENV}; refusing to continue."
        )


def database_url_identity(database_url):
    try:
        parsed_url = urlsplit(database_url)
        host = parsed_url.hostname
        database_name = unquote(parsed_url.path.lstrip("/"))
    except ValueError:
        raise CommandError(
            "DATABASE_URL is invalid; refusing to continue."
        ) from None

    if (
        parsed_url.scheme.lower() not in {"postgres", "postgresql"}
        or not host
        or not database_name
        or not parsed_url.username
        or not parsed_url.password
    ):
        raise CommandError(
            "DATABASE_URL must identify a PostgreSQL host, database, and "
            "credentials; "
            "refusing to continue."
        )

    return host, database_name


def database_url_sslmode(database_url):
    try:
        query = parse_qs(
            urlsplit(database_url).query,
            keep_blank_values=True,
        )
    except ValueError:
        raise CommandError(
            "DATABASE_URL is invalid; refusing to continue."
        ) from None

    ssl_mode_options = [
        (key, values)
        for key, values in query.items()
        if key.lower() == "sslmode"
    ]
    if (
        len(ssl_mode_options) != 1
        or ssl_mode_options[0][0] != "sslmode"
        or len(ssl_mode_options[0][1]) != 1
    ):
        raise CommandError(
            "DATABASE_URL must specify sslmode=require, verify-ca, or "
            "verify-full; refusing to continue."
        )

    ssl_mode = ssl_mode_options[0][1][0].strip().lower()
    if ssl_mode not in SECURE_SSL_MODES:
        raise CommandError(
            "DATABASE_URL must specify sslmode=require, verify-ca, or "
            "verify-full; refusing to continue."
        )
    return ssl_mode


class Command(BaseCommand):
    help = (
        "Safely apply pending NIMBUS migrations and activate registration "
        "on the explicitly verified Neon database."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--plan-only",
            action="store_true",
            help="Verify the Neon target and migration safety without writing.",
        )

    def handle(self, *args, **options):
        database_target = self._validate_database_configuration()
        migration_output = StringIO()
        migration_status = StringIO()
        availability_status = None
        try:
            with transaction.atomic(using="default"):
                self._acquire_activation_lock()
                self._assert_activation_lock()
                self._verify_live_database_target(database_target)
                self._assert_activation_lock()
                self.stdout.write("Current migration status:")
                self._show_migrations()

                plan = self._migration_plan()
                if plan:
                    self.stdout.write("Pending migrations:")
                    for migration, backwards in plan:
                        direction = "reverse " if backwards else ""
                        self.stdout.write(
                            f"  {direction}{migration.app_label}.{migration.name}"
                        )
                else:
                    self.stdout.write("No migrations are pending.")

                if any(backwards for migration, backwards in plan):
                    raise CommandError(
                        "The migration plan includes a reverse operation; "
                        "refusing to migrate."
                    )
                non_atomic_migrations = [
                    migration
                    for migration, backwards in plan
                    if not getattr(migration, "atomic", True)
                ]
                if non_atomic_migrations:
                    raise CommandError(
                        "The migration plan includes non-atomic migrations, "
                        "which cannot be safely serialized with the pooled "
                        "Neon transaction lock; refusing to migrate."
                    )

                self._verify_migration_safety(plan)
                if options["plan_only"]:
                    self.stdout.write(
                        self.style.SUCCESS(
                            "Plan-only checks passed; no database changes "
                            "were made."
                        )
                    )
                    return

                availability_created_by_this_run = any(
                    not backwards
                    and (migration.app_label, migration.name)
                    == AVAILABILITY_MIGRATION
                    for migration, backwards in plan
                )
                activation_started_at = timezone.now().astimezone(IST)

                try:
                    call_command(
                        "migrate",
                        database="default",
                        interactive=False,
                        stdout=migration_output,
                        stderr=StringIO(),
                    )
                except Exception as exc:
                    raise CommandError(
                        "Migration execution failed "
                        f"({type(exc).__name__}). "
                        f"{UNKNOWN_OUTCOME_MESSAGE}"
                    ) from None

                self._assert_activation_lock()
                if self._migration_plan():
                    raise CommandError(
                        "Migrations remain pending after migrate; aborting "
                        "before registration activation."
                    )

                self._verify_live_database_target(database_target)
                self._assert_activation_lock()
                self._show_migrations(stdout=migration_status)
                availability_status = self._activate_registration(
                    availability_created_by_this_run=(
                        availability_created_by_this_run
                    ),
                    activation_started_at=activation_started_at,
                )
                if availability_status is None:
                    raise CommandError(
                        "Registration availability was not verified; "
                        "aborting before commit."
                    )
        except DatabaseError:
            raise CommandError(
                f"{UNKNOWN_OUTCOME_MESSAGE} "
                "Do not claim rollback from this error."
            ) from None

        if migration_output.getvalue():
            self.stdout.write(migration_output.getvalue(), ending="")
        self.stdout.write("Migration status after migrate:")
        self.stdout.write(migration_status.getvalue(), ending="")
        self.stdout.write(availability_status)

    def _validate_database_configuration(self):
        database_url = os.environ.get("DATABASE_URL")
        if not database_url or not database_url.strip():
            raise CommandError(
                "DATABASE_URL must be explicitly set in the process "
                "environment; refusing to continue."
            )

        expected_host = os.environ.get(EXPECTED_HOST_ENV)
        expected_database = os.environ.get(EXPECTED_DATABASE_ENV)
        url_host, url_database = database_url_identity(database_url)
        url_sslmode = database_url_sslmode(database_url)
        validate_neon_database_identity(
            vendor="postgresql",
            host=url_host,
            database_name=url_database,
            expected_host=expected_host,
            expected_database=expected_database,
        )

        database = connections["default"]
        validate_neon_database_identity(
            vendor=database.vendor,
            host=database.settings_dict.get("HOST"),
            database_name=database.settings_dict.get("NAME"),
            expected_host=expected_host,
            expected_database=expected_database,
        )

        database_options = database.settings_dict.get("OPTIONS", {})
        if not isinstance(database_options, dict):
            raise CommandError(
                "The effective Django database TLS configuration is invalid; "
                "refusing to continue."
            )
        sslmode_options = [
            (key, value)
            for key, value in database_options.items()
            if str(key).lower() == "sslmode"
        ]
        if len(sslmode_options) != 1 or sslmode_options[0][0] != "sslmode":
            raise CommandError(
                "The effective Django database TLS configuration is invalid; "
                "refusing to continue."
            )
        configured_sslmode = str(sslmode_options[0][1]).strip().lower()
        if configured_sslmode not in SECURE_SSL_MODES:
            raise CommandError(
                "The effective Django database configuration does not "
                "require PostgreSQL TLS; refusing to continue."
            )

        if configured_sslmode != url_sslmode:
            raise CommandError(
                "The effective Django TLS mode does not match DATABASE_URL; "
                "refusing to continue."
            )

        if (
            database.settings_dict.get("HOST", "").lower().rstrip(".")
            != url_host.lower().rstrip(".")
            or database.settings_dict.get("NAME") != url_database
        ):
            raise CommandError(
                "The effective Django database target does not match "
                "DATABASE_URL; refusing to continue."
            )

        return (
            url_host,
            url_database,
            expected_host,
            expected_database,
        )

    def _verify_live_database_target(self, database_target):
        if not connections["default"].in_atomic_block:
            raise CommandError(
                "Live Neon and TLS verification must run inside the "
                "activation transaction."
            )

        url_host, url_database, expected_host, expected_database = (
            database_target
        )
        database = connections["default"]
        try:
            active_host = database.connection.info.host
            with database.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT current_database(), current_schema(), ssl
                    FROM pg_stat_ssl
                    WHERE pid = pg_backend_pid()
                    """
                )
                live_identity = cursor.fetchone()
        except (AttributeError, DatabaseError) as exc:
            raise CommandError(
                "Could not verify the live Neon database and TLS session "
                f"({type(exc).__name__}); refusing to continue."
            ) from None

        if live_identity is None:
            raise CommandError(
                "PostgreSQL did not expose TLS status for the active "
                "session; refusing to continue."
            )

        connected_database, schema, tls_enabled = live_identity
        validate_neon_database_identity(
            vendor=database.vendor,
            host=active_host,
            database_name=connected_database,
            expected_host=expected_host,
            expected_database=expected_database,
        )
        if (
            active_host.lower().rstrip(".")
            != url_host.lower().rstrip(".")
            or database.settings_dict.get("HOST", "").lower().rstrip(".")
            != url_host.lower().rstrip(".")
            or database.settings_dict.get("NAME") != url_database
            or connected_database != url_database
            or schema != "public"
            or tls_enabled is not True
        ):
            raise CommandError(
                "The active connection host, database, schema, or TLS "
                "state failed verification; refusing to continue."
            )

        self.stdout.write(
            self.style.SUCCESS(
                "Live Neon PostgreSQL target and TLS verified; "
                "identifiers suppressed."
            )
        )

    def _acquire_activation_lock(self):
        database = connections["default"]
        if not database.in_atomic_block:
            raise CommandError(
                "The production activation lock must be acquired inside "
                "a database transaction."
            )
        try:
            with database.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_try_advisory_xact_lock(%s)",
                    [ACTIVATION_LOCK_ID],
                )
                acquired = cursor.fetchone()[0]
        except DatabaseError:
            raise CommandError(
                "Could not acquire the production activation lock; "
                "refusing to continue."
            ) from None

        if not acquired:
            raise CommandError(
                "Another production activation operation is already running."
            )

    def _assert_activation_lock(self):
        database = connections["default"]
        if not database.in_atomic_block:
            raise CommandError(
                "The production activation lock is not protected by a "
                "database transaction."
            )
        try:
            with database.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT EXISTS (
                        SELECT 1
                        FROM pg_locks
                        WHERE locktype = 'advisory'
                          AND pid = pg_backend_pid()
                          AND classid = %s
                          AND objid = %s
                          AND objsubid = 1
                          AND granted
                    )
                    """,
                    [
                        ACTIVATION_LOCK_CLASS_ID,
                        ACTIVATION_LOCK_OBJECT_ID,
                    ],
                )
                lock_held = cursor.fetchone()[0]
        except DatabaseError:
            raise CommandError(
                "Could not verify the production activation lock; "
                "refusing to continue."
            ) from None

        if not lock_held:
            raise CommandError(
                "The transaction-scoped production activation lock is no "
                "longer held; refusing to continue."
            )

    def _show_migrations(self, *, stdout=None):
        call_command(
            "showmigrations",
            database="default",
            no_color=True,
            stdout=stdout or self.stdout,
            stderr=self.stderr,
        )

    @staticmethod
    def _migration_plan():
        executor = MigrationExecutor(connections["default"])
        return executor.migration_plan(executor.loader.graph.leaf_nodes())

    def _verify_migration_safety(self, plan):
        pending = {
            (migration.app_label, migration.name)
            for migration, backwards in plan
            if not backwards
        }
        data_affecting = pending & DATA_AFFECTING_MIGRATIONS
        if not data_affecting:
            return

        database = connections["default"]
        tables = set(database.introspection.table_names())
        if (
            ("registrations", "0004_registrationavailability_and_more")
            in data_affecting
            and AVAILABILITY_TABLE in tables
        ):
            raise CommandError(
                "Registration availability table exists while its creating "
                "migration is pending; refusing the inconsistent migration."
            )

        affected_rows = []
        for table in LEGACY_TABLES:
            if table not in tables:
                continue
            quoted_table = database.ops.quote_name(table)
            with database.cursor() as cursor:
                cursor.execute(f"SELECT COUNT(*) FROM {quoted_table}")
                row_count = cursor.fetchone()[0]
            if row_count:
                affected_rows.append(table)

        if affected_rows:
            raise CommandError(
                "Pending legacy Event migrations could remove existing "
                "records or event assignments; refusing to migrate. "
                "Affected tables: " + ", ".join(affected_rows)
            )

    def _activate_registration(
        self,
        *,
        availability_created_by_this_run,
        activation_started_at,
    ):
        if not timezone.is_aware(activation_started_at):
            raise CommandError(
                "The activation start time must be timezone-aware."
            )
        opens_at = activation_started_at.astimezone(IST)
        if REGISTRATION_CLOSES_AT <= opens_at:
            raise CommandError(
                "The requested registration window is no longer valid."
            )

        try:
            with transaction.atomic(using="default"):
                availability = (
                    RegistrationAvailability.objects.using("default")
                    .select_for_update()
                    .get(pk=1)
                )

                if (
                    availability.opens_at is not None
                    or availability.closes_at is not None
                    or availability.is_registration_enabled
                ):
                    return self._report_existing_configuration(availability)

                if not availability_created_by_this_run:
                    raise CommandError(
                        "Registration availability is disabled and empty, "
                        "but its creating migration was not applied by this "
                        "run; refusing to infer that activation is intended."
                    )

                availability.is_registration_enabled = True
                availability.opens_at = opens_at
                availability.closes_at = REGISTRATION_CLOSES_AT
                availability.save(using="default")
                availability.refresh_from_db(using="default")

                verified_now = timezone.now()
                if not is_registration_open(availability, verified_now):
                    raise CommandError(
                        "Registration availability did not verify as open "
                        "after save; the update was rolled back."
                    )
        except RegistrationAvailability.DoesNotExist as exc:
            raise CommandError(
                "The RegistrationAvailability singleton is missing after "
                "migration; registration was not activated."
            ) from exc

        return self._availability_status_line(availability, verified_now)

    def _report_existing_configuration(self, availability):
        now = timezone.now()
        if availability.opens_at is None or availability.closes_at is None:
            raise CommandError(
                "Registration availability is partially configured; "
                "refusing to overwrite it."
            )

        if availability.is_registration_enabled:
            if (
                availability.closes_at != REGISTRATION_CLOSES_AT
                or not is_registration_open(availability, now)
            ):
                raise CommandError(
                    "Registration availability already has a different or "
                    "invalid active window; refusing to overwrite it."
                )
            return (
                "The requested registration window is already active; "
                "its opening time was not reset.\n"
                + self._availability_status_line(availability, now)
            )

        raise CommandError(
            "Registration is manually disabled; existing dates and the "
            "OFF switch were preserved. No activation was performed."
        )

    @staticmethod
    def _availability_status_line(availability, now):
        return (
            "Registration availability:"
            f" enabled={availability.is_registration_enabled}"
            f" opens_at_ist={availability.opens_at.astimezone(IST).isoformat()}"
            f" closes_at_ist={availability.closes_at.astimezone(IST).isoformat()}"
            f" currently_open={is_registration_open(availability, now)}"
        )
