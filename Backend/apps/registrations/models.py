import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.contrib.auth.hashers import (
    check_password,
    identify_hasher,
    make_password,
)
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils import timezone

from .email_validation import normalize_akgec_email


class PaymentAttemptQuerySet(models.QuerySet):
    protected_fields = {
        "registration",
        "registration_id",
        "amount_paise",
        "currency",
        "mode",
        "idempotency_key",
        "provider_order_id",
        "manual_reconciliation_required",
    }

    def update(self, **kwargs):
        if self.protected_fields.intersection(kwargs):
            raise ValidationError("Payment attempt snapshots are immutable.")
        if "status" in kwargs:
            raise ValidationError(
                "Payment attempt status changes must use instance save()."
            )
        return super().update(**kwargs)

    def bulk_update(self, objs, fields, **kwargs):
        if self.protected_fields.intersection(fields):
            raise ValidationError("Payment attempt snapshots are immutable.")
        if "status" in fields:
            raise ValidationError(
                "Payment attempt status changes must use instance save()."
            )
        return super().bulk_update(objs, fields, **kwargs)

    def bulk_create(self, objs, **kwargs):
        raise ValidationError(
            "Bulk creation of payment attempts is not supported; use create()."
        )

class PaymentTransactionQuerySet(models.QuerySet):
    protected_fields = {
        "payment_attempt",
        "payment_attempt_id",
        "registration",
        "registration_id",
        "amount_paise",
        "currency",
        "mode",
        "provider_payment_id",
        "provider_order_id",
        "is_accepted",
        "is_duplicate_capture",
        "status",
    }

    def update(self, **kwargs):
        if self.protected_fields.intersection(kwargs):
            raise ValidationError("Payment transaction snapshots are immutable.")
        return super().update(**kwargs)

    def bulk_update(self, objs, fields, **kwargs):
        if self.protected_fields.intersection(fields):
            raise ValidationError("Payment transaction snapshots are immutable.")
        return super().bulk_update(objs, fields, **kwargs)

    def bulk_create(self, objs, **kwargs):
        for obj in objs:
            obj.full_clean(validate_unique=False, validate_constraints=False)
        return super().bulk_create(objs, **kwargs)


class RegistrationAvailability(models.Model):
    id = models.PositiveSmallIntegerField(
        primary_key=True,
        default=1,
        editable=False,
    )
    is_registration_enabled = models.BooleanField(default=False)
    opens_at = models.DateTimeField(null=True, blank=True)
    closes_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(id=1),
                name="registration_availability_singleton",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        is_registration_enabled=False,
                        opens_at__isnull=True,
                        closes_at__isnull=True,
                    )
                    | Q(
                        opens_at__isnull=False,
                        closes_at__isnull=False,
                        closes_at__gt=F("opens_at"),
                    )
                ),
                name="registration_availability_window_valid",
            ),
        ]

    def clean(self):
        super().clean()
        if self.opens_at is None and self.closes_at is None:
            if self.is_registration_enabled:
                raise ValidationError(
                    "Opening and closing dates are required when registration is enabled."
                )
            return
        if self.opens_at is None or self.closes_at is None:
            raise ValidationError(
                "Both opening and closing dates must be configured."
            )
        if not (
            timezone.is_aware(self.opens_at)
            and timezone.is_aware(self.closes_at)
        ):
            raise ValidationError(
                "Opening and closing dates must be timezone-aware."
            )
        if self.closes_at <= self.opens_at:
            raise ValidationError(
                "The closing date must be later than the opening date."
            )

    def save(self, *args, **kwargs):
        if self.pk not in (None, 1):
            raise ValidationError("Only the singleton registration setting is allowed.")
        self.pk = 1
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return "NIMBUS 3.0 registration availability"


