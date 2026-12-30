import re

import razorpay
import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from razorpay.errors import (
    BadRequestError,
    GatewayError,
    ServerError,
    SignatureVerificationError,
)

from config.payments import (
    RAZORPAY_MODE_TEST,
    validate_payment_configuration,
)

ORDER_ID_PATTERN = re.compile(r"^order_[A-Za-z0-9]{1,58}$")
PAYMENT_ID_PATTERN = re.compile(r"^pay_[A-Za-z0-9]{1,58}$")
SIGNATURE_PATTERN = re.compile(r"^[0-9a-f]{64}$")
MAX_RECEIPT_LENGTH = 40


class PaymentProviderConfigurationError(Exception):
    pass


class PaymentProviderError(Exception):
    def __init__(self, *, error_code, detail, ambiguous):
        self.error_code = error_code
        self.detail = detail
        self.ambiguous = ambiguous
        super().__init__(detail)


class PaymentProviderValidationError(PaymentProviderError):
    def __init__(
        self,
        *,
        error_code="invalid_order_request",
        detail="Payment order parameters are invalid.",
    ):
        super().__init__(
            error_code=error_code,
            detail=detail,
            ambiguous=False,
        )


class PaymentProviderRejectionError(PaymentProviderError):
    def __init__(
        self,
        *,
        error_code="provider_rejected",
        detail="Payment provider rejected the order request. Please try again later.",
    ):
        super().__init__(
            error_code=error_code,
            detail=detail,
            ambiguous=False,
        )


class PaymentProviderConnectionError(PaymentProviderError):
    def __init__(
        self,
        *,
        error_code="connection_error",
        detail=(
            "We could not confirm whether your payment order was created. "
            "Please wait before trying again."
        ),
    ):
        super().__init__(
            error_code=error_code,
            detail=detail,
            ambiguous=True,
        )


class PaymentProviderTimeoutError(PaymentProviderError):
    def __init__(
        self,
        *,
        error_code="read_timeout",
        detail=(
            "We could not confirm whether your payment order was created. "
            "Please wait before trying again."
        ),
    ):
        super().__init__(
            error_code=error_code,
            detail=detail,
            ambiguous=True,
        )


class PaymentProviderUnknownError(PaymentProviderError):
    def __init__(
        self,
        *,
        error_code="unknown_outcome",
        detail=(
            "We could not confirm whether your payment order was created. "
            "Please wait before trying again."
        ),
    ):
        super().__init__(
            error_code=error_code,
            detail=detail,
            ambiguous=True,
        )


class PaymentSignatureVerificationError(PaymentProviderError):
    def __init__(
        self,
        *,
        error_code="invalid_signature",
        detail="Payment signature verification failed.",
    ):
        super().__init__(
            error_code=error_code,
            detail=detail,
            ambiguous=False,
        )


class _SanitizedSDKRequestError(Exception):
    """Marker for non-transport requests errors with their details removed."""


class _SanitizedSDKSession:
    """Proxy SDK session calls so its generic RequestException print is avoided."""

    def __init__(self, session):
        self._session = session

    def __getattr__(self, name):
        operation = getattr(self._session, name)
        if name not in {"get", "post", "put", "patch", "delete", "head", "options"}:
            return operation

        def call(*args, **kwargs):
            try:
                return operation(*args, **kwargs)
            except (
                requests.exceptions.ConnectTimeout,
                requests.exceptions.ReadTimeout,
                requests.exceptions.Timeout,
                requests.exceptions.ConnectionError,
            ):
                raise
            except requests.exceptions.RequestException:
                raise _SanitizedSDKRequestError() from None

        return call


def _validate_order_request(*, amount_paise, currency, receipt, notes):
    if (
        isinstance(amount_paise, bool)
        or not isinstance(amount_paise, int)
        or amount_paise != settings.NIMBUS_REGISTRATION_FEE_PAISE
    ):
        raise PaymentProviderValidationError()
    if currency != settings.NIMBUS_PAYMENT_CURRENCY:
        raise PaymentProviderValidationError()
    if (
        not isinstance(receipt, str)
        or not receipt
        or len(receipt) > MAX_RECEIPT_LENGTH
    ):
        raise PaymentProviderValidationError()
    if notes is not None:
        if not isinstance(notes, dict):
            raise PaymentProviderValidationError()
        if any(
            not isinstance(key, str) or not isinstance(value, str)
            for key, value in notes.items()
        ):
            raise PaymentProviderValidationError()


