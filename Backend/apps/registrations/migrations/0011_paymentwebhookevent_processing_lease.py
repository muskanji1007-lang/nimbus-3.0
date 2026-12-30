from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("registrations", "0010_paymentattempt_manual_reconciliation"),
    ]

    operations = [
        migrations.AddField(
            model_name="paymentwebhookevent",
            name="processing_claim_token",
            field=models.UUIDField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="paymentwebhookevent",
            name="processing_lease_expires_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