class Registration(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        AWAITING_PAYMENT = "awaiting_payment", "Awaiting Payment"
        CONFIRMED = "confirmed", "Confirmed"
        CANCELLED = "cancelled", "Cancelled"

    class ConfirmationEmailStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    registration_id = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False,
    )
    full_name = models.CharField(max_length=150)
    student_number = models.CharField(max_length=50)
    college_email = models.EmailField(max_length=254)
    phone_number = models.CharField(max_length=20)
    branch = models.CharField(max_length=100)
    gender = models.CharField(max_length=50)
    residence = models.CharField(
        max_length=20,
        choices=[
            ("hosteller", "Hosteller"),
            ("day_scholar", "Day Scholar"),
        ],
    )
    registered_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.AWAITING_PAYMENT,
    )
    confirmation_email_status = models.CharField(
        max_length=10,
        choices=ConfirmationEmailStatus.choices,
        default=ConfirmationEmailStatus.PENDING,
    )
    confirmation_email_attempts = models.PositiveIntegerField(default=0)
    confirmation_email_last_attempt_at = models.DateTimeField(
        null=True,
        blank=True,
    )
    confirmation_email_sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-registered_at"]
        constraints = [
            models.UniqueConstraint(
                Lower("college_email"),
                name="uniq_registration_email_ci",
            ),
            models.UniqueConstraint(
                fields=["student_number"],
                name="uniq_registration_student_number",
            ),
        ]

    def save(self, *args, **kwargs):
        try:
            normalized_email = normalize_akgec_email(self.college_email)
        except ValidationError:
            raise
        if normalized_email != self.college_email:
            self.college_email = normalized_email
            update_fields = kwargs.get("update_fields")
            if update_fields is not None:
                kwargs["update_fields"] = set(update_fields) | {"college_email"}
        else:
            self.college_email = normalized_email
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.full_name} - {self.registration_id}"


class EmailVerificationChallenge(models.Model):
    class Purpose(models.TextChoices):
        SIGNUP = "signup", "Signup"
        ACCESS_RECOVERY = "access_recovery", "Access recovery"

    email = models.EmailField(max_length=254)
    purpose = models.CharField(
        max_length=32,
        choices=Purpose.choices,
        default=Purpose.SIGNUP,
    )
    otp_hash = models.CharField(max_length=256)
    session_id = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False,
    )
    expires_at = models.DateTimeField()
    is_verified = models.BooleanField(default=False)
    attempt_count = models.PositiveSmallIntegerField(default=0)
    resend_count = models.PositiveSmallIntegerField(default=0)
    last_sent_at = models.DateTimeField(null=True, blank=True)
    is_consumed = models.BooleanField(default=False)
    consumed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["email", "is_consumed", "last_sent_at"],
                name="challenge_email_cooldown_idx",
            ),
            models.Index(
                fields=["email", "purpose", "is_consumed", "last_sent_at"],
                name="challenge_purpose_cooldown_idx",
            ),
            models.Index(
                fields=["expires_at", "is_consumed"],
                name="challenge_exp_consumed_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(is_consumed=False)
                    | Q(is_verified=True, consumed_at__isnull=False)
                ),
                name="challenge_consumed_verified",
            ),
            models.CheckConstraint(
                condition=Q(
                    purpose__in=(
                        "signup",
                        "access_recovery",
                    )
                ),
                name="challenge_purpose_valid",
            ),
        ]

    def save(self, *args, **kwargs):
        try:
            normalized_email = normalize_akgec_email(self.email)
        except ValidationError:
            raise
        self.email = normalized_email

        if not self.otp_hash:
            raise ValueError("Set a hashed OTP before saving the challenge.")
        try:
            identify_hasher(self.otp_hash)
        except ValueError as exc:
            raise ValueError(
                "The OTP must be hashed with set_otp() before saving."
            ) from exc

        normalized_email = self.email.strip().lower()
        if normalized_email != self.email:
            self.email = normalized_email
            update_fields = kwargs.get("update_fields")
            if update_fields is not None:
                kwargs["update_fields"] = set(update_fields) | {"email"}
        super().save(*args, **kwargs)

    def set_otp(self, otp):
        if not isinstance(otp, str) or not otp:
            raise ValueError("OTP must be a non-empty string.")
        self.otp_hash = make_password(otp)

    def check_otp(self, otp):
        return check_password(otp, self.otp_hash)

    def __str__(self):
        return f"{self.email} - {self.session_id}"


