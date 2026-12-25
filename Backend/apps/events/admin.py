from django.contrib import admin

from .models import Event


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "event_date",
        "registration_start",
        "registration_end",
        "registration_status",
    )
    list_filter = ("registration_status",)
    search_fields = ("name", "description")
    ordering = ("-event_date", "name")
