from django.contrib import admin, messages

from .models import EmailVerificationChallenge, Registration
from .services.confirmation_email import PAYMENT_VERIFICATION_UNAVAILABLE_MESSAGE


@admin.register(Registration)
class RegistrationAdmin(admin.ModelAdmin):
    actions = ("retry_confirmation_emails",)
    list_display = (
        "registration_id",
        "event",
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
        "event",
        "branch",
        "residence",
    )
    search_fields = (
        "=registration_id",
        "full_name",
        "student_number",
        "college_email",
        "phone_number",
        "event__name",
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
    list_select_related = ("event",)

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
        "event",
        "email",
        "session_id",
        "expires_at",
        "is_verified",
        "attempt_count",
        "resend_count",
        "is_consumed",
    )
    list_filter = ("event", "is_verified", "is_consumed")
    search_fields = ("email", "=session_id", "event__name")
    exclude = ("otp_hash",)
    readonly_fields = (
        "event",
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
    list_select_related = ("event",)

    def has_add_permission(self, request):
        return False
