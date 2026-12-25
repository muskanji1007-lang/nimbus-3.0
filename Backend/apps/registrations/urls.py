from django.urls import path

from .views import (
    CreateRegistrationView,
    RequestOTPView,
    ResendOTPView,
    VerifyOTPView,
)

urlpatterns = [
    path(
        "registrations/",
        CreateRegistrationView.as_view(),
        name="registration-create",
    ),
    path(
        "email-verifications/",
        RequestOTPView.as_view(),
        name="email-verification-request",
    ),
    path(
        "email-verifications/resend/",
        ResendOTPView.as_view(),
        name="email-verification-resend",
    ),
    path(
        "email-verifications/verify/",
        VerifyOTPView.as_view(),
        name="email-verification-verify",
    ),
]