class RegistrationAccessGrant(models.Model):
    class Scope(models.TextChoices):
        REGISTRATION_PAYMENT = "registration_payment", "Registration payment"

    grant_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    registration = models.ForeignKey(
        Registration,
        on_delete=models.CASCADE,
        related_name="access_grants",
    )
    token_hash = models.CharField(max_length=64, unique=True)
    scope = models.CharField(
        max_length=32,
        choices=Scope.choices,
        default=Scope.REGISTRATION_PAYMENT,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["registration", "expires_at"],
                name="access_grant_reg_expiry_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(expires_at__gt=models.F("created_at")),
                name="registration_access_grant_expiry_after_creation",
            ),
            models.CheckConstraint(
                condition=Q(scope="registration_payment"),
                name="registration_access_grant_scope",
            ),
        ]

    def __str__(self):
        return f"{self.grant_id} - {self.scope}"

    def clean(self):
        super().clean()
        if self._state.adding and self.expires_at and self.expires_at <= timezone.now():
            raise ValidationError({"expires_at": "Expiry must be in the future."})
        if self.created_at and self.expires_at and self.expires_at <= self.created_at:
            raise ValidationError({"expires_at": "Expiry must be later than creation."})

    def save(self, *args, **kwargs):
        if self._state.adding:
            self.full_clean()
        elif not kwargs.get("update_fields") or "expires_at" in kwargs["update_fields"] or "scope" in kwargs["update_fields"]:
            self.full_clean()
        super().save(*args, **kwargs)


