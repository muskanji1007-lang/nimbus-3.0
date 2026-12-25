from django.utils import timezone

from ..models import RegistrationAvailability


def lock_registration_availability():
    return (
        RegistrationAvailability.objects.select_for_update()
        .filter(pk=1)
        .first()
    )


def is_registration_open(availability, now=None):
    if availability is None:
        return False

    now = now or timezone.now()
    if (
        not availability.is_registration_enabled
        or availability.opens_at is None
        or availability.closes_at is None
        or not timezone.is_aware(availability.opens_at)
        or not timezone.is_aware(availability.closes_at)
        or availability.closes_at <= availability.opens_at
    ):
        return False

    return availability.opens_at <= now <= availability.closes_at
