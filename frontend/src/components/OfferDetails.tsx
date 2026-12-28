import { useState, type ReactNode } from "react";
import type { Offer, OfferCompliance, Port, VoyageLeg } from "../api";
import { useI18n } from "../i18n/core";
import { CheckoutPanel } from "./CheckoutPanel";
import type { MessagingTarget } from "./MessagingDrawer";
import { LegalModeBadge, LegalModeNotice } from "./LegalModeBadge";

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
  const { t } = useI18n();
  return (
    <div className="meta">
      <p>{result.valid ? t("structural.passed") : t("structural.failed")}</p>
      {result.errors.length > 0 && (
        <ul>{result.errors.map(error => <li key={error}>{error}</li>)}</ul>
      )}
    </div>
  );
}

export function OfferDetails({ offer, ports, leg, compliance, price, token, onMessage }: Props) {
  const { t, money, date, count } = useI18n();
  const [checkoutOpen, setCheckoutOpen] = useState(false);
  const seatBooking = offer.offer_type === "voyage_leg" || offer.offer_type === "cabin";
  const expedition = offer.catalog_kind === "expedition";
  const costSharing = offer.legal_mode === "co_navigation";
  const suppliedProfessional = offer.offer_type === "skippered_charter" || offer.offer_type === "voyage_leg";
  const { vessel, commercial_verification: verification } = offer;
  const port = (id: string | null) => (id && ports.get(id)?.name) || t("common.unknownPort");
  return (
    <>
      <h2 data-testid="offer-details-title">{offer.title}</h2>
      <p className="meta">{t(`offerType.${offer.offer_type}`)} <LegalModeBadge mode={offer.legal_mode} /></p>
      {offer.catalog_kind === "example" && (
        <p className="meta"><span className="badge" data-testid="example-badge">{t("badge.example")}</span></p>
      )}
      {offer.catalog_kind === "example" && <p className="meta">{t("details.demoListing")}</p>}
      {offer.price_on_request && <p className="meta" data-testid="price-on-request">{t("price.onRequest")}</p>}
      {offer.price_source && <p className="meta" data-testid="price-source">{offer.price_source}</p>}
      {!offer.is_active && <p role="status">{t("details.inactive")}</p>}
      {expedition ? (
        <>
          <p>{t("berry.facts")}</p>
          <p className="meta">{t("map.route")}. {t("details.expeditionNote")}</p>
        </>
      ) : (
        <>
          <p>{t(`details.product.${offer.offer_type}`)}</p>
          <p>{offer.description || t("details.noDescription")}</p>
        </>
      )}
      <dl className="facts">
        <dt>{seatBooking ? t("details.origin") : t("details.homePort")}</dt><dd>{port(offer.origin_port_id)}</dd>
        <dt>{t("details.destination")}</dt><dd>{offer.dest_port_id ? port(offer.dest_port_id) : t("common.unspecified")}</dd>
        {!expedition && vessel && <>
          <dt>{t("details.vessel")}</dt><dd>{t("details.vesselFlag", { name: vessel.name, flag: vessel.flag_state })}</dd>
          {vessel.length_m !== null && <><dt>{t("details.length")}</dt><dd>{t("details.lengthValue", { value: count(vessel.length_m) })}</dd></>}
          {vessel.cabins !== null && <><dt>{t("details.cabins")}</dt><dd>{count(vessel.cabins)}</dd></>}
          {vessel.capacity !== null && <><dt>{t("details.capacity")}</dt><dd>{t("details.capacityValue", { count: count(vessel.capacity) })}</dd></>}
        </>}
        {!expedition && (seatBooking ? (
          <>
            <dt>{t("details.departure")}</dt><dd>{date(leg?.departure_at ?? null)}</dd>
            <dt>{t("details.arrival")}</dt><dd>{date(leg?.arrival_eta ?? null)}</dd>
            <dt>{t("details.berthsLeft")}</dt><dd data-testid="offer-details-berths-left">{count(leg?.berths_left ?? null)}</dd>
            <dt>{t("details.berthsTotal")}</dt><dd>{count(leg?.berths_total ?? null)}</dd>
          </>
        ) : (
          <><dt>{t("details.rentalAvailability")}</dt><dd>{t("details.rentalHint")}</dd></>
        ))}
      </dl>
      <LegalModeNotice mode={offer.legal_mode} />
      {costSharing && (
        <dl className="facts">
          {offer.daily_cost_cap_per_person_cents != null && (
            <><dt>{t("details.dailyCap")}</dt><dd>{money(offer.daily_cost_cap_per_person_cents, offer.currency)}</dd></>
          )}
          <dt>{t("details.zeroProfit")}</dt><dd>{offer.zero_profit_acknowledged ? t("details.acknowledged") : t("details.unacknowledged")}</dd>
          <dt>{t("details.skipperShare")}</dt><dd>{offer.skipper_equal_share ? t("common.declared") : t("common.undeclared")}</dd>
        </dl>
      )}
      {price}
      {verification && <ul className="verification-badges" aria-label={t("details.commercialEvidence")}>
        {verification.nuc && <li className="badge">{t("details.nucVerified")}</li>}
        {verification.insurance && <li className="badge">{t("details.insuranceVerified")}</li>}
        {verification.skipper && <li className="badge">{t("details.skipperVerified")}</li>}
        {(!verification.nuc || !verification.insurance || verification.skipper === false) &&
          <li>{t("details.verificationIncomplete")}</li>}
      </ul>}
      {!costSharing && !offer.price_on_request && (
        <dl className="facts">
          <dt>{t("details.nuc")}</dt>
          <dd>{offer.nuc_flag === null ? t("common.undeclared") : offer.nuc_flag ? t("common.declared") : t("common.declaredAbsent")}</dd>
          {offer.offer_type !== "bareboat" && (
            <>
              <dt>{suppliedProfessional ? t("details.requiredCredential") : t("details.credentialDeclaration")}</dt>
              <dd>{offer.skipper_credential || t("common.undeclared")}</dd>
            </>
          )}
          <dt>{t("details.insurance")}</dt>
          <dd>{offer.insurance_policy_id && offer.passenger_liability_insurance_ref ?
            t("details.policyOnFile") : offer.passenger_liability_insurance_ref || t("common.undeclared")}</dd>
          <dt>{t("details.deposit")}</dt>
          <dd>{offer.deposit_amount_cents === null ? t("common.unspecified") : money(offer.deposit_amount_cents, offer.currency)}</dd>
        </dl>
      )}
      {compliance}
      <div className="actions">
        {offer.is_active && offer.has_host && <button type="button" className="secondary"
          onClick={() => onMessage({ context: { offer_id: offer.id }, title: offer.title })}>{t("details.messageHost")}</button>}
        {offer.is_active && !offer.price_on_request && !checkoutOpen &&
          <button type="button" data-testid="open-checkout-button" onClick={() => setCheckoutOpen(true)}>{t("details.openCheckout")}</button>}
      </div>
      {offer.is_active && !offer.price_on_request && checkoutOpen && <CheckoutPanel offer={offer} leg={leg} token={token} onMessage={onMessage} />}
    </>
  );
}
