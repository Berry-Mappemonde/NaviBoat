const id = { type: "string", minLength: 1, maxLength: 160 };
const mode = { type: "string", enum: ["co_navigation", "commercial_charter"] };
const integer = (minimum, maximum) => ({ type: "integer", minimum, maximum });
const seats = integer(1, 2 ** 31 - 1);
const maxSafeCents = Number.MAX_SAFE_INTEGER;
const date = { type: "string", format: "date" };
const schema = (properties, required = []) => ({
  type: "object", properties, required, additionalProperties: false,
});
const read = (name, description, inputSchema, execute) => ({
  name, description, inputSchema, execute, effect: "read", timeoutMs: 12000,
});
const fields = (record, keys) => Object.fromEntries(keys.map(key => [key, record[key]]));
const offerSummary = offer => ({
  ...fields(offer, [
    "id", "title", "offer_type", "legal_mode", "currency", "origin_port_id", "dest_port_id",
    "voyage_id", "voyage_leg_id", "catalog_kind", "price_on_request",
  ]),
  base_amount_cents: offer.price_on_request ? null : offer.base_amount_cents,
});

class ApiRefusal extends Error {}

// Empty in source. The production build replaces this marker with the public API origin.
const BAKED_API_ORIGIN = "";

function apiOrigin() {
  const override = globalThis.NAVIBOAT_API_ORIGIN;
  const value = typeof override === "string" && override.trim() ? override.trim() : BAKED_API_ORIGIN;
  return value.replace(/\/$/, "");
}

function apiUrl(path) {
  return `${apiOrigin()}${path}`;
}

async function api(path, { signal, body, requestId } = {}) {
  const write = body !== undefined;
  const response = await fetch(apiUrl(path), {
    signal, credentials: "omit", redirect: "error", cache: "no-store",
    ...(write ? {
      method: "POST",
      body: JSON.stringify(body),
      headers: { "Content-Type": "application/json", "Idempotency-Key": requestId },
    } : {}),
  });
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    const reason = typeof problem?.detail === "string" ? problem.detail : `HTTP ${response.status}`;
    if ([400, 404, 409, 422].includes(response.status)) throw new ApiRefusal(reason);
    throw new Error(`NaviBoat API unavailable (HTTP ${response.status}).`);
  }
  return response.json();
}

function offerPath(offerId) {
  // Reject path separators and dot segments before constructing the API URL.
  if (!/^[a-zA-Z0-9_:-]+$/.test(offerId)) throw new ApiRefusal("Use an ID returned by NaviBoat.");
  return `/api/offers/${encodeURIComponent(offerId)}`;
}

async function getOffer(offerId, signal) {
  return api(offerPath(offerId), { signal });
}

async function quote(offer, seatCount, signal) {
  if (offer.price_on_request) throw new ApiRefusal("Price on request. Availability is unconfirmed.");
  const wholeBoat = ["bareboat", "skippered_charter"].includes(offer.offer_type);
  if (wholeBoat && seatCount !== 1) throw new ApiRefusal("Whole-boat quotes use a quantity of one.");
  const base = offer.checkout_base_amount_cents * seatCount;
  if (!Number.isSafeInteger(base) || base < 1) throw new ApiRefusal("The base price exceeds the browser’s integer-cent range.");
  const price = await api(`/api/pricing/preview?base_amount_cents=${base}`, { signal });
  const cents = fields(price, [
    "base_amount_cents", "psp_fee_cents", "naviboat_fee_cents", "total_amount_cents",
  ]);
  if (Object.values(cents).some(value => !Number.isSafeInteger(value)) ||
      cents.naviboat_fee_cents !== 1 ||
      cents.total_amount_cents !== cents.base_amount_cents + cents.psp_fee_cents + 1) {
    throw new Error("NaviBoat could not verify this integer-cent quote.");
  }
  return { ...cents, currency: offer.currency, legal_mode: offer.legal_mode,
    refundable_deposit_cents: offer.deposit_amount_cents };
}

