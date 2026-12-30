from django.db import migrations, models


def reject_unsafe_rollback(apps, schema_editor):
    PaymentAttempt = apps.get_model("registrations", "PaymentAttempt")
    has_manual_cases = PaymentAttempt.objects.using(
        schema_editor.connection.alias
    ).filter(manual_reconciliation_required=True).exists()
    if has_manual_cases:
        raise RuntimeError(
            "Cannot reverse registrations.0010 while manual-reconciliation "
            "payment attempts exist. The marker prevents later automatic "
            "acceptance of captured payments; resolve those cases explicitly "
            "before retrying the rollback."
        )


class Migration(migrations.Migration):

    dependencies = [
        ("registrations", "0009_paymentattempt_phase4b_settlement"),
    ]

    operations = [
        migrations.AddField(
            model_name="paymentattempt",
            name="manual_reconciliation_required",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(migrations.RunPython.noop, reject_unsafe_rollback),
    ]
