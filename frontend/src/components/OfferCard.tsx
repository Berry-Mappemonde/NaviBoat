import type { Offer, Port } from "../api";
import { baseLabel, formatCents, offerTypeLabels } from "../format";
import { portName } from "../search";
import { LegalModeBadge } from "./LegalModeBadge";

interface Props {
  offer: Offer;
  ports: ReadonlyMap<string, Port>;
  selected: boolean;
  onSelect: (offerId: string) => void;
}

export function OfferCard({ offer, ports, selected, onSelect }: Props) {
  return (
    <button
      type="button"
      className={`offer-card${selected ? " selected" : ""}`}
      aria-pressed={selected}
      onClick={() => onSelect(offer.id)}
    >
      <strong className="card-title">{offer.title}</strong>
      <span className="meta">{offerTypeLabels[offer.offer_type]} <LegalModeBadge mode={offer.legal_mode} /></span>
      <span className="meta">
        {portName(ports, offer.origin_port_id)}
        {offer.dest_port_id && <> → {portName(ports, offer.dest_port_id)}</>}
      </span>
      {offer.legal_mode === "co_navigation" && offer.daily_cost_cap_per_person_cents != null && (
        <span className="meta">Daily cap per person · {formatCents(offer.daily_cost_cap_per_person_cents, offer.currency)}</span>
      )}
      <span className="price-line">{baseLabel(offer.legal_mode)} · {formatCents(offer.base_amount_cents, offer.currency)}</span>
    </button>
  );
}