def _validate_order_response(order, *, amount_paise, currency, receipt):
    if not isinstance(order, dict) or not {
        "id",
        "entity",
        "amount",
        "currency",
        "receipt",
    }.issubset(order):
        raise PaymentProviderUnknownError(
            error_code="invalid_provider_response"
        )
    order_id = order.get("id")
    if (
        not isinstance(order_id, str)
        or not ORDER_ID_PATTERN.fullmatch(order_id)
    ):
        raise PaymentProviderUnknownError(
            error_code="invalid_provider_response"
        )
    if order["entity"] != "order":
        raise PaymentProviderUnknownError(
            error_code="invalid_provider_response"
        )
    returned_amount = order.get("amount")
    if (
        isinstance(returned_amount, bool)
        or not isinstance(returned_amount, int)
        or returned_amount != amount_paise
    ):
        raise PaymentProviderUnknownError(
            error_code="invalid_provider_response"
        )
    if order.get("currency") != currency:
        raise PaymentProviderUnknownError(
            error_code="invalid_provider_response"
        )
    if order["receipt"] != receipt:
        raise PaymentProviderUnknownError(
            error_code="invalid_provider_response"
        )
    return {
        "id": order_id,
        "amount": returned_amount,
        "currency": currency,
        "receipt": receipt,
    }


def _validate_payment_response(payment, *, payment_id):
    if not isinstance(payment, dict) or not {
        "id",
        "entity",
        "order_id",
        "amount",
        "currency",
        "status",
    }.issubset(payment):
        raise PaymentProviderUnknownError(
            error_code="invalid_provider_response",
            detail="Payment status could not be verified. Please try again later.",
        )
    returned_id = payment.get("id")
    if (
        not isinstance(returned_id, str)
        or not PAYMENT_ID_PATTERN.fullmatch(returned_id)
        or returned_id != payment_id
    ):
        raise PaymentProviderUnknownError(
            error_code="invalid_provider_response",
            detail="Payment status could not be verified. Please try again later.",
        )
    if payment.get("entity") != "payment":
        raise PaymentProviderUnknownError(
            error_code="invalid_provider_response",
            detail="Payment status could not be verified. Please try again later.",
        )
    order_id = payment.get("order_id")
    if not isinstance(order_id, str) or not ORDER_ID_PATTERN.fullmatch(order_id):
        raise PaymentProviderUnknownError(
            error_code="invalid_provider_response",
            detail="Payment status could not be verified. Please try again later.",
        )
    returned_amount = payment.get("amount")
    if (
        isinstance(returned_amount, bool)
        or not isinstance(returned_amount, int)
        or returned_amount <= 0
    ):
        raise PaymentProviderUnknownError(
            error_code="invalid_provider_response",
            detail="Payment status could not be verified. Please try again later.",
        )
    returned_currency = payment.get("currency")
    if not isinstance(returned_currency, str) or not returned_currency:
        raise PaymentProviderUnknownError(
            error_code="invalid_provider_response",
            detail="Payment status could not be verified. Please try again later.",
        )
    returned_status = payment.get("status")
    if not isinstance(returned_status, str) or not returned_status:
        raise PaymentProviderUnknownError(
            error_code="invalid_provider_response",
            detail="Payment status could not be verified. Please try again later.",
        )
    return {
        "id": returned_id,
        "order_id": order_id,
        "amount": returned_amount,
        "currency": returned_currency,
        "status": returned_status.strip().lower(),
    }


