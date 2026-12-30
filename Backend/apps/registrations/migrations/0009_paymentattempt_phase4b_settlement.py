"""
Migration 0009 – Phase 4b late-capture settlement fix.

Two changes:

1. ``uniq_active_payment_attempt_per_reg`` – remove ``reconciliation_required``
   from the partial-unique condition.

   The constraint previously prevented two attempts from simultaneously being
   in any of {created, order_created, pending, reconciliation_required, paid}.
   But the late-capture settlement path now needs to displace a competing
   ORDER_CREATED attempt to RECONCILIATION_REQUIRED while the winning attempt
   transitions from FAILED to PAID, which would momentarily create two
   "active" rows under the old definition.

   The revised constraint covers only {created, order_created, pending, paid}.
   ``reconciliation_required`` acts as a holding state for unresolved provider
   orders; multiple such attempts can coexist without breaking settlement
   integrity.  The Python-layer ACTIVE_STATUSES set still includes
   reconciliation_required so the orders service continues to block new order
   creation while any such attempt is outstanding.

2. ``ALLOWED_STATUS_TRANSITIONS`` for ORDER_CREATED now includes
   RECONCILIATION_REQUIRED (pure Python change, no DB migration needed for
   that part, but the migration is the natural home for this documentation).
"""

from django.db import migrations, models


def reject_unsafe_rollback(apps, schema_editor):
    """Guard against rolling back when there are multiple active attempts.

    After this migration the unique constraint no longer prevents multiple
    active attempts (of different types).  Reversing the migration while such
    rows exist would cause a constraint violation on the broader old index.
    """
    PaymentAttempt = apps.get_model("registrations", "PaymentAttempt")
    qs = PaymentAttempt.objects.using(schema_editor.connection.alias)

    # Collect registrations with more than one attempt in the old "active" set.
    from django.db.models import Count
    conflicts = (
        qs.filter(
            status__in=(
                "created",
                "order_created",
                "pending",
                "reconciliation_required",
                "paid",
            )
        )
        .values("registration_id")
        .annotate(n=Count("pk"))
        .filter(n__gt=1)
    )
    if conflicts.exists():
        raise RuntimeError(
            "Cannot reverse registrations.0009: one or more registrations have "
            "multiple active payment attempts (including reconciliation_required). "
            "The previous migration's narrower constraint would be violated. "
            "Resolve those attempts manually before retrying the rollback."
        )


class Migration(migrations.Migration):

    dependencies = [
        ("registrations", "0008_paymenttransaction_phase4_guards"),
    ]

    operations = [
        # Drop the old constraint that included reconciliation_required.
        migrations.RemoveConstraint(
            model_name="paymentattempt",
            name="uniq_active_payment_attempt_per_reg",
        ),
        # Re-add without reconciliation_required in the condition.
        migrations.AddConstraint(
            model_name="paymentattempt",
            constraint=models.UniqueConstraint(
                condition=models.Q(
                    status__in=(
                        "created",
                        "order_created",
                        "pending",
                        "paid",
                    )
                ),
                fields=("registration",),
                name="uniq_active_payment_attempt_per_reg",
            ),
        ),
        # Reverse guard: refuse rollback when multiple active attempts exist.
        migrations.RunPython(migrations.RunPython.noop, reject_unsafe_rollback),
    ]
