from rest_framework import serializers
from django.core.exceptions import ValidationError as DjangoValidationError

from .email_validation import normalize_akgec_email
from .models import Registration


class RequestOTPSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)

    def validate_email(self, value):
        try:
            return normalize_akgec_email(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc


class VerificationSessionSerializer(serializers.Serializer):
    verification_session_id = serializers.UUIDField()


class VerifyOTPSerializer(VerificationSessionSerializer):
    otp = serializers.RegexField(
        regex=r"^[0-9]{6}$",
        max_length=6,
        min_length=6,
        trim_whitespace=False,
        write_only=True,
    )


class RegistrationCreateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=150)
    student_number = serializers.CharField(max_length=50)
    college_email = serializers.EmailField(max_length=254)
    phone_number = serializers.CharField(max_length=20)
    branch = serializers.CharField(max_length=100)
    gender = serializers.CharField(max_length=50)
    residence = serializers.ChoiceField(
        choices=Registration._meta.get_field("residence").choices,
    )
    verification_session_id = serializers.UUIDField(write_only=True)

    def validate_college_email(self, value):
        try:
            return normalize_akgec_email(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc


class IssueRegistrationAccessSerializer(serializers.Serializer):
    verification_session_id = serializers.UUIDField()


class VerifyPaymentSerializer(serializers.Serializer):
    razorpay_order_id = serializers.RegexField(
        regex=r"^order_[A-Za-z0-9]{1,58}$",
        max_length=64,
        trim_whitespace=False,
    )
    razorpay_payment_id = serializers.RegexField(
        regex=r"^pay_[A-Za-z0-9]{1,58}$",
        max_length=64,
        trim_whitespace=False,
    )
    razorpay_signature = serializers.RegexField(
        regex=r"^[0-9a-f]{64}$",
        max_length=64,
        min_length=64,
        trim_whitespace=False,
        write_only=True,
    )


class RegistrationResponseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Registration
        fields = (
            "registration_id",
            "registered_at",
            "status",
            "confirmation_email_status",
        )
