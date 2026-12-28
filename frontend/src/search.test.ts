import { describe, expect, it } from "vitest";
import { formatDate } from "./format";
import { allowsMode, emptyFilters, filterErrors, filterOffers, indexLegs, legGeometry, readLocation, writeLocation } from "./search";
import { bareboat, berry, leg, legOffer, ports } from "./test/fixtures";
import type { Offer, VoyageLeg } from "./api";

const byPort = new Map(ports.map(port => [port.id, port]));
const offers = [bareboat, legOffer];
const legs = indexLegs([{ ...berry, legs: [leg] }]);

describe("catalogue filtering", () => {
  it("covers the five permitted type and mode combinations", () => {
    for (const type of ["bareboat", "skippered_charter", "cabin", "voyage_leg"] as const) {
      expect(allowsMode(type, "commercial_charter")).toBe(true);
      expect(allowsMode(type, "co_navigation")).toBe(type === "voyage_leg");
    }
  });

  it("joins case-insensitive origin/destination name, region and country code", () => {
    for (const area of [" CÁDIZ ", "andalusia", "eS"]) {
      expect(filterOffers(offers, { ...emptyFilters, area }, byPort, legs)).toEqual(offers);
    }
    for (const area of ["lorient", "BRITTANY", "fr"]) {
      expect(filterOffers(offers, { ...emptyFilters, area }, byPort, legs)).toEqual([legOffer]);
    }
    const unknownPort = { ...bareboat, origin_port_id: "missing-port" };
    expect(filterOffers([unknownPort, legOffer], { ...emptyFilters, area: "Cádiz" }, byPort, legs)).toEqual([legOffer]);
    expect(filterOffers([unknownPort, legOffer], emptyFilters, byPort, legs)).toEqual([unknownPort, legOffer]);
  });

  it("filters explicit skipper products, independently of credential strings", () => {
    const skipper: Offer = { ...bareboat, id: "skippered", offer_type: "skippered_charter", skipper_credential: null };
    const cabin: Offer = { ...bareboat, id: "cabin", offer_type: "cabin" };
    expect(filterOffers([...offers, skipper, cabin], { ...emptyFilters, skipper: "skippered_charter" }, byPort, legs)).toEqual([skipper]);
    expect(filterOffers([...offers, skipper, cabin], { ...emptyFilters, skipper: "bareboat" }, byPort, legs)).toEqual([bareboat]);
  });

  it("includes overlap on the source calendar date at either endpoint", () => {
    expect(formatDate(leg.departure_at)).toBe("17 May 2027");
    expect(formatDate(leg.arrival_eta)).toBe("20 May 2027");
    for (const date of ["2027-05-17", "2027-05-20"]) {
      expect(filterOffers(offers, { ...emptyFilters, start: date, end: date }, byPort, legs)).toEqual([legOffer]);
    }
    expect(filterOffers(offers, { ...emptyFilters, end: "2027-05-16" }, byPort, legs)).toEqual([]);
    expect(filterOffers(offers, { ...emptyFilters, start: "2027-05-21" }, byPort, legs)).toEqual([]);
  });

  it("requires scheduled legs and known berth counts for berth filters", () => {
    expect(filterOffers(offers, { ...emptyFilters, berths: "5" }, byPort, legs)).toEqual([legOffer]);
    expect(filterOffers(offers, { ...emptyFilters, berths: "6" }, byPort, legs)).toEqual([]);
    for (const override of [{ departure_at: null }, { arrival_eta: null }, { berths_left: null }]) {
      const incomplete = new Map([[leg.id, { ...leg, ...override }]]);
      expect(filterOffers(offers, { ...emptyFilters, berths: "1" }, byPort, incomplete)).toEqual([]);
      expect(filterOffers(offers, emptyFilters, byPort, incomplete)).toEqual(offers);
    }
  });

  it("excludes expedition enquiries even if a saved leg still has dates and berths", () => {
    const enquiry = { ...legOffer, catalog_kind: "expedition", price_on_request: true } as const;
    expect(filterOffers([enquiry], emptyFilters, byPort, legs)).toEqual([enquiry]);
    for (const filter of [{ start: "2027-05-17" }, { berths: "1" }]) {
      expect(filterOffers([enquiry], { ...emptyFilters, ...filter }, byPort, legs)).toEqual([]);
    }
  });

  it("retains segment identity when the first leg has a missing origin", () => {
    const missing: VoyageLeg = { ...leg, id: "missing-leg", origin_port_id: "missing-port" };
    const line = legGeometry([missing, leg], byPort);
    expect(line).toEqual([{ leg, points: [[36.5, -6.3], [47.7, -3.4]] }]);
  });
});

describe("filter validation and navigation state", () => {
  it("rejects reversed dates, nonexistent dates, and nonpositive, unsafe or fractional counts", () => {
    expect(filterErrors({ ...emptyFilters, start: "2027-05-20", end: "2027-05-17" }).dates).toContain("Start date");
    expect(filterErrors({ ...emptyFilters, start: "2027-02-29" }).dates).toContain("valid calendar");
    for (const berths of ["0", "-2", "1.5", "1e2", "9007199254740992"]) {
      expect(filterErrors({ ...emptyFilters, berths }).berths).toContain("positive whole number");
    }
  });

  it("round-trips a Berry selection and encoded filters, and validates external URLs", () => {
    const query = "?view=berry&offer=id%20%26%20%23&leg=leg-one&type=voyage_leg&mode=co_navigation&area=C%C3%A1diz&start=2027-05-17&berths=3";
    const state = readLocation(query);
    expect(state).toMatchObject({ view: "berry", offerId: "id & #", legId: "leg-one", filters: { area: "Cádiz", berths: "3" } });
    expect(readLocation(writeLocation(state))).toEqual(state);
    expect(readLocation("?view=other&offer=%2Fbad&type=constructor&mode=invalid&end=2027-04-31&berths=2.5")).toEqual({
      view: "explore", offerId: null, legId: null, filters: emptyFilters,
    });
    expect(readLocation("?type=cabin&mode=co_navigation").filters).toMatchObject({ type: "cabin", mode: "" });
    const equipment = readLocation("?view=equipment");
    expect(equipment.view).toBe("equipment");
    expect(readLocation(writeLocation(equipment))).toEqual(equipment);
  });
});
