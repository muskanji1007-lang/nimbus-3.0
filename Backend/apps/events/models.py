from django.db import models
from django.db.models import Q


class Event(models.Model):
    class RegistrationStatus(models.TextChoices):
        DRAFT = "draft", "Draft"
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"
        CANCELLED = "cancelled", "Cancelled"

    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    event_date = models.DateField(null=True, blank=True)
    registration_start = models.DateTimeField(null=True, blank=True)
    registration_end = models.DateTimeField(null=True, blank=True)
    registration_status = models.CharField(
        max_length=10,
        choices=RegistrationStatus.choices,
        default=RegistrationStatus.DRAFT,
    )
    additional_information = models.JSONField(
        blank=True,
        default=dict,
        help_text="Optional event-specific information stored as a JSON object.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-event_date", "name"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(registration_start__isnull=True)
                    | Q(registration_end__isnull=True)
                    | Q(registration_end__gte=models.F("registration_start"))
                ),
                name="event_registration_window_order",
            ),
        ]

    def __str__(self):
        return self.name
