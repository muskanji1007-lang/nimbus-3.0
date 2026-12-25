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


class RegistrationResponseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Registration
        fields = (
            "registration_id",
            "registered_at",
            "status",
            "confirmation_email_status",
        )