class PaymentAttempt(models.Model):
    class Status(models.TextChoices):
        CREATED = "created", "Created"
        ORDER_CREATED = "order_created", "Order created"
        PENDING = "pending", "Pending"
        RECONCILIATION_REQUIRED = (
            "reconciliation_required",
            "Reconciliation required",
        )
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"
        EXPIRED = "expired", "Expired"

    ACTIVE_STATUSES = (
        Status.CREATED,
        Status.ORDER_CREATED,
        Status.PENDING,
        Status.RECONCILIATION_REQUIRED,
        Status.PAID,
    )

    ALLOWED_STATUS_TRANSITIONS = {
        Status.CREATED: frozenset(
            {
                Status.ORDER_CREATED,
                Status.PENDING,
                Status.RECONCILIATION_REQUIRED,
                Status.FAILED,
                Status.CANCELLED,
                Status.EXPIRED,
            }
        ),
        Status.ORDER_CREATED: frozenset(
            {
                Status.PENDING,
                Status.RECONCILIATION_REQUIRED,
                Status.PAID,
                Status.FAILED,
                Status.CANCELLED,
                Status.EXPIRED,
            }
        ),
        Status.PENDING: frozenset(
            {
                Status.RECONCILIATION_REQUIRED,
                Status.PAID,
                Status.FAILED,
                Status.CANCELLED,
                Status.EXPIRED,
            }
        ),
        Status.RECONCILIATION_REQUIRED: frozenset(
            {
                Status.ORDER_CREATED,
                Status.PAID,
                Status.FAILED,
                Status.CANCELLED,
                Status.EXPIRED,
            }
        ),
        Status.PAID: frozenset(),
        Status.FAILED: frozenset({Status.PAID}),
        # A provider can report a genuine capture after a local terminal
        # decision. Preserve it for reconciliation without accepting it.
        Status.CANCELLED: frozenset({Status.RECONCILIATION_REQUIRED}),
        Status.EXPIRED: frozenset({Status.RECONCILIATION_REQUIRED}),
    }

    class Mode(models.TextChoices):
        TEST = "test", "Test"
        LIVE = "live", "Live"

    attempt_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    registration = models.ForeignKey(
        Registration,
        on_delete=models.PROTECT,
        related_name="payment_attempts",
    )
    amount_paise = models.PositiveIntegerField(default=9900)
    currency = models.CharField(max_length=3, default="INR")
    mode = models.CharField(
        max_length=8,
        choices=Mode.choices,
        default=Mode.TEST,
    )
    status = models.CharField(
        max_length=32,
        choices=Status.choices,
        default=Status.CREATED,
    )
    idempotency_key = models.CharField(max_length=64)
    provider_order_id = models.CharField(
        max_length=64,
        unique=True,
        null=True,
        blank=True,
    )
    last_error_code = models.CharField(max_length=64, blank=True, default="")
    manual_reconciliation_required = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        base_manager_name = "objects"
        constraints = [
            models.UniqueConstraint(
                fields=["registration", "idempotency_key"],
                name="uniq_payment_attempt_idempotency",
            ),
            models.UniqueConstraint(
                fields=["registration"],
                condition=Q(
                    status__in=(
                        "created",
                        "order_created",
                        "pending",
                        "paid",
                    )
                ),
                name="uniq_active_payment_attempt_per_reg",
            ),
            models.CheckConstraint(
                condition=Q(amount_paise__gt=0),
                name="payment_attempt_amount_positive",
            ),
            models.CheckConstraint(
                condition=Q(currency="INR"),
                name="payment_attempt_currency_inr",
            ),
            models.CheckConstraint(
                condition=Q(mode__in=("test", "live")),
                name="payment_attempt_mode_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    status__in=(
                        "created",
                        "order_created",
                        "pending",
                        "reconciliation_required",
                        "paid",
                        "failed",
                        "cancelled",
                        "expired",
                    )
                ),
                name="payment_attempt_status_valid",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(status="order_created")
                    | (
                        Q(provider_order_id__isnull=False)
                        & ~Q(provider_order_id="")
                    )
                ),
                name="payment_attempt_order_created_requires_provider_id",
            ),
        ]

    objects = PaymentAttemptQuerySet.as_manager()

    def save(self, *args, **kwargs):
        if self._state.adding:
            if self.status != self.Status.CREATED:
                raise ValidationError(
                    "A new payment attempt must start with status created."
                )
            if self.manual_reconciliation_required:
                raise ValidationError(
                    "Manual reconciliation can only be required by settlement."
                )
            self.amount_paise = settings.NIMBUS_REGISTRATION_FEE_PAISE
            self.currency = settings.NIMBUS_PAYMENT_CURRENCY
            self.mode = settings.RAZORPAY_MODE
        else:
            previous = type(self).objects.only(
                "registration_id",
                "amount_paise",
                "currency",
                "mode",
                "idempotency_key",
                "provider_order_id",
                "status",
                "manual_reconciliation_required",
            ).get(pk=self.pk)
            if any(
                getattr(previous, field) != getattr(self, field)
                for field in (
                    "registration_id",
                    "amount_paise",
                    "currency",
                    "mode",
                    "idempotency_key",
                )
            ):
                raise ValidationError("Payment attempt snapshots are immutable.")
            if (
                previous.provider_order_id
                and previous.provider_order_id != self.provider_order_id
            ):
                raise ValidationError(
                    "Payment attempt provider order ID is immutable."
                )
            if previous.status != self.status:
                allowed = self.ALLOWED_STATUS_TRANSITIONS.get(
                    previous.status,
                    frozenset(),
                )
                if self.status not in allowed:
                    raise ValidationError(
                        f"Invalid payment attempt transition from "
                        f"{previous.status} to {self.status}."
                    )
            if previous.manual_reconciliation_required:
                if not self.manual_reconciliation_required:
                    raise ValidationError(
                        "The manual reconciliation requirement cannot be cleared."
                    )
            elif self.manual_reconciliation_required and not (
                previous.status in {self.Status.CANCELLED, self.Status.EXPIRED}
                and self.status == self.Status.RECONCILIATION_REQUIRED
            ):
                raise ValidationError(
                    "Manual reconciliation is reserved for captured cancelled "
                    "or expired attempts."
                )
        if self.status == self.Status.ORDER_CREATED and not self.provider_order_id:
            raise ValidationError(
                "A provider order ID is required when status is order_created."
            )
        self.full_clean(validate_unique=False, validate_constraints=False)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.attempt_id} - {self.status}"