class RazorpayProvider:
    """Backend-only Razorpay boundary. Construction does not call the API."""

    def __init__(
        self,
        *,
        key_id,
        key_secret,
        mode,
        connect_timeout_seconds=None,
        read_timeout_seconds=None,
    ):
        self.mode = mode
        self.key_id = key_id
        self._key_secret = key_secret
        self._connect_timeout_seconds = (
            settings.RAZORPAY_CONNECT_TIMEOUT_SECONDS
            if connect_timeout_seconds is None
            else connect_timeout_seconds
        )
        self._read_timeout_seconds = (
            settings.RAZORPAY_READ_TIMEOUT_SECONDS
            if read_timeout_seconds is None
            else read_timeout_seconds
        )

    def __repr__(self):
        return f"RazorpayProvider(mode={self.mode!r})"

    def __str__(self):
        return self.__repr__()

    @property
    def is_test_mode(self):
        return self.mode == RAZORPAY_MODE_TEST

    def _build_client(self):
        client = razorpay.Client(auth=(self.key_id, self._key_secret))
        # The SDK prints generic RequestException text. Convert only that
        # category to a detail-free marker before it reaches the SDK handler.
        client.session = _SanitizedSDKSession(client.session)
        # Never allow blind SDK retries on order creation POST requests.
        client.enable_retry(False)
        return client

    def create_order(self, *, amount_paise, currency, receipt, notes=None):
        """Create a single Razorpay order with no blind retries."""
        _validate_order_request(
            amount_paise=amount_paise,
            currency=currency,
            receipt=receipt,
            notes=notes,
        )
        payload = {
            "amount": amount_paise,
            "currency": currency,
            "receipt": receipt,
        }
        if notes:
            payload["notes"] = dict(notes)

        timeout = (
            self._connect_timeout_seconds,
            self._read_timeout_seconds,
        )
        try:
            client = self._build_client()
            response = client.order.create(payload, timeout=timeout)
        except BadRequestError:
            raise PaymentProviderRejectionError(
                error_code="provider_rejected"
            ) from None
        except GatewayError:
            raise PaymentProviderUnknownError(
                error_code="gateway_error"
            ) from None
        except ServerError:
            raise PaymentProviderUnknownError(
                error_code="server_error"
            ) from None
        except requests.exceptions.ConnectTimeout:
            raise PaymentProviderConnectionError(
                error_code="connect_timeout"
            ) from None
        except requests.exceptions.ReadTimeout:
            raise PaymentProviderTimeoutError(
                error_code="read_timeout"
            ) from None
        except requests.exceptions.Timeout:
            raise PaymentProviderTimeoutError(
                error_code="read_timeout"
            ) from None
        except requests.exceptions.ConnectionError:
            raise PaymentProviderConnectionError(
                error_code="connection_error"
            ) from None
        except requests.exceptions.RequestException:
            raise PaymentProviderUnknownError(
                error_code="request_error"
            ) from None
        except _SanitizedSDKRequestError:
            raise PaymentProviderUnknownError(
                error_code="request_error"
            ) from None
        except ValueError:
            raise PaymentProviderUnknownError(
                error_code="invalid_provider_response"
            ) from None
        except PaymentProviderError:
            raise
        except Exception:
            raise PaymentProviderUnknownError(
                error_code="unknown_outcome"
            ) from None

        return _validate_order_response(
            response,
            amount_paise=amount_paise,
            currency=currency,
            receipt=receipt,
        )

    def verify_checkout_signature(
        self,
        *,
        razorpay_order_id,
        razorpay_payment_id,
        razorpay_signature,
    ):
        """Verify Razorpay Checkout HMAC signature using the backend secret."""
        if (
            not isinstance(razorpay_order_id, str)
            or not ORDER_ID_PATTERN.fullmatch(razorpay_order_id)
            or not isinstance(razorpay_payment_id, str)
            or not PAYMENT_ID_PATTERN.fullmatch(razorpay_payment_id)
            or not isinstance(razorpay_signature, str)
            or not SIGNATURE_PATTERN.fullmatch(razorpay_signature)
        ):
            raise PaymentSignatureVerificationError()

        client = self._build_client()
        try:
            client.utility.verify_payment_signature(
                {
                    "razorpay_order_id": razorpay_order_id,
                    "razorpay_payment_id": razorpay_payment_id,
                    "razorpay_signature": razorpay_signature,
                }
            )
        except (SignatureVerificationError, TypeError, ValueError):
            raise PaymentSignatureVerificationError() from None
        return True

    def verify_webhook_signature(self, *, raw_body, signature, webhook_secret):
        """Verify Razorpay webhook HMAC signature over the exact raw body."""
        if (
            not isinstance(raw_body, (bytes, bytearray))
            or not isinstance(signature, str)
            or not SIGNATURE_PATTERN.fullmatch(signature)
            or not isinstance(webhook_secret, str)
            or not webhook_secret
        ):
            raise PaymentSignatureVerificationError(
                detail="Webhook signature verification failed."
            )
        try:
            decoded_body = bytes(raw_body).decode("utf-8")
        except UnicodeDecodeError:
            raise PaymentSignatureVerificationError(
                detail="Webhook signature verification failed."
            ) from None

        client = self._build_client()
        try:
            client.utility.verify_webhook_signature(
                decoded_body,
                signature,
                webhook_secret,
            )
        except (SignatureVerificationError, TypeError, ValueError):
            raise PaymentSignatureVerificationError(
                detail="Webhook signature verification failed."
            ) from None
        return True

    def fetch_payment(self, payment_id):
        """Fetch authoritative payment state from Razorpay with no blind retries."""
        if (
            not isinstance(payment_id, str)
            or not PAYMENT_ID_PATTERN.fullmatch(payment_id)
        ):
            raise PaymentProviderValidationError(
                error_code="invalid_payment_id",
                detail="Payment identifier is invalid.",
            )

        timeout = (
            self._connect_timeout_seconds,
            self._read_timeout_seconds,
        )
        try:
            client = self._build_client()
            response = client.payment.fetch(payment_id, timeout=timeout)
        except BadRequestError:
            raise PaymentProviderRejectionError(
                error_code="provider_rejected",
                detail="Payment could not be verified with the provider.",
            ) from None
        except GatewayError:
            raise PaymentProviderUnknownError(
                error_code="gateway_error",
                detail="Payment status could not be verified. Please try again later.",
            ) from None
        except ServerError:
            raise PaymentProviderUnknownError(
                error_code="server_error",
                detail="Payment status could not be verified. Please try again later.",
            ) from None
        except requests.exceptions.ConnectTimeout:
            raise PaymentProviderConnectionError(
                error_code="connect_timeout",
                detail="Payment status could not be verified. Please try again later.",
            ) from None
        except requests.exceptions.ReadTimeout:
            raise PaymentProviderTimeoutError(
                error_code="read_timeout",
                detail="Payment status could not be verified. Please try again later.",
            ) from None
        except requests.exceptions.Timeout:
            raise PaymentProviderTimeoutError(
                error_code="read_timeout",
                detail="Payment status could not be verified. Please try again later.",
            ) from None
        except requests.exceptions.ConnectionError:
            raise PaymentProviderConnectionError(
                error_code="connection_error",
                detail="Payment status could not be verified. Please try again later.",
            ) from None
        except requests.exceptions.RequestException:
            raise PaymentProviderUnknownError(
                error_code="request_error",
                detail="Payment status could not be verified. Please try again later.",
            ) from None
        except _SanitizedSDKRequestError:
            raise PaymentProviderUnknownError(
                error_code="request_error",
                detail="Payment status could not be verified. Please try again later.",
            ) from None
        except ValueError:
            raise PaymentProviderUnknownError(
                error_code="invalid_provider_response",
                detail="Payment status could not be verified. Please try again later.",
            ) from None
        except PaymentProviderError:
            raise
        except Exception:
            raise PaymentProviderUnknownError(
                error_code="unknown_outcome",
                detail="Payment status could not be verified. Please try again later.",
            ) from None

        return _validate_payment_response(response, payment_id=payment_id)


