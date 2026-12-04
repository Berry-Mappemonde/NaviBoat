import type { ReactNode } from "react";
import type { Offer, Port, SourceValue, Voyage, VoyageLeg, VoyageLegDetail, ZoneCrossing } from "../api";
import { formatCount, formatDate } from "../format";
import { portName } from "../search";
import { LegalModeBadge } from "./LegalModeBadge";

interface Props {
  voyage: Voyage;
  ports: ReadonlyMap<string, Port>;
  offers: ReadonlyMap<string, Offer>;
  activeLegId: string | null;
  onSelectLeg: (leg: VoyageLeg) => void;
  detail?: VoyageLegDetail;
  detailStatus: ReactNode;
  offerDetails: ReactNode;
  tracker: ReactNode;
}

function SourceField({ value }: { value: SourceValue }) {
  if (value == null || value === "" || (typeof value === "object" && !Object.keys(value).length)) {
    return <>Unavailable from NAVIGUIDE</>;
  }
  if (Array.isArray(value)) return <ul>{value.map((item, index) =>
    <li key={index}><SourceField value={item} /></li>)}</ul>;
  if (typeof value === "object") return <dl>{Object.entries(value).map(([key, item]) =>
    <div key={key}><dt>{key.replaceAll("_", " ").replace(/([a-z])([A-Z])/g, "$1 $2")}</dt>
      <dd><SourceField value={item} /></dd></div>)}</dl>;
  return <>{typeof value === "boolean" ? (value ? "Yes" : "No") : value}</>;
}

function zones(crossings: ZoneCrossing[] | null | undefined) {
  if (crossings == null) return "Crossing data unavailable";
  const names = [...new Set(crossings.flatMap(zone => zone.name ?? zone.geoname ?? []))];
  return names.length ? <ul>{names.map(name => <li key={name}>{name}</li>)}</ul> : "No crossings reported";
}

function LegDetail({ leg, ports }: { leg: VoyageLegDetail; ports: ReadonlyMap<string, Port> }) {
  const alerts = leg.mpa_eez_alerts;
  const observation = alerts?.eez_observation;
  return (
    <section className="voyage-leg-detail" aria-label="Leg detail">
      <h3>Leg {leg.leg_index + 1} · {portName(ports, leg.origin_port_id)} → {portName(ports, leg.dest_port_id)}</h3>
      <p className="meta">
        {formatDate(leg.departure_at)} → {formatDate(leg.arrival_eta)}
        {" · "}{formatCount(leg.berths_left)} / {formatCount(leg.berths_total)} berths left
      </p>
      <p className="meta">{leg.route ? "NAVIGUIDE route" : "Straight port-to-port estimate"}
        {leg.source_distance_nm != null && <> · {formatCount(leg.source_distance_nm)} nm</>}
      </p>
      {!leg.offer_id && <p className="meta">No linked offer</p>}
      <dl>
        <dt>Weather window</dt>
        <dd><SourceField value={leg.weather_window} /></dd>
        <dt>Port-entry formalities</dt>
        <dd><SourceField value={leg.formalities} /></dd>
        <dt>EEZ crossings</dt>
        <dd>{zones(alerts?.eez_crossings)}
          {alerts?.eez_source && <p className="meta">{alerts.eez_source}</p>}
          {alerts?.partner_eez.length ? <SourceField value={alerts.partner_eez} /> : null}
          {alerts?.eez_crossings == null && observation && (
            <p className="meta">NAVIGUIDE point lookup · {observation.eez?.name || "No EEZ reported"}</p>
          )}
        </dd>
        <dt>MPA alerts</dt>
        <dd>{zones(alerts?.mpa_crossings)}
          {alerts?.partner_mpa_count ? <p className="meta">
            {formatCount(alerts.partner_mpa_count)} reported by NAVIGUIDE
          </p> : null}
        </dd>
      </dl>
    </section>
  );
}

export function BerryShowcase({ voyage, ports, offers, activeLegId, onSelectLeg, detail, detailStatus, offerDetails, tracker }: Props) {
  const degraded = voyage.degraded || detail?.degraded;
  return (
    <section className="showcase" aria-label="Berry-Mappemonde showcase">
      <h2>{voyage.title}</h2>
      <p className="meta">
        Departure {formatDate(voyage.departure_date)} · Crew of {formatCount(voyage.crew_size)}
      </p>
      {degraded && <p className="voyage-status" role="status">
        <strong>NAVIGUIDE degraded mode</strong>
        {detail?.degraded_reason || voyage.degraded_reason}
      </p>}
      <dl className="voyage-distances" aria-label="Expedition distances">
        <div><dt>Official headline</dt><dd>{formatCount(voyage.total_distance_nm)} nm</dd></div>
        <div><dt>NAVIGUIDE routed</dt><dd>{voyage.routed_distance_nm == null
          ? "Unavailable" : `${formatCount(voyage.routed_distance_nm)} nm`}</dd></div>
        {voyage.distance_gap_nm != null && (
          <div><dt>Difference</dt><dd>{formatCount(voyage.distance_gap_nm)} nm</dd></div>
        )}
      </dl>
      {tracker}
      <h3>{voyage.legs.length} voyage legs</h3>
      <p className="meta">Demonstration itinerary with planned routes and sample berth inventory.</p>
      <div className="leg-list">
        {voyage.legs.map(leg => {
          const offer = leg.offer_id ? offers.get(leg.offer_id) : undefined;
          const selected = leg.id === activeLegId;
          return (
            <div key={leg.id}>
              <button type="button" className={`leg-item${selected ? " active" : ""}`}
                aria-pressed={selected} onClick={() => onSelectLeg(leg)}>
                <strong>Leg {leg.leg_index + 1} · {portName(ports, leg.origin_port_id)} → {portName(ports, leg.dest_port_id)}</strong>
                <span>{leg.distance_nm == null ? "Distance unknown" : `${formatCount(leg.distance_nm)} nm`}</span>
                <span className="meta">{formatDate(leg.departure_at)} → {formatDate(leg.arrival_eta)}</span>
                <span className="meta">{formatCount(leg.berths_left)} / {formatCount(leg.berths_total)} berths left</span>
                {offer && <LegalModeBadge mode={offer.legal_mode} />}
                {!leg.offer_id && <span className="meta">No linked offer</span>}
              </button>
              {selected && (detail ? <LegDetail leg={detail} ports={ports} /> : detailStatus)}
              {selected && offerDetails}
            </div>
          );
        })}
      </div>
    </section>
  );
}
