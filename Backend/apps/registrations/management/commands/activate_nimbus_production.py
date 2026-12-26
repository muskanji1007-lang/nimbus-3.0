import os
from datetime import datetime
from zoneinfo import ZoneInfo

from django.core.management import BaseCommand, CommandError, call_command
from django.db import DatabaseError, connections, transaction
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from apps.registrations.models import RegistrationAvailability
from apps.registrations.services.availability import is_registration_open


EXPECTED_HOST_ENV = "NIMBUS_EXPECTED_NEON_HOST"
EXPECTED_DATABASE_ENV = "NIMBUS_EXPECTED_NEON_DATABASE"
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
        self._verify_database_target()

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

        self._verify_migration_safety(plan)
        if options["plan_only"]:
            self.stdout.write(
                self.style.SUCCESS(
                    "Plan-only checks passed; no database changes were made."
                )
            )
            return

        availability_created_by_this_run = any(
            not backwards
            and (migration.app_label, migration.name) == AVAILABILITY_MIGRATION
            for migration, backwards in plan
        )

        try:
            call_command(
                "migrate",
                database="default",
                interactive=False,
                stdout=self.stdout,
                stderr=self.stderr,
            )
        except Exception as exc:
            raise CommandError(
                "Migration failed "
                f"({type(exc).__name__}); registration activation was not attempted."
            ) from None

        if self._migration_plan():
            raise CommandError(
                "Migrations remain pending after migrate; registration "
                "activation was not attempted."
            )

        self._verify_database_target()
        self.stdout.write("Migration status after migrate:")
        self._show_migrations()
        self._activate_registration(
            availability_created_by_this_run=availability_created_by_this_run
        )

    def _verify_database_target(self):
        database = connections["default"]
        validate_neon_database_identity(
            vendor=database.vendor,
            host=database.settings_dict.get("HOST"),
            database_name=database.settings_dict.get("NAME"),
            expected_host=os.environ.get(EXPECTED_HOST_ENV),
            expected_database=os.environ.get(EXPECTED_DATABASE_ENV),
        )

        try:
            database.ensure_connection()
            with database.cursor() as cursor:
                cursor.execute("SELECT current_database(), current_schema()")
                connected_database, schema = cursor.fetchone()
        except DatabaseError as exc:
            raise CommandError(
                "Could not verify the configured Neon database connection "
                f"({type(exc).__name__}); no changes were made."
            ) from None

        if (
            connected_database != database.settings_dict.get("NAME")
            or connected_database
            != os.environ.get(EXPECTED_DATABASE_ENV)
            or schema != "public"
        ):
            raise CommandError(
                "The connected database or schema does not match the "
                "expected Neon target; refusing to continue."
            )

        self.stdout.write(
            self.style.SUCCESS(
                "Connected Neon PostgreSQL target verified; identifiers suppressed."
            )
        )

    def _show_migrations(self):
        call_command(
            "showmigrations",
            database="default",
            no_color=True,
            stdout=self.stdout,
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

    def _activate_registration(self, *, availability_created_by_this_run):
        now = timezone.now().astimezone(IST)
        if not timezone.is_aware(now) or REGISTRATION_CLOSES_AT <= now:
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
                    self._report_existing_configuration(availability)
                    return

                if not availability_created_by_this_run:
                    raise CommandError(
                        "Registration availability is disabled and empty, "
                        "but its creating migration was not applied by this "
                        "run; refusing to infer that activation is intended."
                    )

                availability.is_registration_enabled = True
                availability.opens_at = now
                availability.closes_at = REGISTRATION_CLOSES_AT
                availability.save(using="default")
                availability.refresh_from_db(using="default")
        except RegistrationAvailability.DoesNotExist as exc:
            raise CommandError(
                "The RegistrationAvailability singleton is missing after "
                "migration; registration was not activated."
            ) from exc

        verified_now = timezone.now()
        if not is_registration_open(availability, verified_now):
            raise CommandError(
                "Registration availability did not verify as open after save."
            )

        self._write_availability_status(availability, verified_now)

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
            self.stdout.write(
                "The requested registration window is already active; "
                "its opening time was not reset."
            )
            self._write_availability_status(availability, now)
            return

        self.stdout.write(
            "Registration is manually disabled; existing dates and the "
            "OFF switch were preserved."
        )
        self._write_availability_status(availability, now)

    def _write_availability_status(self, availability, now):
        self.stdout.write(
            "Registration availability:"
            f" enabled={availability.is_registration_enabled}"
            f" opens_at_ist={availability.opens_at.astimezone(IST).isoformat()}"
            f" closes_at_ist={availability.closes_at.astimezone(IST).isoformat()}"
            f" currently_open={is_registration_open(availability, now)}"
        )
