from django.contrib import admin, messages

from .models import (
    EmailVerificationChallenge,
    Registration,
    RegistrationAvailability,
)
from .services.confirmation_email import PAYMENT_VERIFICATION_UNAVAILABLE_MESSAGE


@admin.register(RegistrationAvailability)
class RegistrationAvailabilityAdmin(admin.ModelAdmin):
    list_display = (
        "is_registration_enabled",
        "opens_at",
        "closes_at",
    )
    fields = (
        "is_registration_enabled",
        "opens_at",
        "closes_at",
    )

    def get_queryset(self, request):
        return super().get_queryset(request).filter(pk=1)

    def has_add_permission(self, request):
        return not RegistrationAvailability.objects.filter(pk=1).exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return obj is None or obj.pk == 1

    def save_model(self, request, obj, form, change):
        obj.pk = 1
        super().save_model(request, obj, form, change)


@admin.register(Registration)
class RegistrationAdmin(admin.ModelAdmin):
    actions = ("retry_confirmation_emails",)
    list_display = (
        "registration_id",
        "full_name",
        "student_number",
        "college_email",
        "registered_at",
        "status",
        "confirmation_email_status",
        "confirmation_email_attempts",
    )
    list_filter = (
        "status",
        "confirmation_email_status",
        "branch",
        "residence",
    )
    search_fields = (
        "=registration_id",
        "full_name",
        "student_number",
        "college_email",
        "phone_number",
    )
    readonly_fields = (
        "registration_id",
        "registered_at",
        "status",
        "confirmation_email_status",
        "confirmation_email_attempts",
        "confirmation_email_last_attempt_at",
        "confirmation_email_sent_at",
    )
    @admin.action(
        description="Retry confirmation emails (disabled until payment verification)"
    )
    def retry_confirmation_emails(self, request, queryset):
        self.message_user(
            request,
            PAYMENT_VERIFICATION_UNAVAILABLE_MESSAGE,
            level=messages.WARNING,
        )


@admin.register(EmailVerificationChallenge)
class EmailVerificationChallengeAdmin(admin.ModelAdmin):
    list_display = (
        "email",
        "session_id",
        "expires_at",
        "is_verified",
        "attempt_count",
        "resend_count",
        "is_consumed",
    )
    list_filter = ("is_verified", "is_consumed")
    search_fields = ("email", "=session_id")
    exclude = ("otp_hash",)
    readonly_fields = (
        "email",
        "session_id",
        "expires_at",
        "is_verified",
        "attempt_count",
        "resend_count",
        "last_sent_at",
        "is_consumed",
        "consumed_at",
        "created_at",
    )

    def has_add_permission(self, request):
        return False
