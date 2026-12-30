from django.core.management.base import BaseCommand, CommandError

from apps.registrations.services.confirmation_email import (
    count_due_confirmation_emails,
    process_confirmation_emails,
)


class Command(BaseCommand):
    help = "Claim and deliver due payment confirmation emails from the outbox."

    def add_arguments(self, parser):
        parser.add_argument(
            "--limit",
            type=int,
            default=25,
            help="Maximum number of confirmation emails to process (default: 25).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report the number of due deliveries without claiming or sending.",
        )

    def handle(self, *args, **options):
        limit = options["limit"]
        if limit <= 0:
            raise CommandError("--limit must be a positive integer.")

        if options["dry_run"]:
            due_count = count_due_confirmation_emails()
            self.stdout.write(f"Due confirmation emails: {due_count}")
            return

        result = process_confirmation_emails(limit=limit)
        self.stdout.write(
            f"processed={result.processed} "
            f"sent={result.sent} "
            f"retried={result.retried} "
            f"failed={result.failed} "
            f"fenced={result.fenced}"
        )
