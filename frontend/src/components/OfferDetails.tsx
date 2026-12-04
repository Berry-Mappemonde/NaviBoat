import { useState, type ReactNode } from "react";
import type { Offer, OfferCompliance, Port, VoyageLeg } from "../api";
import { formatCents, formatCount, formatDate, offerTypeLabels } from "../format";
import { portName } from "../search";
import { CheckoutPanel } from "./CheckoutPanel";
import type { MessagingTarget } from "./MessagingDrawer";
import { LegalModeBadge, LegalModeNotice } from "./LegalModeBadge";

const productDescriptions: Record<Offer["offer_type"], string> = {
  bareboat: "Whole-boat rental. No skipper is supplied with this offer.",
  skippered_charter: "Whole-boat charter with a professional skipper.",
  cabin: "Cabin on board. Skipper service is unspecified for this product.",
  voyage_leg: "An individual leg of a longer voyage.",
};

interface Props {
  offer: Offer;
  ports: ReadonlyMap<string, Port>;
  leg?: VoyageLeg;
  compliance: ReactNode;
  price: ReactNode;
  token: string | null;
  onMessage: (target: MessagingTarget) => void;
}

export function StructuralCheck({ result }: { result: OfferCompliance }) {
  return (
    <div className="meta">
      <p>{result.valid ? "Structural check passed." : "Structural check reported missing or inconsistent fields."}</p>
      {result.errors.length > 0 && (
        <ul>{result.errors.map(error => <li key={error}>{error}</li>)}</ul>
      )}
    </div>
  );
}

export function OfferDetails({ offer, ports, leg, compliance, price, token, onMessage }: Props) {
  const [checkoutOpen, setCheckoutOpen] = useState(false);
  const seatBooking = offer.offer_type === "voyage_leg" || offer.offer_type === "cabin";
  const costSharing = offer.legal_mode === "co_navigation";
  const suppliedProfessional = offer.offer_type === "skippered_charter" || offer.offer_type === "voyage_leg";
  const { vessel, commercial_verification: verification } = offer;
  return (
    <>
      <h2>{offer.title}</h2>
      <p className="meta">{offerTypeLabels[offer.offer_type]} <LegalModeBadge mode={offer.legal_mode} /></p>
      {offer.has_host === false && <p className="meta">Demonstration listing · estimated pricing and sample declarations.</p>}
      {!offer.is_active && <p role="status">This offer is inactive.</p>}
      <p>{productDescriptions[offer.offer_type]}</p>
      <p>{offer.description || "No description provided."}</p>
      <dl className="facts">
        <dt>{seatBooking ? "Origin" : "Home port"}</dt><dd>{portName(ports, offer.origin_port_id)}</dd>
        <dt>Destination</dt><dd>{offer.dest_port_id ? portName(ports, offer.dest_port_id) : "Unspecified"}</dd>
        {vessel && <>
          <dt>Vessel</dt><dd>{vessel.name} · {vessel.flag_state} flag</dd>
          {vessel.length_m !== null && <><dt>Length</dt><dd>{vessel.length_m} m</dd></>}
          {vessel.cabins !== null && <><dt>Cabins</dt><dd>{vessel.cabins}</dd></>}
          {vessel.capacity !== null && <><dt>Capacity</dt><dd>{vessel.capacity} people</dd></>}
        </>}
        {seatBooking ? (
          <>
            <dt>Scheduled departure</dt><dd>{formatDate(leg?.departure_at ?? null)}</dd>
            <dt>Estimated arrival</dt><dd>{formatDate(leg?.arrival_eta ?? null)}</dd>
            <dt>Berths left</dt><dd>{formatCount(leg?.berths_left ?? null)}</dd>
            <dt>Total berths</dt><dd>{formatCount(leg?.berths_total ?? null)}</dd>
          </>
        ) : (
          <><dt>Rental availability</dt><dd>Choose dates in the booking form.</dd></>
        )}
      </dl>
      <LegalModeNotice mode={offer.legal_mode} />
      {costSharing && (
        <dl className="facts">
          <dt>Daily cost cap per person</dt><dd>{formatCents(offer.daily_cost_cap_per_person_cents, offer.currency)}</dd>
          <dt>Zero profit</dt><dd>{offer.zero_profit_acknowledged ? "Acknowledged" : "Unacknowledged"}</dd>
          <dt>Skipper’s equal share</dt><dd>{offer.skipper_equal_share ? "Declared" : "Undeclared"}</dd>
        </dl>
      )}
      {price}
      {verification && <ul className="verification-badges" aria-label="Commercial evidence">
        {verification.nuc && <li className="badge">Commercial-use vessel verified</li>}
        {verification.insurance && <li className="badge">Passenger liability insurance verified</li>}
        {verification.skipper && <li className="badge">Professional skipper credential verified</li>}
        {(!verification.nuc || !verification.insurance || verification.skipper === false) &&
          <li>Commercial verification incomplete</li>}
      </ul>}
      {!costSharing && (
        <dl className="facts">
          <dt>Commercial-use vessel (NUC or flag equivalent)</dt>
          <dd>{offer.nuc_flag === null ? "Undeclared" : offer.nuc_flag ? "Declared" : "Declared absent"}</dd>
          {offer.offer_type !== "bareboat" && (
            <>
              <dt>{suppliedProfessional ? "Required professional credential" : "Professional credential declaration"}</dt>
              <dd>{offer.skipper_credential || "Undeclared"}</dd>
            </>
          )}
          <dt>Passenger liability insurance reference</dt>
          <dd>{offer.insurance_policy_id && offer.passenger_liability_insurance_ref ?
            "Policy on file" : offer.passenger_liability_insurance_ref || "Undeclared"}</dd>
          <dt>Deposit outside the quoted total</dt>
          <dd>{offer.deposit_amount_cents === null ? "Unspecified" : formatCents(offer.deposit_amount_cents, offer.currency)}</dd>
        </dl>
      )}
      {compliance}
      <div className="actions">
        {offer.is_active && offer.has_host && <button type="button" className="secondary"
          onClick={() => onMessage({ context: { offer_id: offer.id }, title: offer.title })}>Message host</button>}
        {offer.is_active && !checkoutOpen &&
          <button type="button" onClick={() => setCheckoutOpen(true)}>Open booking simulation</button>}
      </div>
      {offer.is_active && checkoutOpen && <CheckoutPanel offer={offer} leg={leg} token={token} onMessage={onMessage} />}
    </>
  );
}
