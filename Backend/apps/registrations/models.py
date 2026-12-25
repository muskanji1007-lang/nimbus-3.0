import uuid

from django.core.exceptions import ValidationError
from django.contrib.auth.hashers import (
    check_password,
    identify_hasher,
    make_password,
)
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from apps.events.models import Event

from .email_validation import normalize_akgec_email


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
    event = models.ForeignKey(
        Event,
        on_delete=models.PROTECT,
        related_name="registrations",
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
                "event",
                name="uniq_reg_event_email_ci",
            ),
            models.UniqueConstraint(
                fields=["event", "student_number"],
                name="uniq_reg_event_student_no",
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
    event = models.ForeignKey(
        Event,
        on_delete=models.PROTECT,
        related_name="email_verification_challenges",
    )
    email = models.EmailField(max_length=254)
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
                fields=["event", "email"],
                name="challenge_event_email_idx",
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
