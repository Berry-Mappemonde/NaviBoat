import { useCallback, useEffect, useMemo, useState } from "react";
import {
  fetchBerryShowcase,
  fetchOffers,
  fetchPorts,
  fetchPricing,
  type LegalMode,
  type Offer,
  type OfferType,
  type PriceBreakdown,
  type Voyage,
  type VoyageLeg,
} from "./api";
import { MapView } from "./MapView";

const OFFER_TYPES: { value: OfferType | ""; label: string }[] = [
  { value: "", label: "Tous les types" },
  { value: "bareboat", label: "Coque nue" },
  { value: "skippered_charter", label: "Avec skipper" },
  { value: "cabin", label: "Cabine" },
  { value: "voyage_leg", label: "Leg de voyage" },
];

const LEGAL_MODES: { value: LegalMode | ""; label: string }[] = [
  { value: "", label: "Tous les régimes" },
  { value: "co_navigation", label: "Mode A — co-navigation" },
  { value: "commercial_charter", label: "Mode B — commercial" },
];

export default function App() {
  const [offers, setOffers] = useState<Offer[]>([]);
  const [ports, setPorts] = useState<Awaited<ReturnType<typeof fetchPorts>>>([]);
  const [berry, setBerry] = useState<Voyage | null>(null);
  const [offerType, setOfferType] = useState<OfferType | "">("");
  const [legalMode, setLegalMode] = useState<LegalMode | "">("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [activeLegId, setActiveLegId] = useState<string | null>(null);
  const [pricing, setPricing] = useState<PriceBreakdown | null>(null);
  const [view, setView] = useState<"explore" | "berry">("explore");

  const loadOffers = useCallback(async () => {
    const params: Record<string, string> = {};
    if (offerType) params.offer_type = offerType;
    if (legalMode) params.legal_mode = legalMode;
    const data = await fetchOffers(params);
    setOffers(data);
  }, [offerType, legalMode]);

  useEffect(() => {
    void loadOffers().catch(console.error);
  }, [loadOffers]);

  useEffect(() => {
    void fetchPorts().then(setPorts).catch(console.error);
    void fetchBerryShowcase().then(setBerry).catch(console.error);
  }, []);

  const selectedOffer = useMemo(
    () => offers.find((o) => o.id === selectedId) ?? null,
    [offers, selectedId]
  );

  useEffect(() => {
    if (!selectedOffer) {
      setPricing(null);
      return;
    }
    void fetchPricing(selectedOffer.base_amount_eur)
      .then(setPricing)
      .catch(console.error);
  }, [selectedOffer]);

  const onSelectLeg = (leg: VoyageLeg) => {
    setActiveLegId(leg.id);
    if (leg.offer_id) {
      setSelectedId(leg.offer_id);
      setView("berry");
    }
  };

  const legalLabel = (mode: LegalMode) =>
    mode === "co_navigation" ? "Mode A — co-navigation" : "Mode B — charter commercial";

  return (
    <div className="app-shell">
      <header>
        <div>
          <h1>NaviBoat</h1>
          <p>Carte mondiale — coque nue, skipper, cabine et legs · tarif coûtant + 0,01 €</p>
        </div>
        <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
          <button className={view === "explore" ? "" : "secondary"} type="button" onClick={() => setView("explore")}>
            Explorer
          </button>
          <button className={view === "berry" ? "" : "secondary"} type="button" onClick={() => setView("berry")}>
            Berry-Mappemonde
          </button>
          <span className="badge">31 780 marinas · 4 195 AMP · 285 ZEE (BI)</span>
        </div>
      </header>

      <div className="layout">
        <aside className="sidebar">
          {view === "explore" ? (
            <>
              <div className="filters">
                <label>
                  Type d&apos;offre
                  <select
                    value={offerType}
                    onChange={(e) => setOfferType(e.target.value as OfferType | "")}
                  >
                    {OFFER_TYPES.map((o) => (
                      <option key={o.label} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Régime juridique
                  <select
                    value={legalMode}
                    onChange={(e) => setLegalMode(e.target.value as LegalMode | "")}
                  >
                    {LEGAL_MODES.map((o) => (
                      <option key={o.label} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              {offers.map((o) => (
                <div
                  key={o.id}
                  className={`offer-card${selectedId === o.id ? " selected" : ""}`}
                  onClick={() => setSelectedId(o.id)}
                  onKeyDown={(e) => e.key === "Enter" && setSelectedId(o.id)}
                  role="button"
                  tabIndex={0}
                >
                  <h3>{o.title}</h3>
                  <div className="meta">
                    {o.offer_type} · {legalLabel(o.legal_mode)}
                  </div>
                  {o.daily_cost_cap_per_person_eur != null && (
                    <div className="meta">Plafond Mode A : {o.daily_cost_cap_per_person_eur} € / jour / pers.</div>
                  )}
                  <div className="price-line">Base : {o.base_amount_eur.toFixed(2)} €</div>
                </div>
              ))}
            </>
          ) : (
            berry && (
              <div>
                <section className="showcase">
                  <h2>{berry.title}</h2>
                  <p className="meta">
                    {berry.total_distance_nm?.toLocaleString("fr-FR")} milles nautiques · départ{" "}
                    {berry.departure_date} · équipage de {berry.crew_size}
                  </p>
                  <div className="leg-list">
                    {berry.legs.map((leg) => (
                      <div
                        key={leg.id}
                        className={`leg-item${activeLegId === leg.id ? " active" : ""}`}
                        onClick={() => onSelectLeg(leg)}
                        role="button"
                        tabIndex={0}
                        onKeyDown={(e) => e.key === "Enter" && onSelectLeg(leg)}
                      >
                        <span>
                          #{leg.leg_index + 1} {leg.origin_port_id} → {leg.dest_port_id}
                        </span>
                        <span>{leg.distance_nm ?? "—"} mn</span>
                      </div>
                    ))}
                  </div>
                  <p className="meta" style={{ marginTop: "0.5rem" }}>
                    Cliquez un leg sur la carte ou dans la liste pour réserver un poste (séquestre au départ du leg).
                  </p>
                </section>
              </div>
            )
          )}

          {pricing && selectedOffer && (
            <div className="breakdown">
              <strong>Ventilation « coût + 0,01 € »</strong>
              <div>Quote-part / base : {pricing.base_amount_eur.toFixed(2)} €</div>
              <div>Frais paiement / séquestre (refacturation) : {pricing.psp_fee_eur.toFixed(2)} €</div>
              <div>Frais NaviBoat : {pricing.naviboat_fee_eur.toFixed(2)} €</div>
              <div>
                <strong>Total : {pricing.total_eur.toFixed(2)} €</strong>
              </div>
            </div>
          )}
        </aside>

        <MapView
          ports={ports}
          offers={offers}
          selectedOfferId={selectedId}
          showcaseLegs={view === "berry" && berry ? berry.legs : []}
          activeLegId={activeLegId}
          onSelectLeg={onSelectLeg}
        />
      </div>
    </div>
  );
}