class PaymentTransaction(models.Model):
    class Status(models.TextChoices):
        AUTHORIZED = "authorized", "Authorized"
        CAPTURED = "captured", "Captured"
        FAILED = "failed", "Failed"
        REFUNDED = "refunded", "Refunded"

    transaction_id = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False,
    )
    payment_attempt = models.ForeignKey(
        PaymentAttempt,
        on_delete=models.PROTECT,
        related_name="transactions",
    )
    registration = models.ForeignKey(
        Registration,
        on_delete=models.PROTECT,
        related_name="payment_transactions",
    )
    amount_paise = models.PositiveIntegerField()
    currency = models.CharField(max_length=3)
    mode = models.CharField(max_length=8, choices=PaymentAttempt.Mode.choices)
    status = models.CharField(max_length=32, choices=Status.choices)
    provider_payment_id = models.CharField(
        max_length=64,
        unique=True,
        null=True,
        blank=True,
    )
    provider_order_id = models.CharField(max_length=64, blank=True, default="")
    provider_status = models.CharField(max_length=32, blank=True, default="")
    is_accepted = models.BooleanField(default=False)
    is_duplicate_capture = models.BooleanField(default=False)
    last_error_code = models.CharField(max_length=64, blank=True, default="")
    captured_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        base_manager_name = "objects"
        constraints = [
            models.UniqueConstraint(
                fields=["registration"],
                condition=Q(is_accepted=True),
                name="uniq_accepted_payment_per_reg",
            ),
            models.CheckConstraint(
                condition=Q(amount_paise__gt=0),
                name="payment_transaction_amount_positive",
            ),
            models.CheckConstraint(
                condition=Q(currency="INR"),
                name="payment_transaction_currency_inr",
            ),
            models.CheckConstraint(
                condition=Q(mode__in=("test", "live")),
                name="payment_transaction_mode_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    status__in=(
                        "authorized",
                        "captured",
                        "failed",
                        "refunded",
                    )
                ),
                name="payment_transaction_status_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(is_accepted=False)
                    | Q(status="captured", is_duplicate_capture=False)
                ),
                name="payment_transaction_accepted_requires_captured",
            ),
            models.CheckConstraint(
                condition=(
                    Q(is_duplicate_capture=False)
                    | Q(status="captured", is_accepted=False)
                ),
                name="payment_transaction_duplicate_requires_captured_unaccepted",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(is_accepted=True)
                    | (
                        Q(provider_payment_id__isnull=False)
                        & ~Q(provider_payment_id="")
                    )
                ),
                name="payment_transaction_accepted_requires_payment_id",
            ),
        ]

    objects = PaymentTransactionQuerySet.as_manager()

    def __str__(self):
        return f"{self.transaction_id} - {self.status}"

    def clean(self):
        super().clean()
        if not self.payment_attempt_id:
            return
        attempt = self.payment_attempt
        errors = {}
        if self.registration_id and self.registration_id != attempt.registration_id:
            errors["registration"] = "Must match the payment attempt registration."
        if self.amount_paise != attempt.amount_paise:
            errors["amount_paise"] = "Must match the payment attempt snapshot."
        if self.currency != attempt.currency:
            errors["currency"] = "Must match the payment attempt snapshot."
        if self.mode != attempt.mode:
            errors["mode"] = "Must match the payment attempt snapshot."
        if (
            self.provider_order_id
            and attempt.provider_order_id
            and self.provider_order_id != attempt.provider_order_id
        ):
            errors["provider_order_id"] = "Must match the payment attempt order ID."
        if self.is_accepted and self.status != self.Status.CAPTURED:
            errors["is_accepted"] = "Only captured transactions can be accepted."
        if self.is_accepted and self.is_duplicate_capture:
            errors["is_duplicate_capture"] = (
                "Accepted transactions cannot be flagged as duplicate captures."
            )
        if self.is_accepted and not self.provider_payment_id:
            errors["provider_payment_id"] = (
                "Accepted transactions require a provider payment ID."
            )
        if self.is_duplicate_capture and self.status != self.Status.CAPTURED:
            errors["is_duplicate_capture"] = (
                "Only captured transactions can be flagged as duplicate captures."
            )
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            previous = type(self).objects.only(
                "payment_attempt_id",
                "registration_id",
                "amount_paise",
                "currency",
                "mode",
                "provider_payment_id",
                "provider_order_id",
                "status",
                "is_accepted",
                "is_duplicate_capture",
            ).get(pk=self.pk)
            if any(
                getattr(previous, field) != getattr(self, field)
                for field in (
                    "payment_attempt_id",
                    "registration_id",
                    "amount_paise",
                    "currency",
                    "mode",
                )
            ):
                raise ValidationError(
                    "Payment transaction snapshots are immutable."
                )
            if (
                previous.provider_payment_id
                and previous.provider_payment_id != self.provider_payment_id
            ):
                raise ValidationError(
                    "Payment transaction provider payment ID is immutable."
                )
            if (
                previous.provider_order_id
                and previous.provider_order_id != self.provider_order_id
            ):
                raise ValidationError(
                    "Payment transaction provider order ID is immutable."
                )
            if previous.is_accepted and not self.is_accepted:
                raise ValidationError(
                    "An accepted payment transaction cannot be unaccepted."
                )
            if (
                previous.is_duplicate_capture
                and not self.is_duplicate_capture
            ):
                raise ValidationError(
                    "A duplicate capture flag cannot be cleared."
                )
            if (
                previous.status == self.Status.CAPTURED
                and self.status in {self.Status.AUTHORIZED, self.Status.FAILED}
            ):
                raise ValidationError(
                    "A captured transaction cannot be downgraded."
                )
            if (
                previous.status == self.Status.FAILED
                and self.status == self.Status.AUTHORIZED
            ):
                raise ValidationError(
                    "A failed transaction cannot revert to authorized."
                )
        self.full_clean(validate_unique=False, validate_constraints=False)
        super().save(*args, **kwargs)