// The partner owns the line geometry. Only the association can confirm expedition facts.
// Keep the partner's old headline, schedule and crew out of both inference routes.
export async function planningSummary(partner, signal) {
  if (!partner || partner.ok === false) return partner;
  const voyage = await api("/api/voyages/showcase/berry-mappemonde", { signal });
  return {
    planned_route_note: voyage.planned_route_note,
    routed_distance_nm: partner.computedRouteNm,
    routed_distance_nm_label: "Length of the illustrative route on the map, in nautical miles",
    naviboat_expedition_summary: voyage.expedition_summary,
    planned_stopovers: voyage.planned_stopovers,
  };
}

export const readActions = [
  read("search_offers", "Find active offers, optionally by legal mode, type or title. Results include public offer IDs.",
    schema({ legal_mode: mode, offer_type: { type: "string",
      enum: ["bareboat", "skippered_charter", "cabin", "voyage_leg"] },
    q: { type: "string", maxLength: 100 }, limit: integer(1, 30) }),
    async ({ q, limit = 10, ...filters }, { signal }) => {
      const offers = await api(`/api/offers?${new URLSearchParams(filters)}`, { signal });
      const matches = q ? offers.filter(offer => offer.title.toLowerCase().includes(q.toLowerCase())) : offers;
      return { offers: matches.slice(0, limit).map(offerSummary), matching_count: matches.length };
    }),
  read("get_offer", "Read a public offer by ID, including its legal mode, price basis and demo eligibility.",
    schema({ offer_id: id }, ["offer_id"]),
    async ({ offer_id }, { signal }) => {
      const offer = await getOffer(offer_id, signal);
      return { ...offerSummary(offer), ...fields(offer, [
        "description", "daily_cost_cap_per_person_cents",
        "skipper_equal_share", "zero_profit_acknowledged", "deposit_amount_cents",
      ]),
      checkout_base_amount_cents: offer.price_on_request ? null : offer.checkout_base_amount_cents,
      demo_eligible: demoEligible(offer) };
    }),
  read("check_compliance", "Read NaviBoat’s structural compliance result for an offer. This is not legal advice.",
    schema({ offer_id: id }, ["offer_id"]),
    async ({ offer_id }, { signal }) => api(`${offerPath(offer_id)}/compliance`, { signal })),
  read("list_voyage_legs", "Read leg details. The default Berry-Mappemonde showcase uses an illustrative planning route with no confirmed dates or availability.",
    schema({ voyage_id: id, offset: integer(0, 10000), limit: integer(1, 50) }),
    async ({ voyage_id, offset = 0, limit = 20 }, { signal }) => {
      if (voyage_id && !/^[a-zA-Z0-9_:-]+$/.test(voyage_id)) throw new ApiRefusal("Use a published voyage ID.");
      const voyage = await api(`/api/voyages/${voyage_id || "showcase/berry-mappemonde"}`, { signal });
      return { voyage_id: voyage.id, title: voyage.title, degraded: voyage.degraded,
        degraded_reason: voyage.degraded_reason, planned_route_note: voyage.planned_route_note,
        expedition_summary: voyage.expedition_summary, planned_stopovers: voyage.planned_stopovers,
        ...(voyage.expedition_summary ? {} : { total_legs: voyage.legs.length }),
        partner_sites: { naviguide_partner: "https://api.naviguide.fr/",
          blue_intelligence_partner: "https://api.blueintelligence.online/" },
        legs: voyage.legs.slice(offset, offset + limit).map(({ route: _route, ...leg }) => leg) };
    }),
  read("quote_price", "Read a quote in integer EUR cents for a public offer and number of seats. Whole boats use one.",
    schema({ offer_id: id, seats_requested: seats }, ["offer_id", "seats_requested"]),
    async ({ offer_id, seats_requested }, { signal }) =>
      quote(await getOffer(offer_id, signal), seats_requested, signal)),
  read("get_port_context", "Read a port and its published EEZ and marine protected area context using a known port ID.",
    schema({ port_id: id }, ["port_id"]),
    async ({ port_id }, { signal }) => {
      if (port_id.split("/").some(part => !/^[a-zA-Z0-9_:-]+$/.test(part))) {
        throw new ApiRefusal("Use a published port ID.");
      }
      return api(`/api/geo/ports/${encodeURIComponent(port_id)}/context`, { signal });
    }),
];

