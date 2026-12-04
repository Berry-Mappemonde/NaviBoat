from dataclasses import dataclass
from decimal import Decimal

from app.models.tariff import TariffConfig
from app.money import cents_to_decimal, eur_to_cents
from sqlalchemy.orm import Session


@dataclass
class PriceBreakdown:
    base_amount_eur: Decimal
    psp_fee_eur: Decimal
    naviboat_fee_eur: Decimal
    total_eur: Decimal
    base_amount_cents: int
    psp_fee_cents: int
    naviboat_fee_cents: int
    total_amount_cents: int
    currency: str = "EUR"

    def as_dict(self) -> dict:
        return {
            "base_amount_eur": float(self.base_amount_eur),
            "psp_fee_eur": float(self.psp_fee_eur),
            "naviboat_fee_eur": float(self.naviboat_fee_eur),
            "total_eur": float(self.total_eur),
            "base_amount_cents": self.base_amount_cents,
            "psp_fee_cents": self.psp_fee_cents,
            "naviboat_fee_cents": self.naviboat_fee_cents,
            "total_amount_cents": self.total_amount_cents,
            "currency": self.currency,
            "label_naviboat_fee": "Frais NaviBoat (prix coûtant + 0,01 €)",
        }


MAX_CENTS = 2**63 - 1
LAUNCH_FEE_CENTS = 1


def round_ratio(numerator: int, denominator: int) -> int:
    """Round a non-negative rational number half up using integer arithmetic."""
    return (2 * numerator + denominator) // (2 * denominator)


def _psp_fee_cents(base_amount_cents: int, tariff: TariffConfig) -> int:
    if not tariff.psp_fee_passthrough:
        return 0
    numerator, denominator = Decimal(str(tariff.psp_fee_percent)).as_integer_ratio()
    return round_ratio(base_amount_cents * numerator, denominator) + tariff.psp_fee_fixed_cents


def get_active_tariff(db: Session) -> TariffConfig:
    row = (
        db.query(TariffConfig)
        .filter(TariffConfig.effective_to.is_(None))
        .order_by(TariffConfig.effective_from.desc())
        .first()
    )
    if row is None:
        row = TariffConfig(
            naviboat_fee_cents=1,
            naviboat_fee_currency="EUR",
            psp_fee_passthrough=True,
        )
        db.add(row)
        db.flush()
    return row


def compute_price_breakdown_from_cents(db: Session, base_amount_cents: int) -> PriceBreakdown:
    tariff = get_active_tariff(db)
    psp_cents = _psp_fee_cents(base_amount_cents, tariff)
    navi_cents = LAUNCH_FEE_CENTS
    return price_breakdown(base_amount_cents, psp_cents, navi_cents, tariff.naviboat_fee_currency)


def price_breakdown(
    base_amount_cents: int, psp_fee_cents: int, naviboat_fee_cents: int, currency: str = "EUR"
) -> PriceBreakdown:
    total_cents = base_amount_cents + psp_fee_cents + naviboat_fee_cents
    return PriceBreakdown(
        base_amount_eur=cents_to_decimal(base_amount_cents),
        psp_fee_eur=cents_to_decimal(psp_fee_cents),
        naviboat_fee_eur=cents_to_decimal(naviboat_fee_cents),
        total_eur=cents_to_decimal(total_cents),
        base_amount_cents=base_amount_cents,
        psp_fee_cents=psp_fee_cents,
        naviboat_fee_cents=naviboat_fee_cents,
        total_amount_cents=total_cents,
        currency=currency or "EUR",
    )


def compute_price_breakdown(db: Session, base_amount_eur: float) -> PriceBreakdown:
    return compute_price_breakdown_from_cents(db, eur_to_cents(base_amount_eur))
