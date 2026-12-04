import type { Offer, Port, Voyage, VoyageLeg } from "../api";
import { formatCount, formatDate } from "../format";
import { portName } from "../search";
import { LegalModeBadge } from "./LegalModeBadge";

interface Props {
  voyage: Voyage;
  ports: ReadonlyMap<string, Port>;
  offers: ReadonlyMap<string, Offer>;
  activeLegId: string | null;
  onSelectLeg: (leg: VoyageLeg) => void;
}

export function BerryShowcase({ voyage, ports, offers, activeLegId, onSelectLeg }: Props) {
  return (
    <section className="showcase" aria-label="Berry-Mappemonde showcase">
      <h2>{voyage.title}</h2>
      <p className="meta">
        Official expedition · {formatCount(voyage.total_distance_nm)} nm · {formatDate(voyage.departure_date)}
        {" · "}Crew of {formatCount(voyage.crew_size)}
      </p>
      <h3>Demonstration itinerary</h3>
      <p className="meta">
        {voyage.legs.length} sample legs with scaled distances and straight port-to-port lines.
      </p>
      <div className="leg-list">
        {voyage.legs.map(leg => {
          const offer = leg.offer_id ? offers.get(leg.offer_id) : undefined;
          return (
            <button type="button" key={leg.id}
              className={`leg-item${leg.id === activeLegId ? " active" : ""}`}
              aria-pressed={leg.id === activeLegId} onClick={() => onSelectLeg(leg)}>
              <strong>Leg {leg.leg_index + 1} · {portName(ports, leg.origin_port_id)} → {portName(ports, leg.dest_port_id)}</strong>
              <span>{leg.distance_nm == null ? "Distance unknown" : `${formatCount(leg.distance_nm)} nm`}</span>
              <span className="meta">{formatDate(leg.departure_at)} → {formatDate(leg.arrival_eta)}</span>
              <span className="meta">{formatCount(leg.berths_left)} / {formatCount(leg.berths_total)} berths left</span>
              {offer && <LegalModeBadge mode={offer.legal_mode} />}
              {!leg.offer_id && <span className="meta">No linked offer</span>}
            </button>
          );
        })}
      </div>
    </section>
  );
}
