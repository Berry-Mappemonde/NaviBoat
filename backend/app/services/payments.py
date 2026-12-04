from hashlib import sha256
from typing import Literal, Protocol

PaymentAction = Literal[
    "authorize",
    "hold_deposit",
    "capture",
    "void",
    "refund",
    "regularize",
    "payout",
    "release_deposit",
]


class PaymentProvider(Protocol):
    def process(self, action: PaymentAction, reference: str, amount_cents: int) -> str: ...


class SimulatedPaymentProvider:
    """Generate a stable receipt for a simulated operation without external side effects."""

    def process(self, action: PaymentAction, reference: str, amount_cents: int) -> str:
        if amount_cents < 0:
            raise ValueError("Payment amount must be non-negative.")
        operation = f"{action}:{reference}:{amount_cents}"
        return f"sim_{action}_{sha256(operation.encode()).hexdigest()}"


simulated_payment_provider = SimulatedPaymentProvider()
payment_provider: PaymentProvider = simulated_payment_provider
