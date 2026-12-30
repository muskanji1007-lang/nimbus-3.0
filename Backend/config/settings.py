import os
from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

from .email import validate_email_backend_configuration
from .payments import validate_payment_configuration


BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DEBUG=(bool, False),
)

ENV_FILE = BASE_DIR / ".env"
if os.environ.get("NIMBUS_SKIP_DOTENV") != "1" and ENV_FILE.exists():
    environ.Env.read_env(ENV_FILE)

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    raise ImproperlyConfigured("Set the DJANGO_SECRET_KEY environment variable")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env.list(
    "DJANGO_ALLOWED_HOSTS",
    default=["localhost", "127.0.0.1"],
)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "corsheaders",
    "anymail",
    "apps.events.apps.EventsConfig",
    "apps.registrations.apps.RegistrationsConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

CORS_ALLOWED_ORIGINS = env.list(
    "CORS_ALLOWED_ORIGINS",
    default=["https://nimbus-30.vercel.app"],
)

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": env.db("DATABASE_URL"),
}

EMAIL_BACKEND = env(
    "EMAIL_BACKEND",
    default="django.core.mail.backends.console.EmailBackend",
)
EMAIL_HOST = env("EMAIL_HOST", default="")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=False)
EMAIL_USE_SSL = env.bool("EMAIL_USE_SSL", default=False)
EMAIL_TIMEOUT = env.int("EMAIL_TIMEOUT", default=10)
DEFAULT_FROM_EMAIL = env(
    "DEFAULT_FROM_EMAIL",
    default="webmaster@localhost",
)
CONFIRMATION_EMAIL_MAX_ATTEMPTS = env.int(
    "CONFIRMATION_EMAIL_MAX_ATTEMPTS",
    default=5,
)
CONFIRMATION_EMAIL_RETRY_BASE_SECONDS = env.int(
    "CONFIRMATION_EMAIL_RETRY_BASE_SECONDS",
    default=60,
)
CONFIRMATION_EMAIL_RETRY_MAX_SECONDS = env.int(
    "CONFIRMATION_EMAIL_RETRY_MAX_SECONDS",
    default=3600,
)
CONFIRMATION_EMAIL_LEASE_SECONDS = env.int(
    "CONFIRMATION_EMAIL_LEASE_SECONDS",
    default=120,
)
if (
    min(
        CONFIRMATION_EMAIL_MAX_ATTEMPTS,
        CONFIRMATION_EMAIL_RETRY_BASE_SECONDS,
        CONFIRMATION_EMAIL_RETRY_MAX_SECONDS,
        CONFIRMATION_EMAIL_LEASE_SECONDS,
    )
    <= 0
):
    raise ImproperlyConfigured(
        "Confirmation email retry and lease settings must be positive"
    )
if CONFIRMATION_EMAIL_RETRY_MAX_SECONDS < CONFIRMATION_EMAIL_RETRY_BASE_SECONDS:
    raise ImproperlyConfigured(
        "CONFIRMATION_EMAIL_RETRY_MAX_SECONDS must be >= CONFIRMATION_EMAIL_RETRY_BASE_SECONDS"
    )
BREVO_API_KEY = env("BREVO_API_KEY", default="")
ANYMAIL = {
    "BREVO_API_KEY": BREVO_API_KEY,
    "REQUESTS_TIMEOUT": EMAIL_TIMEOUT,
    "DEBUG_API_REQUESTS": False,
}

OTP_EXPIRY_SECONDS = env.int("OTP_EXPIRY_SECONDS", default=300)
OTP_RESEND_COOLDOWN_SECONDS = env.int(
    "OTP_RESEND_COOLDOWN_SECONDS",
    default=60,
)
OTP_MAX_ATTEMPTS = env.int("OTP_MAX_ATTEMPTS", default=5)

if EMAIL_USE_TLS and EMAIL_USE_SSL:
    raise ImproperlyConfigured("EMAIL_USE_TLS and EMAIL_USE_SSL cannot both be enabled")

validate_email_backend_configuration(
    debug=DEBUG,
    backend=EMAIL_BACKEND,
    host=EMAIL_HOST,
    username=EMAIL_HOST_USER,
    password=EMAIL_HOST_PASSWORD,
    use_tls=EMAIL_USE_TLS,
    use_ssl=EMAIL_USE_SSL,
    brevo_api_key=BREVO_API_KEY,
    default_from_email=DEFAULT_FROM_EMAIL,
)

