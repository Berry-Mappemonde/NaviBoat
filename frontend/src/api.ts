import { naviboatApiOrigin } from "./apiOrigin";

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
  checkout_base_amount_cents?: number;
  has_host?: boolean;
  vessel?: {
    name: string;
    flag_state: string;
    length_m: number | null;
    cabins: number | null;
    capacity: number | null;
  } | null;
  commercial_verification?: { nuc: boolean; insurance: boolean; skipper: boolean | null } | null;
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
  catalog_kind?: "expedition" | "example" | "publisher";
  price_on_request?: boolean;
  price_source?: string | null;
  stage_leg_id?: string | null;
  vessel_id?: string | null;
  skipper_credential_id?: string | null;
  insurance_policy_id?: string | null;
  published_at?: string | null;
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

export type SourceValue = string | number | boolean | null | SourceValue[] | { [key: string]: SourceValue };

export interface VoyageLeg {
  id: string;
  voyage_id: string;
  leg_index: number;
  origin_port_id: string;
  dest_port_id: string;
  distance_nm: number | null;
  source_distance_nm: number | null;
  route: { type: "LineString"; coordinates: [longitude: number, latitude: number][] } | null;
  departure_at: string | null;
  arrival_eta: string | null;
  berths_total: number | null;
  berths_left: number | null;
  offer_id: string | null;
  cabin_offer_id?: string | null;
}

interface RouteStatus {
  degraded: boolean;
  degraded_reason: string | null;
}

export interface ZoneCrossing {
  name?: string | null;
  geoname?: string | null;
  mrgid?: number | string | null;
  source_id?: string;
}

export interface VoyageLegDetail extends VoyageLeg, RouteStatus {
  weather_window: SourceValue;
  formalities: SourceValue;
  mpa_eez_alerts: {
    eez_crossings: ZoneCrossing[] | null;
    eez_source: string | null;
    eez_observation: { eez: ZoneCrossing | null; lat: number; lon: number } | null;
    partner_eez: SourceValue[];
    mpa_crossings: ZoneCrossing[] | null;
    partner_mpa_count: number | null;
  } | null;
}

export interface Voyage extends RouteStatus {
  id: string;
  title: string;
  showcase_flag: boolean;
  total_distance_nm: number | null;
  distance_is_approximate: boolean | null;
  planned_stopovers: number | null;
  vessel_acquired: boolean | null;
  expedition_summary: string | null;
  departure_date: string | null;
  crew_size: number | null;
  planned_route_note: string | null;
  routed_distance_nm: number | null;
  distance_gap_nm: number | null;
  official_source: string | null;
  route_source: string | null;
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
  constructor(
    public readonly status: number,
    message: string,
    public readonly detail?: string,
    public readonly retryAfterSeconds?: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export class NetworkError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "NetworkError";
  }
}

function retryAfter(response: Response) {
  const seconds = Number(response.headers.get("Retry-After"));
  return Number.isFinite(seconds) && seconds > 0 ? seconds : undefined;
}

function apiUrl(path: string): string {
  return `${naviboatApiOrigin()}/api${path}`;
}

function documentTransferUrl(link: string): URL {
  const origin = naviboatApiOrigin();
  const base = origin || window.location.origin;
  const url = new URL(link, `${base}/`);
  if (url.origin !== new URL(base).origin || !url.pathname.startsWith("/api/documents/")) {
    throw new Error("Invalid document transfer link.");
  }
  return url;
}

