from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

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


def _quantize(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _psp_fee_cents(base_amount_cents: int, tariff: TariffConfig) -> int:
    if not tariff.psp_fee_passthrough:
        return 0
    raw = Decimal(base_amount_cents) * Decimal(str(tariff.psp_fee_percent)) + Decimal(
        tariff.psp_fee_fixed_cents
    )
    return int(raw.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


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
        db.commit()
        db.refresh(row)
    return row


def compute_price_breakdown_from_cents(db: Session, base_amount_cents: int) -> PriceBreakdown:
    tariff = get_active_tariff(db)
    psp_cents = _psp_fee_cents(base_amount_cents, tariff)
    navi_cents = tariff.naviboat_fee_cents
    total_cents = base_amount_cents + psp_cents + navi_cents

    base_q = cents_to_decimal(base_amount_cents)
    psp_q = cents_to_decimal(psp_cents)
    navi_q = cents_to_decimal(navi_cents)
    total_q = _quantize(base_q + psp_q + navi_q)

    return PriceBreakdown(
        base_amount_eur=base_q,
        psp_fee_eur=psp_q,
        naviboat_fee_eur=navi_q,
        total_eur=total_q,
        base_amount_cents=base_amount_cents,
        psp_fee_cents=psp_cents,
        naviboat_fee_cents=navi_cents,
        total_amount_cents=total_cents,
        currency=tariff.naviboat_fee_currency or "EUR",
    )


def compute_price_breakdown(db: Session, base_amount_eur: float) -> PriceBreakdown:
    return compute_price_breakdown_from_cents(db, eur_to_cents(base_amount_eur))
