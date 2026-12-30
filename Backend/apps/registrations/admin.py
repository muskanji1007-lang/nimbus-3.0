from django.contrib import admin, messages

from .models import (
    EmailVerificationChallenge,
    PaymentAttempt,
    PaymentConfirmationOutbox,
    PaymentTransaction,
    PaymentWebhookEvent,
    Registration,
    RegistrationAccessGrant,
    RegistrationAvailability,
)
from .services.confirmation_email import queue_confirmation_email_retries

RETRY_CONFIRMATION_EMAIL_PERMISSION = "registrations.retry_confirmation_email"


def _emit_retry_summary(model_admin, request, summary):
    parts = []
    if summary.queued:
        parts.append(f"Queued {summary.queued}")
    if summary.already_sent:
        parts.append(f"Already sent: {summary.already_sent}")
    if summary.in_progress:
        parts.append(f"In progress: {summary.in_progress}")
    if summary.already_queued:
        parts.append(f"Already queued: {summary.already_queued}")
    if summary.no_existing_outbox:
        parts.append(f"No existing outbox: {summary.no_existing_outbox}")
    if summary.ineligible:
        parts.append(f"Ineligible (skipped): {summary.ineligible}")

    if not parts:
        model_admin.message_user(
            request,
            "No registrations selected for confirmation email retry.",
            level=messages.INFO,
        )
        return

    level = messages.SUCCESS if summary.queued and not summary.ineligible else (
        messages.WARNING if summary.ineligible else messages.INFO
    )
    model_admin.message_user(
        request,
        "Confirmation email retry summary — " + ", ".join(parts) + ".",
        level=level,
    )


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
        "full_name",
        "student_number",
        "college_email",
        "phone_number",
        "branch",
        "gender",
        "residence",
        "registered_at",
        "status",
        "confirmation_email_status",
        "confirmation_email_attempts",
        "confirmation_email_last_attempt_at",
        "confirmation_email_sent_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_retry_confirmation_email_permission(self, request):
        return request.user.has_perm(RETRY_CONFIRMATION_EMAIL_PERMISSION)

    @admin.action(
        description="Queue confirmation email retry for eligible confirmed registrations",
        permissions=("retry_confirmation_email",),
    )
    def retry_confirmation_emails(self, request, queryset):
        if not self.has_retry_confirmation_email_permission(request):
            self.message_user(
                request,
                "You do not have permission to retry confirmation emails.",
                level=messages.ERROR,
            )
            return
        summary = queue_confirmation_email_retries(
            queryset.values_list("pk", flat=True)
        )
        _emit_retry_summary(self, request, summary)


@admin.register(EmailVerificationChallenge)
class EmailVerificationChallengeAdmin(admin.ModelAdmin):
    actions = ()
    list_display = (
        "email",
        "purpose",
        "session_id",
        "expires_at",
        "is_verified",
        "attempt_count",
        "resend_count",
        "is_consumed",
    )
    list_filter = ("purpose", "is_verified", "is_consumed")
    search_fields = ("email", "=session_id")
    exclude = ("otp_hash",)
    readonly_fields = (
        "email",
        "purpose",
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

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RegistrationAccessGrant)
class RegistrationAccessGrantAdmin(admin.ModelAdmin):
    actions = ()
    list_display = (
        "grant_id",
        "registration",
        "scope",
        "created_at",
        "expires_at",
        "revoked_at",
        "last_used_at",
    )
    list_filter = ("scope",)
    search_fields = ("=grant_id",)
    exclude = ("token_hash",)
    readonly_fields = (
        "grant_id",
        "registration",
        "scope",
        "created_at",
        "expires_at",
        "revoked_at",
        "last_used_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PaymentAttempt)
class PaymentAttemptAdmin(admin.ModelAdmin):
    actions = ()
    list_display = (
        "attempt_id",
        "registration",
        "amount_paise",
        "currency",
        "mode",
        "status",
        "created_at",
    )
    list_filter = ("status", "mode", "currency")
    search_fields = ("=attempt_id", "idempotency_key", "provider_order_id")
    readonly_fields = (
        "attempt_id",
        "registration",
        "amount_paise",
        "currency",
        "mode",
        "status",
        "idempotency_key",
        "provider_order_id",
        "last_error_code",
        "manual_reconciliation_required",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    actions = ()
    list_display = (
        "transaction_id",
        "payment_attempt",
        "registration",
        "amount_paise",
        "currency",
        "mode",
        "status",
        "is_accepted",
        "is_duplicate_capture",
        "created_at",
    )
    list_filter = ("status", "mode", "is_accepted", "is_duplicate_capture")
    search_fields = ("=transaction_id", "provider_payment_id", "provider_order_id")
    readonly_fields = (
        "transaction_id",
        "payment_attempt",
        "registration",
        "amount_paise",
        "currency",
        "mode",
        "status",
        "provider_status",
        "is_accepted",
        "is_duplicate_capture",
        "last_error_code",
        "captured_at",
        "provider_payment_id",
        "provider_order_id",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PaymentWebhookEvent)
class PaymentWebhookEventAdmin(admin.ModelAdmin):
    actions = ()
    list_display = (
        "event_id",
        "provider_event_id",
        "event_type",
        "processing_status",
        "mode",
        "received_at",
    )
    list_filter = ("processing_status", "mode", "event_type")
    search_fields = (
        "=event_id",
        "provider_event_id",
        "provider_order_id",
        "provider_payment_id",
    )
    exclude = ("processing_claim_token",)
    readonly_fields = (
        "event_id",
        "provider_event_id",
        "event_type",
        "payload_digest",
        "processing_status",
        "processing_lease_expires_at",
        "payment_attempt",
        "provider_order_id",
        "provider_payment_id",
        "last_error_code",
        "mode",
        "received_at",
        "processed_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PaymentConfirmationOutbox)
class PaymentConfirmationOutboxAdmin(admin.ModelAdmin):
    actions = ("retry_confirmation_emails",)
    list_display = (
        "outbox_id",
        "registration",
        "status",
        "attempt_count",
        "attempt_limit",
        "last_attempt_at",
        "next_attempt_at",
        "sent_at",
        "last_error_code",
    )
    list_filter = ("status", "last_error_code")
    search_fields = (
        "=outbox_id",
        "=registration__registration_id",
        "registration__student_number",
        "registration__college_email",
    )
    exclude = ("claim_token",)
    readonly_fields = (
        "outbox_id",
        "registration",
        "payment_transaction",
        "status",
        "attempt_count",
        "attempt_limit",
        "last_attempt_at",
        "next_attempt_at",
        "sent_at",
        "last_error_code",
        "claim_lease_expires_at",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_retry_confirmation_email_permission(self, request):
        return request.user.has_perm(RETRY_CONFIRMATION_EMAIL_PERMISSION)

    @admin.action(
        description="Queue confirmation email retry for selected deliveries",
        permissions=("retry_confirmation_email",),
    )
    def retry_confirmation_emails(self, request, queryset):
        if not self.has_retry_confirmation_email_permission(request):
            self.message_user(
                request,
                "You do not have permission to retry confirmation emails.",
                level=messages.ERROR,
            )
            return
        summary = queue_confirmation_email_retries(
            queryset.values_list("registration_id", flat=True)
        )
        _emit_retry_summary(self, request, summary)
