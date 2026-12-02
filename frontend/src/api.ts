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
  base_amount_eur: number;
  daily_cost_cap_per_person_eur: number | null;
}

export interface Port {
  id: string;
  name: string;
  latitude: number;
  longitude: number;
  country_code: string;
}

export interface VoyageLeg {
  id: string;
  leg_index: number;
  origin_port_id: string;
  dest_port_id: string;
  distance_nm: number | null;
  offer_id: string | null;
}

export interface Voyage {
  id: string;
  title: string;
  showcase_flag: boolean;
  total_distance_nm: number | null;
  departure_date: string | null;
  crew_size: number | null;
  legs: VoyageLeg[];
}

export interface PriceBreakdown {
  base_amount_eur: number;
  psp_fee_eur: number;
  naviboat_fee_eur: number;
  total_eur: number;
  currency: string;
}

const API = "/api";

export async function fetchOffers(params: Record<string, string>): Promise<Offer[]> {
  const qs = new URLSearchParams(params).toString();
  const res = await fetch(`${API}/offers?${qs}`);
  if (!res.ok) throw new Error("Failed to load offers");
  return res.json();
}

export async function fetchPorts(): Promise<Port[]> {
  const res = await fetch(`${API}/ports?limit=500`);
  if (!res.ok) throw new Error("Failed to load ports");
  return res.json();
}

export async function fetchBerryShowcase(): Promise<Voyage> {
  const res = await fetch(`${API}/voyages/showcase/berry-mappemonde`);
  if (!res.ok) throw new Error("Showcase voyage not available");
  return res.json();
}

export async function fetchPricing(base: number): Promise<PriceBreakdown> {
  const res = await fetch(`${API}/pricing/preview?base_amount_eur=${base}`);
  if (!res.ok) throw new Error("Pricing preview failed");
  return res.json();
}