def get_razorpay_webhook_secret():
    """Return the configured webhook secret or raise fail-closed."""
    try:
        validate_payment_configuration(
            debug=settings.DEBUG,
            fee_paise=settings.NIMBUS_REGISTRATION_FEE_PAISE,
            currency=settings.NIMBUS_PAYMENT_CURRENCY,
            mode=settings.RAZORPAY_MODE,
            key_id=settings.RAZORPAY_KEY_ID,
            key_secret=settings.RAZORPAY_KEY_SECRET,
            webhook_secret=settings.RAZORPAY_WEBHOOK_SECRET,
        )
    except ImproperlyConfigured as exc:
        raise PaymentProviderConfigurationError(str(exc)) from exc

    if not settings.RAZORPAY_WEBHOOK_SECRET:
        raise PaymentProviderConfigurationError(
            "RAZORPAY_WEBHOOK_SECRET is not configured."
        )
    return settings.RAZORPAY_WEBHOOK_SECRET


def get_razorpay_provider():
    """Return a configured provider or None when local credentials are absent.

    Construction does not create Razorpay orders or perform HTTP calls.
    """
    try:
        validate_payment_configuration(
            debug=settings.DEBUG,
            fee_paise=settings.NIMBUS_REGISTRATION_FEE_PAISE,
            currency=settings.NIMBUS_PAYMENT_CURRENCY,
            mode=settings.RAZORPAY_MODE,
            key_id=settings.RAZORPAY_KEY_ID,
            key_secret=settings.RAZORPAY_KEY_SECRET,
            webhook_secret=settings.RAZORPAY_WEBHOOK_SECRET,
        )
    except ImproperlyConfigured as exc:
        raise PaymentProviderConfigurationError(str(exc)) from exc

    if not settings.RAZORPAY_KEY_ID or not settings.RAZORPAY_KEY_SECRET:
        return None

    return RazorpayProvider(
        key_id=settings.RAZORPAY_KEY_ID,
        key_secret=settings.RAZORPAY_KEY_SECRET,
        mode=settings.RAZORPAY_MODE,
    )
