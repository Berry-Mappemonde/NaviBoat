import type { LegalMode, Offer, OfferType, Port, Voyage, VoyageLeg } from "./api";
import { calendarDate, legalModeLabels, offerTypeLabels } from "./format";

export interface Filters {
  type: OfferType | "";
  mode: LegalMode | "";
  skipper: "bareboat" | "skippered_charter" | "";
  area: string;
  start: string;
  end: string;
  berths: string;
}

export const emptyFilters: Filters = {
  type: "", mode: "", skipper: "", area: "", start: "", end: "", berths: "",
};

export type MarketplaceView = "explore" | "berry" | "equipment";

export interface LocationState {
  view: MarketplaceView;
  offerId: string | null;
  legId: string | null;
  filters: Filters;
}

export function allowsMode(type: Filters["type"], mode: Filters["mode"]) {
  return mode !== "co_navigation" || type === "" || type === "voyage_leg";
}

function positiveInteger(value: string) {
  return /^\d+$/.test(value) && Number.isSafeInteger(Number(value)) && Number(value) > 0;
}

function validDateInput(value: string) {
  return !value || calendarDate(value) === value;
}

export function filterErrors(filters: Filters) {
  const { start, end, berths } = filters;
  const dates = !validDateInput(start) || !validDateInput(end)
    ? "Enter valid calendar dates."
    : start && end && start > end
      ? "Start date must be on or before end date."
      : "";
  return {
    dates,
    berths: berths && !positiveInteger(berths) ? "Enter a positive whole number of berths." : "",
  };
}

export function hasScheduleFilter({ start, end, berths }: Filters) {
  return Boolean(start || end || berths);
}

function readId(value: string | null) {
  return value?.trim() && Array.from(value).length <= 64 &&
    value !== "." && value !== ".." && !value.includes("/") &&
    !Array.from(value).some(char => char.charCodeAt(0) < 32 || char.charCodeAt(0) === 127) ? value : null;
}

export function readLocation(search: string): LocationState {
  const params = new URLSearchParams(search);
  const type = params.get("type") ?? "";
  const mode = params.get("mode") ?? "";
  const skipper = params.get("skipper");
  const requested = params.get("view");
  const view: MarketplaceView = requested === "berry" || requested === "equipment" ? requested : "explore";
  const filters: Filters = {
    type: Object.hasOwn(offerTypeLabels, type) ? type as OfferType : "",
    mode: Object.hasOwn(legalModeLabels, mode) ? mode as LegalMode : "",
    skipper: skipper === "bareboat" || skipper === "skippered_charter" ? skipper : "",
    area: (params.get("area") ?? "").trim().slice(0, 100),
    start: params.get("start") ?? "",
    end: params.get("end") ?? "",
    berths: params.get("berths") ?? "",
  };
  if (!allowsMode(filters.type, filters.mode) || !allowsMode(filters.skipper, filters.mode)) filters.mode = "";
  const errors = filterErrors(filters);
  if (errors.dates) {
    filters.start = "";
    filters.end = "";
  }
  if (errors.berths) filters.berths = "";
  return { view, filters, offerId: readId(params.get("offer")), legId: view === "berry" ? readId(params.get("leg")) : null };
}

export function writeLocation(state: LocationState) {
  const params = new URLSearchParams();
  if (state.view !== "explore") params.set("view", state.view);
  if (state.offerId) params.set("offer", state.offerId);
  if (state.view === "berry" && state.legId) params.set("leg", state.legId);
  for (const [key, value] of Object.entries(state.filters)) {
    if (value.trim()) params.set(key, value.trim());
  }
  const query = params.toString();
  return query ? `?${query}` : "";
}

export function indexLegs(voyages: readonly Voyage[]) {
  return new Map(voyages.flatMap(voyage => voyage.legs.map(leg => [leg.id, leg] as const)));
}

export function findOfferLeg(offer: Offer, legs: ReadonlyMap<string, VoyageLeg>) {
  const legId = offer.voyage_leg_id || offer.stage_leg_id;
  if (!legId || (offer.offer_type !== "voyage_leg" && offer.offer_type !== "cabin")) return undefined;
  const leg = legs.get(legId);
  return leg?.voyage_id === offer.voyage_id ? leg : undefined;
}

export function portName(ports: ReadonlyMap<string, Port>, id: string | null) {
  return (id && ports.get(id)?.name) || "Unknown port";
}

export function filterOffers(
  offers: readonly Offer[],
  filters: Filters,
  ports: ReadonlyMap<string, Port>,
  legs: ReadonlyMap<string, VoyageLeg>,
) {
  const area = filters.area.trim().toLowerCase();
  const { start, end, berths, type, mode, skipper } = filters;
  const errors = filterErrors(filters);
  if (errors.dates || errors.berths) return [];
  return offers.filter(offer => {
    if ((type && offer.offer_type !== type) || (mode && offer.legal_mode !== mode) ||
        (skipper && offer.offer_type !== skipper)) return false;

    if (area && ![offer.origin_port_id, offer.dest_port_id].some(id => {
      const port = id && ports.get(id);
      return port && [port.name, port.region, port.country_code]
        .some(value => value?.toLowerCase().includes(area));
    })) return false;

    if (!hasScheduleFilter(filters)) return true;
    if (offer.catalog_kind === "expedition") return false;
    const leg = findOfferLeg(offer, legs);
    if (!leg) return false;
    const departure = calendarDate(leg.departure_at);
    const arrival = calendarDate(leg.arrival_eta);
    if (berths && offer.offer_type !== "voyage_leg") return false;
    return Boolean(departure && arrival && departure <= arrival &&
      (!start || arrival >= start) && (!end || departure <= end) &&
      (!berths || (leg.berths_left != null && Number.isSafeInteger(leg.berths_left) &&
        leg.berths_left >= Number(berths))));
  });
}

export type Coordinates = [number, number];

export function portCoordinates(port: Port | undefined): Coordinates | null {
  if (!port || !Number.isFinite(port.latitude) || !Number.isFinite(port.longitude) ||
      Math.abs(port.latitude) > 90 || Math.abs(port.longitude) > 180) return null;
  return [port.latitude, port.longitude];
}

export function legGeometry(legs: readonly VoyageLeg[], ports: ReadonlyMap<string, Port>) {
  return legs.flatMap(leg => {
    if (leg.route) {
      const points: Coordinates[] = leg.route.coordinates.map(([longitude, latitude]) => [latitude, longitude]);
      return [{ leg, points }];
    }
    const origin = portCoordinates(ports.get(leg.origin_port_id));
    const destination = portCoordinates(ports.get(leg.dest_port_id));
    return origin && destination ? [{ leg, points: [origin, destination] }] : [];
  });
}
