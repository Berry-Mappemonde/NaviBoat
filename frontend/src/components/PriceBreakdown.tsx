import type { Offer, PriceBreakdown as Price } from "../api";
import { validPreview } from "../format";
import { useI18n } from "../i18n/core";

interface Props {
  price: Price;
  offer: Pick<Offer, "base_amount_cents" | "currency" | "legal_mode">;
  onRetry?: () => void;
}

export function PriceBreakdown({ price, offer, onRetry }: Props) {
  const { t, money } = useI18n();
  const { base_amount_cents: base, psp_fee_cents: psp, naviboat_fee_cents: navi,
    total_amount_cents: total, currency } = price;
  if (!validPreview(price, offer)) {
    return (
      <div className="breakdown">
        <p role="alert" className="error">{t("price.inconsistent")}</p>
        {onRetry && <button className="secondary" type="button" onClick={onRetry}>{t("price.retry")}</button>}
      </div>
    );
  }
  return (
    <section className="breakdown" aria-label={t("price.region")} data-testid="price-breakdown">
      <h3>{t("price.heading", { currency })}</h3>
      <dl className="facts">
        <dt>{t(`base.${offer.legal_mode}`)}</dt><dd>{money(base, currency)}</dd>
        <dt>{t("price.psp")}</dt><dd>{money(psp, currency)}</dd>
        <dt>{t("price.naviboat")}</dt><dd>{money(navi, currency)}</dd>
        <dt><strong>{t("price.total")}</strong></dt><dd data-testid="price-total"><strong>{money(total, currency)}</strong></dd>
      </dl>
    </section>
  );
}
