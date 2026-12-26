import type { Offer, Port } from "../api";
import { useI18n } from "../i18n/core";
import { LegalModeBadge } from "./LegalModeBadge";

interface Props {
  offer: Offer;
  ports: ReadonlyMap<string, Port>;
  selected: boolean;
  onSelect: (offerId: string) => void;
}

export function OfferCard({ offer, ports, selected, onSelect }: Props) {
  const { t, money } = useI18n();
  const port = (id: string | null) => (id && ports.get(id)?.name) || t("common.unknownPort");
  return (
    <button
      type="button"
      className={`offer-card${selected ? " selected" : ""}`}
      aria-pressed={selected}
      data-testid={`offer-card-${offer.id}`}
      onClick={() => onSelect(offer.id)}
    >
      <strong className="card-title">{offer.title}</strong>
      {offer.catalog_kind === "example" && (
        <span className="badge" data-testid="example-badge">{t("badge.example")}</span>
      )}
      <span className="meta">{t(`offerType.${offer.offer_type}`)} <LegalModeBadge mode={offer.legal_mode} /></span>
      <span className="meta">
        {port(offer.origin_port_id)}
        {offer.dest_port_id && <> → {port(offer.dest_port_id)}</>}
      </span>
      {offer.legal_mode === "co_navigation" && offer.daily_cost_cap_per_person_cents != null && (
        <span className="meta">{t("card.dailyCap", { amount: money(offer.daily_cost_cap_per_person_cents, offer.currency) })}</span>
      )}
      <span className="price-line" data-testid="offer-price">
        {offer.price_on_request
          ? t("price.onRequest")
          : <>{t(`base.${offer.legal_mode}`)} · {money(offer.base_amount_cents, offer.currency)}</>}
      </span>
      {offer.catalog_kind === "expedition" && <span className="meta">{t("map.route")}</span>}
      {offer.price_source && <span className="meta" data-testid="price-source">{offer.price_source}</span>}
    </button>
  );
}