class PaymentWebhookEvent(models.Model):
    class ProcessingStatus(models.TextChoices):
        RECEIVED = "received", "Received"
        PROCESSED = "processed", "Processed"
        IGNORED = "ignored", "Ignored"
        FAILED = "failed", "Failed"

    event_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    provider_event_id = models.CharField(max_length=128, unique=True)
    event_type = models.CharField(max_length=100)
    payload_digest = models.CharField(max_length=64)
    processing_status = models.CharField(
        max_length=32,
        choices=ProcessingStatus.choices,
        default=ProcessingStatus.RECEIVED,
    )
    processing_claim_token = models.UUIDField(null=True, blank=True)
    processing_lease_expires_at = models.DateTimeField(null=True, blank=True)
    payment_attempt = models.ForeignKey(
        PaymentAttempt,
        on_delete=models.SET_NULL,
        related_name="webhook_events",
        null=True,
        blank=True,
    )
    provider_order_id = models.CharField(max_length=64, blank=True, default="")
    provider_payment_id = models.CharField(max_length=64, blank=True, default="")
    last_error_code = models.CharField(max_length=64, blank=True, default="")
    mode = models.CharField(max_length=8, choices=PaymentAttempt.Mode.choices)
    received_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-received_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(mode__in=("test", "live")),
                name="payment_webhook_mode_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    processing_status__in=(
                        "received",
                        "processed",
                        "ignored",
                        "failed",
                    )
                ),
                name="payment_webhook_status_valid",
            ),
        ]

    def __str__(self):
        return f"{self.provider_event_id} - {self.event_type}"


class PaymentConfirmationOutbox(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    outbox_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    registration = models.OneToOneField(
        Registration,
        on_delete=models.PROTECT,
        related_name="confirmation_email_outbox",
    )
    payment_transaction = models.OneToOneField(
        PaymentTransaction,
        on_delete=models.PROTECT,
        related_name="confirmation_email_outbox",
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
    )
    attempt_count = models.PositiveIntegerField(default=0)
    attempt_limit = models.PositiveIntegerField(default=5)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    last_error_code = models.CharField(max_length=64, blank=True, default="")
    claim_token = models.UUIDField(null=True, blank=True)
    claim_lease_expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        permissions = [
            (
                "retry_confirmation_email",
                "Can retry payment confirmation emails",
            ),
        ]
        indexes = [
            models.Index(
                fields=["status", "next_attempt_at"],
                name="confirm_outbox_due_idx",
            ),
            models.Index(
                fields=["status", "claim_lease_expires_at"],
                name="confirm_outbox_lease_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    status__in=("pending", "processing", "sent", "failed")
                ),
                name="confirmation_outbox_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(attempt_limit__gt=0),
                name="confirmation_outbox_attempt_limit_positive",
            ),
            models.CheckConstraint(
                condition=~Q(status="sent") | Q(sent_at__isnull=False),
                name="confirmation_outbox_sent_requires_sent_at",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(status="processing")
                    | (
                        Q(claim_token__isnull=False)
                        & Q(claim_lease_expires_at__isnull=False)
                    )
                ),
                name="confirmation_outbox_processing_requires_lease",
            ),
        ]

    def clean(self):
        super().clean()
        if (
            self.payment_transaction_id
            and self.registration_id
            and self.payment_transaction.registration_id != self.registration_id
        ):
            raise ValidationError(
                {
                    "payment_transaction": (
                        "Must belong to the same registration as the outbox entry."
                    )
                }
            )

    def __str__(self):
        return f"{self.outbox_id} - {self.status}"
