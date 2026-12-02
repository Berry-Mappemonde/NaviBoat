from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.models.tariff import TariffConfig
from sqlalchemy.orm import Session


@dataclass
class PriceBreakdown:
    base_amount_eur: Decimal
    psp_fee_eur: Decimal
    naviboat_fee_eur: Decimal
    total_eur: Decimal
    currency: str = "EUR"

    def as_dict(self) -> dict:
        return {
            "base_amount_eur": float(self.base_amount_eur),
            "psp_fee_eur": float(self.psp_fee_eur),
            "naviboat_fee_eur": float(self.naviboat_fee_eur),
            "total_eur": float(self.total_eur),
            "currency": self.currency,
            "label_naviboat_fee": "Frais NaviBoat (prix coûtant + 0,01 €)",
        }


def _quantize(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def get_active_tariff(db: Session) -> TariffConfig:
    row = (
        db.query(TariffConfig)
        .filter(TariffConfig.effective_to.is_(None))
        .order_by(TariffConfig.effective_from.desc())
        .first()
    )
    if row is None:
        row = TariffConfig(
            naviboat_fee_amount=0.01,
            naviboat_fee_currency="EUR",
            psp_fee_passthrough=True,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def compute_price_breakdown(db: Session, base_amount_eur: float) -> PriceBreakdown:
    tariff = get_active_tariff(db)
    base = Decimal(str(base_amount_eur))
    navi_fee = Decimal(str(tariff.naviboat_fee_amount))
    if tariff.psp_fee_passthrough:
        rate = Decimal(str(tariff.psp_fee_percent))
        fixed = Decimal(str(tariff.psp_fee_fixed))
        psp_raw = base * rate + fixed
    else:
        psp_raw = Decimal("0")
    base_q = _quantize(base)
    psp_q = _quantize(psp_raw)
    navi_q = _quantize(navi_fee)
    total = _quantize(base_q + psp_q + navi_q)
    return PriceBreakdown(
        base_amount_eur=base_q,
        psp_fee_eur=psp_q,
        naviboat_fee_eur=navi_q,
        total_eur=total,
        currency=tariff.naviboat_fee_currency or "EUR",
    )
