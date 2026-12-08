import { useI18n, type I18n } from "../i18n/core";
import type { ReactNode } from "react";
import type { Offer, Port, SourceValue, Voyage, VoyageLeg, VoyageLegDetail, ZoneCrossing } from "../api";
import { portName } from "../search";
import { LegalModeBadge } from "./LegalModeBadge";

interface Props {
  voyage: Voyage;
  ports: ReadonlyMap<string, Port>;
  offers: ReadonlyMap<string, Offer>;
  activeLegId: string | null;
  onSelectLeg: (leg: VoyageLeg) => void;
  onSelectCabin: (leg: VoyageLeg) => void;
  detail?: VoyageLegDetail;
  detailStatus: ReactNode;
  offerDetails: ReactNode;
  tracker: ReactNode;
}

function SourceField({ value }: { value: SourceValue }) {
  const { t } = useI18n();
  if (value == null || value === "" || (typeof value === "object" && !Object.keys(value).length)) {
    return <>{t("Unavailable from NAVIGUIDE")}</>;
  }
  if (Array.isArray(value)) return <ul>{value.map((item, index) =>
    <li key={index}><SourceField value={item} /></li>)}</ul>;
  if (typeof value === "object") return <dl>{Object.entries(value).map(([key, item]) =>
    <div key={key}><dt>{key.replaceAll("_", " ").replace(/([a-z])([A-Z])/g, "$1 $2")}</dt>
      <dd><SourceField value={item} /></dd></div>)}</dl>;
  return <>{typeof value === "boolean" ? (value ? t("Yes") : t("No")) : value}</>;
}

function zones(crossings: ZoneCrossing[] | null | undefined, t: I18n["t"]) {
  if (crossings == null) return t("Crossing data unavailable");
  const names = [...new Set(crossings.flatMap(zone => zone.name ?? zone.geoname ?? []))];
  return names.length ? <ul>{names.map(name => <li key={name}>{name}</li>)}</ul> : t("No crossings reported");
}

function LegDetail({ leg, ports }: { leg: VoyageLegDetail; ports: ReadonlyMap<string, Port> }) {
  const { t, count, date } = useI18n();
  const alerts = leg.mpa_eez_alerts;
  const observation = alerts?.eez_observation;
  return (
    <section className="voyage-leg-detail" aria-label={t("Leg detail")}>
      <h3>{t("Leg {number}", { number: leg.leg_index + 1 })} · {portName(ports, leg.origin_port_id)} → {portName(ports, leg.dest_port_id)}</h3>
      <p className="meta">
        {date(leg.departure_at)} → {date(leg.arrival_eta)}
        {" · "}{t("{done} / {total} berths left", { done: count(leg.berths_left), total: count(leg.berths_total) })}
      </p>
      <p className="meta">{leg.route ? t("NAVIGUIDE route") : t("Straight port-to-port estimate")}
        {leg.source_distance_nm != null && <> · {t("{value} nm", { value: count(leg.source_distance_nm) })}</>}
      </p>
      {!leg.offer_id && <p className="meta">{t("No linked offer")}</p>}
      <dl>
        <dt>{t("Weather window")}</dt>
        <dd><SourceField value={leg.weather_window} /></dd>
        <dt>{t("Port-entry formalities")}</dt>
        <dd><SourceField value={leg.formalities} /></dd>
        <dt>{t("EEZ crossings")}</dt>
        <dd>{zones(alerts?.eez_crossings, t)}
          {alerts?.eez_source && <p className="meta">{alerts.eez_source}</p>}
          {alerts?.partner_eez.length ? <SourceField value={alerts.partner_eez} /> : null}
          {alerts?.eez_crossings == null && observation && (
            <p className="meta">NAVIGUIDE point lookup · {observation.eez?.name || t("No EEZ reported")}</p>
          )}
        </dd>
        <dt>{t("MPA alerts")}</dt>
        <dd>{zones(alerts?.mpa_crossings, t)}
          {alerts?.partner_mpa_count ? <p className="meta">
            {t("{count} reported by NAVIGUIDE", { count: count(alerts.partner_mpa_count) })}
          </p> : null}
        </dd>
      </dl>
    </section>
  );
}

export function BerryShowcase({ voyage, ports, offers, activeLegId, onSelectLeg, onSelectCabin, detail, detailStatus, offerDetails, tracker }: Props) {
  const { t, count, date } = useI18n();
  const degraded = voyage.degraded || detail?.degraded;
  return (
    <section className="showcase" aria-label={t("Berry-Mappemonde showcase")}>
      <h2>{voyage.title}</h2>
      <p className="meta">
        {t("Departure {date} · Crew of {count}", { date: date(voyage.departure_date), count: count(voyage.crew_size) })}
      </p>
      <p className="meta">{t("berry.boat")}</p>
      {degraded && <p className="voyage-status" role="status">
        <strong>{t("NAVIGUIDE degraded mode")}</strong>
        {detail?.degraded_reason || voyage.degraded_reason}
      </p>}
      <dl className="voyage-distances" aria-label={t("Expedition distances")}>
        <div><dt>{t("Official headline")}</dt><dd>{t("{value} nm", { value: count(voyage.total_distance_nm) })}</dd></div>
        <div><dt>{t("NAVIGUIDE routed")}</dt><dd>{voyage.routed_distance_nm == null
          ? t("Unavailable") : t("{value} nm", { value: count(voyage.routed_distance_nm) })}</dd></div>
        {voyage.distance_gap_nm != null && (
          <div><dt>{t("Difference")}</dt><dd>{t("{value} nm", { value: count(voyage.distance_gap_nm) })}</dd></div>
        )}
      </dl>
      {tracker}
      <h3>{t("{count} voyage legs", { count: count(voyage.legs.length) })}</h3>
      <p className="meta">{t("NAVIGUIDE stages for the expedition Leopard 46. Crew places and cabins are on request.")}</p>
      <div className="leg-list">
        {voyage.legs.map(leg => {
          const offer = leg.offer_id ? offers.get(leg.offer_id) : undefined;
          const selected = leg.id === activeLegId;
          return (
            <div key={leg.id}>
              <button type="button" className={`leg-item${selected ? " active" : ""}`}
                aria-pressed={selected} onClick={() => onSelectLeg(leg)}>
                <strong>{t("Leg {number}", { number: leg.leg_index + 1 })} · {portName(ports, leg.origin_port_id)} → {portName(ports, leg.dest_port_id)}</strong>
                <span>{leg.distance_nm == null ? t("Distance unknown") : t("{value} nm", { value: count(leg.distance_nm) })}</span>
                <span className="meta">{date(leg.departure_at)} → {date(leg.arrival_eta)}</span>
                <span className="meta">{t("{done} / {total} berths left", { done: count(leg.berths_left), total: count(leg.berths_total) })}</span>
                {offer && <LegalModeBadge mode={offer.legal_mode} />}
                {!leg.offer_id && <span className="meta">{t("No linked offer")}</span>}
              </button>
              {leg.cabin_offer_id && (
                <button type="button" className="secondary" data-testid={`berry-cabin-${leg.leg_index}`}
                  onClick={() => onSelectCabin(leg)}>{t("berry.cabinOnStage")}</button>
              )}
              {selected && (detail ? <LegDetail leg={detail} ports={ports} /> : detailStatus)}
              {selected && offerDetails}
            </div>
          );
        })}
      </div>
    </section>
  );
}
