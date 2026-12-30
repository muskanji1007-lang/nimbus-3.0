from django.core.exceptions import ValidationError
from django.db import transaction

from ...models import PaymentAttempt, PaymentTransaction


@transaction.atomic
def record_payment_transaction(
    payment_attempt: PaymentAttempt,
    *,
    status: str,
    provider_payment_id: str | None = None,
    provider_order_id: str = "",
) -> PaymentTransaction:
    """Create a transaction from its immutable payment attempt snapshot."""
    if not payment_attempt.pk:
        raise ValidationError("A saved payment attempt is required.")
    attempt = PaymentAttempt.objects.select_for_update().get(pk=payment_attempt.pk)
    transaction_row = PaymentTransaction(
        payment_attempt=attempt,
        registration=attempt.registration,
        amount_paise=attempt.amount_paise,
        currency=attempt.currency,
        mode=attempt.mode,
        status=status,
        provider_payment_id=provider_payment_id,
        provider_order_id=provider_order_id,
    )
    transaction_row.full_clean(validate_unique=False, validate_constraints=False)
    transaction_row.save()
    return transaction_row
