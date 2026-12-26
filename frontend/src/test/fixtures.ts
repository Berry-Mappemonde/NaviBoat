import type { CatalogStats, Offer, Port, PriceBreakdown, Voyage, VoyageLeg } from "../api";

// API response fixtures for deterministic tests. The browser suite uses the real seed instead.
export const ports: Port[] = [
  { id: "origin", name: "Cádiz", region: "Andalusia", country_code: "ES", latitude: 36.5, longitude: -6.3, is_marina: true },
  { id: "arrival", name: "Lorient", region: "Brittany", country_code: "FR", latitude: 47.7, longitude: -3.4, is_marina: true },
];

export const bareboat: Offer = {
  id: "offer-boat",
  title: "Test bareboat",
  offer_type: "bareboat",
  legal_mode: "commercial_charter",
  base_amount_eur: 50,
  base_amount_cents: 5000,
  currency: "EUR",
  description: null,
  origin_port_id: "origin",
  dest_port_id: null,
  voyage_id: null,
  voyage_leg_id: null,
  daily_cost_cap_per_person_eur: null,
  daily_cost_cap_per_person_cents: null,
  zero_profit_acknowledged: false,
  skipper_equal_share: false,
  nuc_flag: true,
  skipper_credential: "Test certificate",
  passenger_liability_insurance_ref: "Test policy",
  deposit_amount_eur: 120,
  deposit_amount_cents: 12000,
  is_active: true,
};

export const legOffer: Offer = {
  ...bareboat,
  id: "offer-leg",
  title: "Test co-navigation leg",
  offer_type: "voyage_leg",
  legal_mode: "co_navigation",
  origin_port_id: "origin",
  dest_port_id: "arrival",
  voyage_id: "voyage-berry",
  voyage_leg_id: "leg-one",
  base_amount_eur: 45,
  base_amount_cents: 4500,
  daily_cost_cap_per_person_eur: 42,
  daily_cost_cap_per_person_cents: 4200,
  zero_profit_acknowledged: true,
  skipper_equal_share: true,
  nuc_flag: null,
  skipper_credential: null,
  passenger_liability_insurance_ref: null,
  deposit_amount_eur: null,
  deposit_amount_cents: null,
};

export const leg: VoyageLeg = {
  id: "leg-one",
  voyage_id: "voyage-berry",
  leg_index: 0,
  origin_port_id: "origin",
  dest_port_id: "arrival",
  offer_id: "offer-leg",
  distance_nm: 900,
  source_distance_nm: null,
  route: null,
  departure_at: "2027-05-17T00:25:00+08:00",
  arrival_eta: "2027-05-20T21:00:00-07:00",
  berths_total: 6,
  berths_left: 5,
};

export const berry: Voyage = {
  id: "voyage-berry",
  title: "Berry-Mappemonde",
  showcase_flag: true,
  total_distance_nm: 39300,
  distance_is_approximate: true,
  planned_stopovers: 17,
  vessel_acquired: false,
  expedition_summary: "The Berry-Mappemonde expedition plans 17 stopovers over approximately 39,300 nautical miles. No vessel has been acquired yet. The expedition will depart after a vessel is acquired. No date has been set. Crew berths and cabins are priced on request.",
  departure_date: null,
  crew_size: null,
  planned_route_note: "illustrative planning route",
  routed_distance_nm: 38624,
  distance_gap_nm: null,
  official_source: "https://berrymappemonde.org",
  route_source: "NAVIGUIDE snapshot",
  degraded: true,
  degraded_reason: "Serving partner snapshot",
  legs: [{ ...leg, departure_at: null, arrival_eta: null, berths_total: null, berths_left: null }],
};

export const price: PriceBreakdown = {
  base_amount_eur: 50,
  psp_fee_eur: 1.70,
  naviboat_fee_eur: 0.01,
  total_eur: 51.71,
  base_amount_cents: 5000,
  psp_fee_cents: 170,
  naviboat_fee_cents: 1,
  total_amount_cents: 5171,
  currency: "EUR",
  label_naviboat_fee: null,
};

export const stats: CatalogStats = {
  reference_catalog: { marinas: 31780, mpas: 4195, eezs: 285 },
  ingested_counts: { marinas: 2, mpas: 0, eezs: 0 },
  ports_seeded: 2,
  offers_count: 2,
  marinas_reference_count: 31780,
  mpa_reference_count: 4195,
  eez_reference_count: 285,
  last_geo_ingest_runs: [],
};
