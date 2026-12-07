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
      <span className="meta">{t(`offerType.${offer.offer_type}`)} <LegalModeBadge mode={offer.legal_mode} /></span>
      <span className="meta">
        {port(offer.origin_port_id)}
        {offer.dest_port_id && <> → {port(offer.dest_port_id)}</>}
      </span>
      {offer.legal_mode === "co_navigation" && offer.daily_cost_cap_per_person_cents != null && (
        <span className="meta">{t("card.dailyCap", { amount: money(offer.daily_cost_cap_per_person_cents, offer.currency) })}</span>
      )}
      <span className="price-line">{t(`base.${offer.legal_mode}`)} · {money(offer.base_amount_cents, offer.currency)}</span>
    </button>
  );
}