async function read<T>(path: string, resource: string, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(apiUrl(path), { signal });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new NetworkError(`Could not load ${resource}. Check your connection and retry.`);
  }

  if (!response.ok) {
    const body: { detail?: unknown } | null = await response.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? body.detail : undefined;
    throw new ApiError(response.status, `Could not load ${resource} (HTTP ${response.status}).${detail ? ` ${detail}` : ""}`,
      detail, retryAfter(response));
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

export async function fetchPortsByIds(ids: readonly string[], signal?: AbortSignal) {
  const requests: Promise<Port[]>[] = [];
  for (let start = 0; start < ids.length; start += 100) {
    const query = new URLSearchParams();
    for (const id of ids.slice(start, start + 100)) query.append("ids", id);
    requests.push(read<Port[]>(`/ports?${query}`, "ports", signal));
  }
  return (await Promise.all(requests)).flat();
}

export function searchPorts(q: string, signal?: AbortSignal) {
  const query = new URLSearchParams({ q, limit: "40" });
  return read<Port[]>(`/ports?${query}`, "port search", signal);
}

export type ViewportPort = Pick<Port, "id" | "name" | "latitude" | "longitude">;
export type PortCluster = Pick<Port, "latitude" | "longitude"> & { count: number };
export type VectorLayer = "mpas" | "eezs";

interface ViewportPage {
  clusters: PortCluster[];
  ports: ViewportPort[];
  next_cursor: string | null;
}

export function fetchViewportPorts(bbox: string, zoom: number, after: string | null, signal: AbortSignal) {
  const query = new URLSearchParams({ bbox, zoom: String(zoom) });
  if (after) query.set("after", after);
  return read<ViewportPage>(`/geo/ports?${query}`, "map ports", signal);
}

interface AreaContext {
  id: string;
  name: string;
  source_id: string;
  source_version: string;
  sovereignty: string | null;
  jurisdiction: string | null;
  source?: string | null;
  contour_withheld?: boolean;
}

export interface MpaCatalog {
  protectedseas: number;
  protectedseas_without_contour: number;
  unesco: number;
  natura2000: number;
}

export interface PortContext {
  port: Port;
  mpas: AreaContext[];
  eezs: AreaContext[];
  mpa_catalog?: MpaCatalog;
}

export function fetchPortContext(id: string, signal?: AbortSignal) {
  return read<PortContext>(`/geo/ports/${encodeURIComponent(id)}/context`, "port context", signal);
}

export function fetchBerryShowcase(signal?: AbortSignal) {
  return read<Voyage>("/voyages/showcase/berry-mappemonde", "Berry-Mappemonde", signal);
}

export function fetchVoyageLeg(voyageId: string, index: number, signal?: AbortSignal) {
  return read<VoyageLegDetail>(
    `/voyages/${encodeURIComponent(voyageId)}/legs/${index}`, "voyage leg", signal,
  );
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

export function fetchRentalAvailability(id: string, start: string, end: string, signal: AbortSignal) {
  const qs = new URLSearchParams({ start_date: start, end_date: end });
  return read<{ available: boolean; reason: string | null }>(
    `/offers/${encodeURIComponent(id)}/availability?${qs}`, "rental availability", signal,
  );
}

export type UserRole = "guest" | "crew" | "captain" | "owner" | "ops_compliance" | "finance" | "admin";

export interface AccountUser {
  id: string;
  full_name: string;
  email: string;
  role: UserRole;
}

export interface VesselInput {
  name: string;
  registration_number: string;
  flag_state: string;
  metadata?: Record<string, unknown>;
}

export interface Vessel extends VesselInput {
  id: string;
  nuc_verified: boolean;
  nuc_verified_at: string | null;
}

export type CredentialType = "capitaine_200" | "bacpn" | "titre_etranger";
export interface CredentialInput {
  credential_type: CredentialType;
  reference_number: string;
  issued_at: string;
  expires_at: string;
}

export interface Credential extends CredentialInput {
  id: string;
  verified_at: string | null;
}

export interface CredentialGrant {
  publisher_id: string;
  publisher_email: string;
  granted_at: string;
}

export interface PolicyInput {
  provider: string;
  policy_number: string;
  passenger_liability_covered: boolean;
  valid_from: string;
  valid_until: string;
}

export interface Policy extends PolicyInput {
  id: string;
  vessel_id: string;
  verified_at: string | null;
}

export interface NauticalCVInput {
  summary: string;
  miles_logged: number;
}

export interface NauticalCV extends NauticalCVInput {
  id: string;
  id_verified_at: string | null;
  cv_verified_at: string | null;
}

export type EvidenceKind = "vessel_nuc" | "skipper_license" | "passenger_liability" | "identity" | "nautical_cv";
export type EntityType = "vessel" | "skipper_credential" | "insurance_policy" | "nautical_cv";
export type ReviewDecision = "approved" | "rejected";
type EvidenceStatus = "pending" | ReviewDecision;

export interface EvidenceTarget {
  entity_type: EntityType;
  entity_id: string;
  doc_kind: EvidenceKind;
}

export interface EvidenceDocument extends EvidenceTarget {
  id: string;
  owner_user_id: string;
  status: EvidenceStatus;
  sha256: string;
  rejection_reason: string | null;
  uploaded_at: string | null;
}

export interface ReviewDocument extends EvidenceDocument {
  stale: boolean;
  subject: Vessel | Credential | Policy | NauticalCV | null;
}

export interface ReviewAudit {
  document_id: string;
  sequence_no: number;
  actor_id: string | null;
  created_at: string;
  status: ReviewDecision;
  reason: string;
}

export interface OfferDraft {
  offer_type: OfferType;
  legal_mode: LegalMode;
  title: string;
  description: string | null;
  origin_port_id: string | null;
  dest_port_id: string | null;
  voyage_id: string | null;
  voyage_leg_id: string | null;
  base_amount_cents: number;
  daily_cost_cap_per_person_cents: number | null;
  skipper_equal_share: boolean;
  zero_profit_acknowledged: boolean;
  deposit_amount_cents: number | null;
  vessel_id: string | null;
  skipper_credential_id: string | null;
  insurance_policy_id: string | null;
}

export const mayPublish = (user: AccountUser) => ["captain", "owner", "admin"].includes(user.role);
export const mayReview = (user: AccountUser) => ["ops_compliance", "admin"].includes(user.role);

async function apiFailure(response: Response): Promise<never> {
  const body: { detail?: unknown } | null = await response.json().catch(() => null);
  if (typeof body?.detail === "string") throw new ApiError(response.status, body.detail, body.detail);
  if (Array.isArray(body?.detail)) {
    const messages = body.detail.map((item: { msg?: string }) => item.msg).filter(Boolean);
    if (messages.length) throw new ApiError(response.status, messages.join(". "), messages.join(". "));
  }
  throw new ApiError(response.status, `Request failed (HTTP ${response.status}).`);
}

function authorization(token: string) {
  return { Authorization: `Bearer ${token}` };
}

async function request<T>(path: string, token?: string, method = "GET", body?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await fetch(apiUrl(path), {
    method,
    signal,
    headers: {
      ...(token ? authorization(token) : {}),
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) return apiFailure(response);
  return response.status === 204 ? undefined as T : response.json();
}

export async function authenticate(email: string, password: string, name?: string) {
  const { access_token } = await request<{ access_token: string }>(
    name === undefined ? "/auth/login" : "/auth/register", undefined, "POST",
    { email, password, ...(name === undefined ? {} : { full_name: name }) },
  );
  return { token: access_token, user: await getAccount(access_token) };
}

export const getAccount = (token: string, signal?: AbortSignal) =>
  request<AccountUser>("/me", token, "GET", undefined, signal);

interface Transfer {
  url: string;
  method: "GET" | "PUT";
}

async function transfer(link: Transfer, token: string, file?: File): Promise<Response> {
  const url = documentTransferUrl(link.url);
  const response = await fetch(url, {
    method: link.method,
    headers: authorization(token),
    body: file,
  });
  if (!response.ok) return apiFailure(response);
  return response;
}

function records<T, Input>(path: string, token: string) {
  return {
    list: (signal?: AbortSignal) => request<T[]>(path, token, "GET", undefined, signal),
    create: (body: Input) => request<T>(path, token, "POST", body),
    replace: (id: string, body: Input) => request<T>(`${path}/${encodeURIComponent(id)}`, token, "PUT", body),
    archive: (id: string) => request<void>(`${path}/${encodeURIComponent(id)}`, token, "DELETE"),
  };
}

export function accountApi(token: string) {
  const documentPath = (id: string) => `/documents/${encodeURIComponent(id)}`;
  const offerPath = (id: string) => `/offers/${encodeURIComponent(id)}`;
  const publishersPath = (id: string) => `/skipper-credentials/${encodeURIComponent(id)}/publishers`;
  return {
    vessels: records<Vessel, VesselInput>("/vessels", token),
    credentials: records<Credential, CredentialInput>("/skipper-credentials", token),
    availableCredentials: (signal?: AbortSignal) =>
      request<Credential[]>("/skipper-credentials/available", token, "GET", undefined, signal),
    credentialGrants: (id: string, signal?: AbortSignal) =>
      request<CredentialGrant[]>(publishersPath(id), token, "GET", undefined, signal),
    shareCredential: (id: string, email: string) =>
      request<CredentialGrant>(publishersPath(id), token, "PUT", { publisher_email: email }),
    revokeCredential: (id: string, publisherId: string) =>
      request<void>(`${publishersPath(id)}/${encodeURIComponent(publisherId)}`, token, "DELETE"),
    policies: records<Policy, PolicyInput & { vessel_id?: string }>("/insurance-policies", token),
    cv: (signal?: AbortSignal) => request<NauticalCV | null>("/nautical-cvs/me", token, "GET", undefined, signal),
    saveCV: (body: NauticalCVInput) => request<NauticalCV>("/nautical-cvs/me", token, "PUT", body),
    archiveCV: () => request<void>("/nautical-cvs/me", token, "DELETE"),
    documents: (signal?: AbortSignal) => request<EvidenceDocument[]>("/documents", token, "GET", undefined, signal),
    withdraw: (id: string) => request<void>(documentPath(id), token, "DELETE"),
    upload: async (target: EvidenceTarget, file: File) => {
      if (!file.size || file.size > 5 * 1024 * 1024) throw new Error("Choose a file up to 5 MiB.");
      const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
      const sha256 = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
      const doc = await request<EvidenceDocument>("/documents", token, "POST", { ...target, sha256 });
      const link = await request<Transfer>(`${documentPath(doc.id)}/upload-url`, token, "POST");
      await transfer(link, token, file);
    },
    download: async (doc: EvidenceDocument) => {
      const link = await request<Transfer>(`${documentPath(doc.id)}/download-url`, token);
      const response = await transfer(link, token);
      const url = URL.createObjectURL(await response.blob());
      const file = document.createElement("a");
      file.href = url;
      file.download = `${doc.doc_kind}-${doc.id}`;
      file.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    },
    queue: (signal?: AbortSignal) => request<ReviewDocument[]>("/compliance/queue", token, "GET", undefined, signal),
    audit: (signal?: AbortSignal) => request<ReviewAudit[]>("/compliance/audit", token, "GET", undefined, signal),
    review: (id: string, status: ReviewDecision, reason: string) =>
      request<EvidenceDocument>(`/compliance/${encodeURIComponent(id)}/review`, token, "POST", { status, reason }),
    offers: (signal?: AbortSignal) => request<Offer[]>("/offers/mine", token, "GET", undefined, signal),
    createDraft: (body: OfferDraft) => request<Offer>("/offers", token, "POST", body),
    updateDraft: (id: string, body: Omit<OfferDraft, "offer_type">) => request<Offer>(offerPath(id), token, "PATCH", body),
    publish: (id: string) => request<Offer>(`${offerPath(id)}/publish`, token, "POST"),
    unpublish: (id: string) => request<Offer>(offerPath(id), token, "PATCH", { is_active: false }),
  };
}

export type AccountApi = ReturnType<typeof accountApi>;

export type EscrowStatus = "authorized" | "capture_scheduled" | "captured" | "payout_pending" |
  "paid_out" | "voided" | "refunded" | "disputed";
export type EscrowEvent = "departure" | "arrival" | "release" | "cancel" | "dispute";

export interface BookingView {
  booking: {
    id: string;
    offer_id?: string;
    status: string;
    simulation: boolean;
    start_date: string | null;
    end_date: string | null;
    seats_reserved: number | null;
    contract_reference: string | null;
  };
  escrow: {
    id: string;
    status: EscrowStatus;
    capture_trigger: "leg_departure" | "leg_arrival" | "checkin";
    authorized_amount_cents?: number;
    deposit_amount_cents: number | null;
    deposit_released_at: string | null;
    capture_scheduled_at: string | null;
    captured_at: string | null;
    payout_pending_at: string | null;
    released_at: string | null;
  };
  cash_box: {
    items: { id: number; description: string; amount_cents: number }[];
    days: number;
    daily_cap_per_person_cents: number;
    people: number | null;
    actual_cost_cents: number;
    actual_daily_share_per_person_cents: number | null;
    skipper_equal_share_cents: number | null;
    skipper_contribution_cents: number | null;
    guest_refund_cents: number;
    settled_at: string | null;
  } | null;
  invoice: {
    number: string | null;
    net_amount_cents: number;
    vat_amount_cents: number;
    gross_amount_cents: number;
    vat_rate_bps: number;
  } | null;
}

export interface BookingReceipt extends BookingView {
  pricing: PriceBreakdown;
  booking_token: string;
}

interface BookingRequest {
  offer_id: string;
  guest_name: string;
  simulation: boolean;
  expected_total_amount_cents: number;
  start_date?: string;
  end_date?: string;
  seats_requested?: number;
}

async function bookingRequest<T>(path: string, key?: string, token?: string, body?: BookingRequest, accountToken?: string): Promise<T> {
  const headers = new Headers();
  if (token) headers.set("Booking-Token", token);
  if (accountToken) headers.set("Authorization", `Bearer ${accountToken}`);
  if (key) headers.set("Idempotency-Key", key);
  if (body) headers.set("Content-Type", "application/json");
  let response: Response;
  try {
    response = await fetch(apiUrl(`/bookings${path}`), {
      method: key ? "POST" : "GET",
      headers,
      body: body && JSON.stringify(body),
    });
  } catch {
    throw new NetworkError("The booking simulation could not reach the server. Check your connection and retry.");
  }
  const data = await response.json();
  if (!response.ok) {
    const detail = typeof data?.detail === "string" ? data.detail : undefined;
    throw new ApiError(response.status, detail ??
      `The booking simulation could not complete (HTTP ${response.status}).`, detail, retryAfter(response));
  }
  return data;
}

export function newBookingKey() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), value =>
    value.toString(16).padStart(2, "0")).join("");
}

export function submitBooking(body: BookingRequest, key: string, accountToken?: string) {
  return bookingRequest<BookingReceipt>("", key, undefined, body, accountToken);
}

export function readBooking(id: string, token: string) {
  return bookingRequest<BookingView>(`/${encodeURIComponent(id)}`, undefined, token);
}

export function progressEscrow(id: string, event: EscrowEvent, key: string, token: string) {
  return bookingRequest<BookingView["escrow"]>(`/escrow/${encodeURIComponent(id)}/${event}`, key, token);
}

export function issueBookingInvoice(id: string, key: string, token: string) {
  return bookingRequest<NonNullable<BookingView["invoice"]>>(`/${encodeURIComponent(id)}/invoice`, key, token);
}


export type MessageContext = { booking_id: string } | { offer_id: string };
export interface Message {
  id: number;
  thread_id: string;
  offer_id: string;
  booking_id: string | null;
  body: string;
  created_at: string;
}
export interface InboxEntry extends Message {
  offer_title: string;
  counterpart_name: string;
  sent_by_you: boolean;
}

export const messagePageSize = 50;
type MessageSelector = MessageContext | { thread_id: string };

export function fetchMessages(token: string, context?: MessageSelector, beforeId?: number, signal?: AbortSignal) {
  const query = new URLSearchParams({ limit: String(messagePageSize), ...context });
  if (beforeId) query.set("before_id", String(beforeId));
  return request<InboxEntry[]>(`/messages?${query}`, token, "GET", undefined, signal);
}

export const sendMessage = (token: string, context: MessageSelector, body: string) =>
  request<Message>("/messages", token, "POST", { ...context, body });

export type CheckPhase = "check_in" | "check_out";
export type Checklist = Record<"hull_and_deck" | "safety_equipment" | "cabin_and_gear", boolean>;
export interface CheckPhoto {
  media_type: string;
  content_base64: string;
}
export interface CheckEvent {
  id: number;
  phase: CheckPhase;
  checklist_json: Checklist;
  photo_ids: string[];
  photo_refs_json: string[];
  notes: string | null;
  recorded_at: string;
  recorded_by: string;
}
export type ParticipantRole = "guest" | "skipper_owner";
export type WeatherType = "bms" | "named_storm" | "government_warning";
export interface CharterContract {
  contract_sha256: string;
  terms_text: string;
  signed_by_guest_at: string | null;
  signed_by_host_at: string | null;
  weather_clause_triggered: boolean;
  weather_trigger_type: WeatherType | null;
  weather_notice_reference: string | null;
}
export interface BookingTrust {
  actor_user_id: string;
  role: ParticipantRole;
  has_counterpart: boolean;
  check_in_available: boolean;
  check_out_available: boolean;
  review_available: boolean;
  can_sign: boolean;
  can_record_weather: boolean;
  check_events: CheckEvent[];
  reviews: {
    reviewer_user_id: string;
    role: ParticipantRole;
    rating: number;
    comment: string | null;
  }[];
  contract: CharterContract | null;
}
export interface ParticipantBooking {
  id: string;
  offer_id: string;
  offer_title: string;
  legal_mode: LegalMode;
  role: ParticipantRole;
  status: string;
}

const bookingPath = (id: string) => `/bookings/${encodeURIComponent(id)}`;

export const listParticipantBookings = (token: string, signal?: AbortSignal) =>
  request<ParticipantBooking[]>("/bookings", token, "GET", undefined, signal);
export const confirmParticipantBooking = (token: string, id: string, key: string) =>
  bookingRequest<ParticipantBooking>(`/${encodeURIComponent(id)}/confirm`, key, undefined, undefined, token);
export const fetchBookingTrust = (token: string, id: string, signal?: AbortSignal) =>
  request<BookingTrust>(`${bookingPath(id)}/trust`, token, "GET", undefined, signal);
export const postBookingReview = (token: string, id: string, rating: number, comment: string) =>
  request<BookingTrust["reviews"][number]>(`${bookingPath(id)}/reviews`, token, "POST", { rating, comment });
export const postCheckEvent = (token: string, id: string, phase: CheckPhase, checklist: Checklist,
  photos: CheckPhoto[], notes: string) =>
  request<CheckEvent>(`${bookingPath(id)}/check-events`, token, "POST",
    { phase, checklist_json: checklist, photos, notes });
export async function fetchCheckPhoto(token: string, bookingId: string, photoId: string) {
  const response = await fetch(apiUrl(`${bookingPath(bookingId)}/check-photos/${encodeURIComponent(photoId)}`), {
    headers: authorization(token),
  });
  if (!response.ok) return apiFailure(response);
  return response.blob();
}
export const readCharterContract = async (id: string, bookingToken: string, signal?: AbortSignal) => {
  const response = await fetch(apiUrl(`${bookingPath(id)}/contract`), {
    signal, headers: { "Booking-Token": bookingToken },
  });
  if (!response.ok) return apiFailure(response);
  return response.json() as Promise<CharterContract>;
};

export const signCharterContract = (token: string, id: string, hash: string) =>
  request<CharterContract>(`${bookingPath(id)}/contract/sign`, token, "POST", { contract_sha256: hash });
export const recordWeatherClause = (token: string, id: string, type: WeatherType, reference: string) =>
  request<{ contract: CharterContract; escrow: BookingView["escrow"] }>(
    `${bookingPath(id)}/weather-clause`, token, "POST",
    { weather_trigger_type: type, notice_reference: reference });

export interface RoutePosition {
  lat: number;
  lon: number;
  last_known_at: string;
}
export interface VoyageTracking {
  voyage_id: string;
  leg_index: number | null;
  status: "planned" | "underway" | "arrived" | "unavailable";
  source: "naviguide" | null;
  demo_mode: true;
  departure_at: string | null;
  arrival_eta: string | null;
  route_point_count: number;
  progress_percent: number | null;
  position: RoutePosition | null;
}
export const fetchVoyageTracking = (voyageId: string, legIndex?: number, signal?: AbortSignal) =>
  request<VoyageTracking>(
    `/voyages/${encodeURIComponent(voyageId)}/tracking${legIndex === undefined ? "" : `?leg_index=${legIndex}`}`,
    undefined, "GET", undefined, signal);
export const recordDemoEmergency = (token: string, voyageId: string, legIndex: number) =>
  request<{ id: number; demo_mode: true }>(
    `/voyages/${encodeURIComponent(voyageId)}/emergency`, token, "POST", { leg_index: legIndex });

export interface ExpeditionGearItem {
  id: string | null;
  query: string;
  title: string | null;
  merchant: string | null;
  merchant_domain: string | null;
  price_amount_minor: number | null;
  price_currency: string | null;
  price_source: "channel3" | null;
  affiliate: { label: string; url: string | null; attribution: "active" | "inactive" };
  donation: {
    target_amount_minor: number | null;
    funded_amount_minor: number;
    funded_pct: number | null;
    fully_funded: boolean;
    donation_count: number;
    buy_url: string | null;
    buy_hidden: boolean;
  };
}

export interface ExpeditionGearList {
  title: string;
  degraded: boolean;
  degraded_code: "channel3_key_missing" | "channel3_no_price" | null;
  channel3_configured: boolean;
  affiliate_label: string;
  association_spends_via_channel3: false;
  paypal_sandbox: boolean;
  items: ExpeditionGearItem[];
}

export interface GearDonationStart {
  sandbox: true;
  order_id: string;
  approve_url: string;
  amount: string;
  currency: string;
  project_id: string;
}

export function fetchExpeditionGear(signal?: AbortSignal) {
  return read<ExpeditionGearList>("/expedition/gear", "expedition equipment", signal);
}

export function createGearDonation(projectId: string, amount: string) {
  return request<GearDonationStart>(
    `/expedition/gear/${encodeURIComponent(projectId)}/donations`,
    undefined, "POST", { amount },
  );
}

export function captureGearDonation(orderId: string) {
  return request<ExpeditionGearList>(
    `/expedition/gear/donations/${encodeURIComponent(orderId)}/capture`,
    undefined, "POST",
  );
}