function demoEligible(offer) {
  return offer.catalog_kind === "example" && offer.is_active === true && offer.has_host === false &&
    !offer.price_on_request && (offer.legal_mode === "commercial_charter" ||
      (offer.legal_mode === "co_navigation" && offer.id === "offer-leg-med-modea"));
}

export async function reviewDemo(args, signal = AbortSignal.timeout(8000)) {
  try {
    const offer = await getOffer(args.offer_id, signal);
    if (!demoEligible(offer) || offer.legal_mode !== args.legal_mode) {
      return { ok: false, reason: "Select a NaviBoat demo offer in the quoted legal mode." };
    }
    const modeA = offer.legal_mode === "co_navigation";
    if (modeA && (!Number.isInteger(args.seats_requested) ||
        args.seats_requested < 1 || args.seats_requested > 3)) {
      return { ok: false, reason: "The Mode A simulation allows one to three guest seats." };
    }
    const price = await quote(offer, args.seats_requested, signal);
    if (price.total_amount_cents !== args.expected_total_amount_cents) {
      return { ok: false, reason: "The quote changed. Ask for a fresh quote before booking." };
    }
    const wholeBoat = ["bareboat", "skippered_charter"].includes(offer.offer_type);
    if (wholeBoat ? !args.start_date || !args.end_date || args.start_date > args.end_date
      : args.start_date || args.end_date) {
      return { ok: false, reason: wholeBoat ? "Provide a valid date range for the whole boat."
        : "Seat reservations use the dates of the published leg." };
    }
    const scope = modeA
      ? "Mode A · Co-navigation. Shared seats and the ship’s cash box stay unchanged."
      : "Mode B · Commercial charter. This simulation uses the example’s shared availability.";
    const description = `Example · ${offer.title} · ${price.total_amount_cents} EUR cents. ` +
      `Simulated reservation. No payment. ${scope}`;
    return { ok: true, title: offer.title, price, description };
  } catch (error) {
    return { ok: false, reason: error instanceof ApiRefusal ? error.message : "Could not verify the demo quote." };
  }
}

export const demoAction = {
  name: "reserve_demo",
  description: "Only when the visitor asks for a simulated booking, use a demo offer ID, legal mode, seat count and fresh total from quote_price. No real payment. Do not collect personal details. The browser asks for confirmation.",
  effect: "irreversible",
  timeoutMs: 15000,
  inputSchema: schema({
    offer_id: id, legal_mode: mode, seats_requested: seats,
    expected_total_amount_cents: integer(1, maxSafeCents),
    start_date: date, end_date: date,
  }, ["offer_id", "legal_mode", "seats_requested", "expected_total_amount_cents"]),
  async execute(args, { requestId, signal }) {
    if (!requestId) throw new Error("Missing runtime request ID.");
    try {
      const receipt = await api("/api/bookings/demo", { body: args, requestId, signal });
      if (receipt.simulation !== true || receipt.status !== "confirmed" || !receipt.booking_id ||
          receipt.offer_id !== args.offer_id || receipt.legal_mode !== args.legal_mode ||
          receipt.total_amount_cents !== args.expected_total_amount_cents) {
        throw new Error("NaviBoat returned an unverifiable demo receipt.");
      }
      return { ok: true, ...receipt };
    } catch (error) {
      if (error instanceof ApiRefusal) return { ok: false, reason: error.message };
      throw new Error("Demo reservation outcome unknown. Check NaviBoat before trying again.");
    }
  },
};

export function registerActions(registry) {
  for (const action of [...readActions, demoAction]) registry.register(action);
}
