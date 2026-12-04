export type OfferType = "bareboat" | "skippered_charter" | "cabin" | "voyage_leg";
export type LegalMode = "co_navigation" | "commercial_charter";

export interface Offer {
  id: string;
  offer_type: OfferType;
  legal_mode: LegalMode;
  title: string;
  description: string | null;
  origin_port_id: string | null;
  dest_port_id: string | null;
  voyage_id: string | null;
  voyage_leg_id: string | null;
  base_amount_eur: number;
  base_amount_cents: number;
  currency: string;
  daily_cost_cap_per_person_eur: number | null;
  daily_cost_cap_per_person_cents: number | null;
  zero_profit_acknowledged: boolean;
  skipper_equal_share: boolean;
  nuc_flag: boolean | null;
  skipper_credential: string | null;
  passenger_liability_insurance_ref: string | null;
  deposit_amount_eur: number | null;
  deposit_amount_cents: number | null;
  is_active: boolean;
}

export interface OfferCompliance {
  valid: boolean;
  errors: string[];
}

export interface Port {
  id: string;
  name: string;
  latitude: number;
  longitude: number;
  country_code: string;
  region: string | null;
  is_marina: boolean;
}

export interface VoyageLeg {
  id: string;
  voyage_id: string;
  leg_index: number;
  origin_port_id: string;
  dest_port_id: string;
  distance_nm: number | null;
  departure_at: string | null;
  arrival_eta: string | null;
  berths_total: number | null;
  berths_left: number | null;
  offer_id: string | null;
}

export interface Voyage {
  id: string;
  title: string;
  showcase_flag: boolean;
  total_distance_nm: number | null;
  departure_date: string | null;
  crew_size: number | null;
  planned_route_note: string | null;
  legs: VoyageLeg[];
}

export interface PriceBreakdown {
  base_amount_eur: number;
  psp_fee_eur: number;
  naviboat_fee_eur: number;
  total_eur: number;
  base_amount_cents: number;
  psp_fee_cents: number;
  naviboat_fee_cents: number;
  total_amount_cents: number;
  currency: string;
  label_naviboat_fee: string | null;
}

interface CatalogCounts {
  marinas: number;
  mpas: number;
  eezs: number;
}

export interface CatalogStats {
  reference_catalog: CatalogCounts;
  ingested_counts: CatalogCounts;
  ports_seeded: number;
  offers_count: number;
  marinas_reference_count: number;
  mpa_reference_count: number;
  eez_reference_count: number;
  last_geo_ingest_runs: {
    source_version: string;
    entity_kind: string;
    record_count: number;
    ingested_at: string;
  }[];
}

export class ApiError extends Error {
  constructor(public readonly status: number, message: string) {
    super(message);
    this.name = "ApiError";
  }
}

const API = "/api";

async function read<T>(path: string, resource: string, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API}${path}`, { signal });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new Error(`Could not load ${resource}. Check your connection and retry.`);
  }

  if (!response.ok) {
    const body: { detail?: unknown } | null = await response.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? ` ${body.detail}` : "";
    throw new ApiError(response.status, `Could not load ${resource} (HTTP ${response.status}).${detail}`);
  }
  const data = await response.json();
  if (data === null || typeof data !== "object") {
    throw new Error(`Could not load ${resource}. The API returned an invalid response.`);
  }
  return data;
}

export function fetchOffers(params: Record<string, string>, signal?: AbortSignal) {
  const qs = new URLSearchParams(params).toString();
  return read<Offer[]>(qs ? `/offers?${qs}` : "/offers", "offers", signal);
}

export function fetchOffer(id: string, signal?: AbortSignal) {
  return read<Offer>(`/offers/${encodeURIComponent(id)}`, "offer details", signal);
}

export function fetchOfferCompliance(id: string, signal?: AbortSignal) {
  return read<OfferCompliance>(`/offers/${encodeURIComponent(id)}/compliance`, "structural check", signal);
}

export function fetchPorts(signal?: AbortSignal) {
  return read<Port[]>("/ports?limit=500", "ports", signal);
}

export function fetchBerryShowcase(signal?: AbortSignal) {
  return read<Voyage>("/voyages/showcase/berry-mappemonde", "Berry-Mappemonde", signal);
}

export function fetchVoyages(signal?: AbortSignal) {
  return read<Voyage[]>("/voyages", "voyage legs", signal);
}

export function fetchCatalogStats(signal?: AbortSignal) {
  return read<CatalogStats>("/ports/catalog/stats", "catalogue counts", signal);
}

export function fetchPricing(baseEur: number, signal?: AbortSignal) {
  const qs = new URLSearchParams({ base_amount_eur: String(baseEur) });
  return read<PriceBreakdown>(`/pricing/preview?${qs}`, "price preview", signal);
}

export function fetchPricingCents(baseCents: number, signal?: AbortSignal) {
  const qs = new URLSearchParams({ base_amount_cents: String(baseCents) });
  return read<PriceBreakdown>(`/pricing/preview?${qs}`, "price preview", signal);
}