REGISTRATION_ACCESS_GRANT_EXPIRY_SECONDS = env.int(
    "REGISTRATION_ACCESS_GRANT_EXPIRY_SECONDS",
    default=900,
)
REGISTRATION_ACCESS_SERVER_TOKEN = os.environ.get(
    "REGISTRATION_ACCESS_SERVER_TOKEN",
    "",
)
if not DEBUG and not REGISTRATION_ACCESS_SERVER_TOKEN:
    raise ImproperlyConfigured(
        "REGISTRATION_ACCESS_SERVER_TOKEN is required when DEBUG is False"
    )

if min(OTP_EXPIRY_SECONDS, OTP_RESEND_COOLDOWN_SECONDS, OTP_MAX_ATTEMPTS) <= 0:
    raise ImproperlyConfigured("OTP expiry, cooldown, and attempt limits must be positive")
if REGISTRATION_ACCESS_GRANT_EXPIRY_SECONDS <= 0:
    raise ImproperlyConfigured(
        "Registration access grant expiry must be positive"
    )

NIMBUS_REGISTRATION_FEE_PAISE = env.int(
    "NIMBUS_REGISTRATION_FEE_PAISE",
    default=9900,
)
NIMBUS_PAYMENT_CURRENCY = env("NIMBUS_PAYMENT_CURRENCY", default="INR")
RAZORPAY_MODE = env("RAZORPAY_MODE", default="test")
RAZORPAY_KEY_ID = os.environ.get("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.environ.get("RAZORPAY_KEY_SECRET", "")
RAZORPAY_WEBHOOK_SECRET = os.environ.get("RAZORPAY_WEBHOOK_SECRET", "")
RAZORPAY_CONNECT_TIMEOUT_SECONDS = env.int(
    "RAZORPAY_CONNECT_TIMEOUT_SECONDS",
    default=5,
)
RAZORPAY_READ_TIMEOUT_SECONDS = env.int(
    "RAZORPAY_READ_TIMEOUT_SECONDS",
    default=15,
)
if min(RAZORPAY_CONNECT_TIMEOUT_SECONDS, RAZORPAY_READ_TIMEOUT_SECONDS) <= 0:
    raise ImproperlyConfigured(
        "Razorpay connect and read timeouts must be positive"
    )

validate_payment_configuration(
    debug=DEBUG,
    fee_paise=NIMBUS_REGISTRATION_FEE_PAISE,
    currency=NIMBUS_PAYMENT_CURRENCY,
    mode=RAZORPAY_MODE,
    key_id=RAZORPAY_KEY_ID,
    key_secret=RAZORPAY_KEY_SECRET,
    webhook_secret=RAZORPAY_WEBHOOK_SECRET,
)

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "otp_request": env("OTP_REQUEST_RATE", default="5/hour"),
        "otp_resend": env("OTP_RESEND_RATE", default="5/hour"),
        "otp_verify": env("OTP_VERIFY_RATE", default="10/hour"),
        "registration_create": env(
            "REGISTRATION_CREATE_RATE",
            default="5/hour",
        ),
        "registration_access_otp_request": env(
            "REGISTRATION_ACCESS_OTP_REQUEST_RATE",
            default="5/hour",
        ),
        "registration_access_otp_resend": env(
            "REGISTRATION_ACCESS_OTP_RESEND_RATE",
            default="5/hour",
        ),
        "registration_access_otp_verify": env(
            "REGISTRATION_ACCESS_OTP_VERIFY_RATE",
            default="10/hour",
        ),
        "registration_access_grant": env(
            "REGISTRATION_ACCESS_GRANT_RATE",
            default="5/hour",
        ),
        "payment_order_create": env(
            "PAYMENT_ORDER_CREATE_RATE",
            default="10/hour",
        ),
        "payment_verify": env(
            "PAYMENT_VERIFY_RATE",
            default="20/hour",
        ),
        "payment_webhook": env(
            "PAYMENT_WEBHOOK_RATE",
            default="120/minute",
        ),
        "registration_recovery_status": env(
            "REGISTRATION_RECOVERY_STATUS_RATE",
            default="30/minute",
        ),
    },
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "diagnostic_events": {
            "format": "%(message)s",
        },
    },
    "handlers": {
        "diagnostic_console": {
            "class": "logging.StreamHandler",
            "level": "INFO",
            "formatter": "diagnostic_events",
        },
    },
    "loggers": {
        "apps.registrations": {
            "handlers": ["diagnostic_console"],
            "level": "INFO",
            "propagate": False,
        },
    },
}
