import type { Offer, PriceBreakdown as Price } from "../api";
import { baseLabel, formatCents, isMoneyAmount } from "../format";

interface Props {
  price: Price;
  offer: Pick<Offer, "base_amount_cents" | "currency" | "legal_mode">;
  onRetry?: () => void;
}

export function PriceBreakdown({ price, offer, onRetry }: Props) {
  const { base_amount_cents: base, psp_fee_cents: psp, naviboat_fee_cents: navi,
    total_amount_cents: total, currency } = price;
  if (![base, psp, navi, total].every(isMoneyAmount) || base <= 0 ||
      base !== offer.base_amount_cents || currency !== "EUR" || currency !== offer.currency ||
      navi !== 1 || total !== base + psp + navi) {
    return (
      <div className="breakdown">
        <p role="alert" className="error">The price preview is inconsistent with this offer or the launch tariff.</p>
        {onRetry && <button className="secondary" type="button" onClick={onRetry}>Retry price preview</button>}
      </div>
    );
  }
  return (
    <section className="breakdown" aria-label="Price breakdown">
      <h3>Price breakdown · {currency}</h3>
      <dl className="facts">
        <dt>{baseLabel(offer.legal_mode)}</dt><dd>{formatCents(base, currency)}</dd>
        <dt>PSP fee (demo estimate)</dt><dd>{formatCents(psp, currency)}</dd>
        <dt>NaviBoat fee</dt><dd>{formatCents(navi, currency)}</dd>
        <dt><strong>Total</strong></dt><dd><strong>{formatCents(total, currency)}</strong></dd>
      </dl>
    </section>
  );
}
