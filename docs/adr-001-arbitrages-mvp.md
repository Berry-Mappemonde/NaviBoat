# ADR-001 — NaviBoat MVP decisions

| Field | Value |
| --- | --- |
| Status | Accepted |
| Date | 2 December 2026 (Toronto time, UTC−5) |
| Decider | Clément Filisetti |
| Repository | [Berry-Mappemonde/NaviBoat](https://github.com/Berry-Mappemonde/NaviBoat) |
| Related | [MVP product specification](cahier-des-charges-mvp.md) |

This ADR records the four Phase 1 decisions. On these four points, it overrides any options still open in the product specification of 2 December 2026.

---

## Context

The MVP product specification described NaviBoat as an “Uber of circumnavigation,” at the intersection of three mechanic families: catalog, deposit, and contract patterns from SamBoat / Click&Boat-style marketplaces; Airbnb’s trust and map-first UX; and BlaBlaCar-style sub-trip segmentation with Uber-like matching and tracking.

Four choices remained open before writing the first line:

1. the priority Phase 1 product (bare hull, cabin, crew legs, or a reduced hybrid);
2. the opening legal framework (Mode A only, Mode B only, or both);
3. geographic scope (one or two pilot basins versus broader coverage);
4. the monetization model (mixed commission, BlaBlaCar-style passenger fees, or membership).

Clément Filisetti decided these four points on 2 December 2026. The guiding line is deliberately ambitious: cover the full offer spectrum from day one, open both legal regimes with strict separation, target worldwide coverage backed by Blue Intelligence, and adopt cost-priced acquisition fees.

Assets to reuse without duplicating remain Blue Intelligence (31,780 marinas, 4,195 marine protected areas, 285 EEZs), NAVIGUIDE Simulator (routing, weather, port briefs), and BI Escales (authorization then conditional capture at watch departure or port arrival).

---

## Recorded decisions

### Decision 1 — Phase 1 product: full hybrid across the spectrum

Phase 1 is not a deliberately reduced subset. It covers **the full range**, from a functional SamBoat copy through multi-leg voyage:

- whole-boat / bare-hull rental, day trip or cruise;
- cabin rental with a professional skipper;
- long-cruise and circumnavigation legs and stages (maritime BlaBlaCar mode), with berths or bunks remaining per segment.

A single unified typed `Listing` / `Offer` entity carries these offers:

| `offer_type` | Product intent |
| --- | --- |
| `bareboat` | Whole-boat rental without a skipper supplied by the offer (bare hull). |
| `skippered_charter` | Whole-boat rental with a professional skipper. |
| `cabin` | Cabin or berth on board, typically on a charter. |
| `voyage_leg` | Segment A → B of a longer voyage (long cruise or circumnavigation). |

All offers share the same map/search engine, availability calendar, escrow, and review system. Offer type changes compliance rules, pricing, and booking flow—not the underlying platform.

### Decision 2 — Legal framework: Mode A and Mode B open together from day one

Both regimes are open from day 1. This is not deferring Mode A. However, opening both together allows **no ambiguity** between cost-sharing and commercial activity.

**Mode A — co-navigation / ship’s cash box**

- strict sharing of real costs for the outing or leg;
- skipper’s share included;
- zero profit for the skipper or owner from navigation;
- per-day, per-person cost cap **displayed and audited** (ledger with receipts).

**Mode B — commercial charter**

- professional lessor, or private owner with a qualified skipper (Capitaine 200 or BACPN (Brevet d’aptitude à la conduite des petits navires — small-craft competency certificate), or foreign title recognized for the flag);
- NUC (Navire à Utilisation Commerciale — commercial-use vessel) or flag equivalent;
- passenger third-party liability insurance;
- dematerialized charter contract, deposit, and condition reports when the offer requires them.

Separation is **explicit** in the data schema (`legal_mode`), in the UI (labels, legal notices, publish flows), and in payment and billing flows. A single listing cannot implicitly switch regimes or present “rent” as a ship’s cash box.

Offer typing and legal regime are linked but not merged:

- `bareboat` and `skippered_charter` are Mode B;
- `cabin` is Mode B;
- `voyage_leg` may be Mode A (crew cost-sharing) or Mode B (commercial cabin or berth on a leg)—then `legal_mode` is mandatory and visible.

### Decision 3 — Geographic coverage: worldwide from day 1, plus Berry-Mappemonde showcase

No closed pilot basin. The map is global at launch, backed by Blue Intelligence’s **31,780 marinas**, **4,195 marine protected areas**, and **285 EEZs**. A zone with no listings must not empty the map: ports, MPAs, and formalities remain browsable.

In parallel, NaviBoat highlights, editorially and in product, the **official Berry-Mappemonde expedition route** as the inaugural multi-leg showcase voyage:

- **38,747 nautical miles**;
- departure **15 May 2027**;
- **crew of 6**.

This route serves as the first living inventory (legs, ports of call, weather windows, formalities), as a demonstrator of per-leg matching and escrow, and as an acquisition story. It is not a geographic limitation: it sits on the world map; it does not replace it.

### Decision 4 — Aggressive pricing: cost + €0.01

Deliberately aggressive acquisition policy, targeting 10–20× lower platform take than SamBoat, Click&Boat, or Airbnb.

At launch:

- **zero platform margin**;
- **transparent** pass-through of real payment and escrow fees only (Stripe Connect, PayPal, or equivalent PSP);
- **€0.01** (one cent) NaviBoat fee per transaction.

Checkout shows a clear breakdown: offer price or cash-box share, PSP fees, €0.01 NaviBoat fee, total. Parameters (fixed NaviBoat amount, PSP pass-through mode, optional future rate) live in a **tariff table** and/or configuration variables so they can be adjusted later without refactoring the payment engine.

Phase 1 goal is not profitability. It is liquidity and price clarity.

---

## Technical consequences

### Data model

Plan a single `Listing` / `Offer` entity rather than four disjoint micro-products:

```text
Offer
  offer_type: bareboat | skippered_charter | cabin | voyage_leg
  legal_mode: cost_share | commercial          -- Mode A | Mode B
  vessel_id, skipper_id?, voyage_id?
  origin_port_id, dest_port_id?                -- dest required if voyage_leg
  availability / calendar
  price_or_cost_share_cap
  compliance: nuc_flag, skipper_ticket, passenger_liability_insurance
  review_thread_id

Voyage
  title, planned_route (NAVIGUIDE)
  showcase_flag                                -- e.g. Berry-Mappemonde route
  legs[] → Offer(offer_type = voyage_leg)

CostShareLedger                                -- Mode A only
  daily_cap_per_person, items[], receipts[]
  skipper_share, crew_shares[], cap_respected

TariffConfig
  naviboat_fee_amount                          -- 0.01 EUR at launch
  naviboat_fee_currency
  psp_fee_passthrough: true
  effective_from / effective_to
```

Constraints to encode in the database, not only in the UI:

- `skippered_charter` requires `legal_mode = commercial` and a skipper with verified credentials;
- `cost_share` forbids any “rent” or skipper commission field; displayed price is a participation cap, settled on the ledger;
- `voyage_leg` requires origin, destination, and attachment to a `Voyage`;
- Blue Intelligence’s 31,780 ports, MPAs, and EEZs are linked reference data, not a dead copy.

### Payment

Flow remains BI Escales, common to all types: authorization on booking, capture at leg departure or check-in, payout at D+1 unless disputed.

Specific consequences of decision 4:

- pricing engine computes `total = offer_amount_or_share + real_psp_fees + naviboat_fee`;
- `naviboat_fee` is €0.01 at launch, read from `TariffConfig`, never hard-coded in controllers;
- checkout and invoice detail all three components;
- Mode A: escrow of capped participation, settlement after ledger, no transport service invoice;
- Mode B: commercial contract, deposit (card hold near check-in, typically 7-day window), rental or charter invoice;
- funds flow through a licensed PSP (Stripe Connect or equivalent); NaviBoat does not hold them directly.

### UX

- Single map-first search, worldwide, wired to Leaflet and Blue Intelligence, with `offer_type` and `legal_mode` filters.
- Each listing prominently shows legal regime (“Cost-sharing — co-navigation” or “Commercial offer — charter / rental”); in Mode A, per-day, per-person cap.
- Official Berry-Mappemonde route (**38,747 nautical miles**, departure **15 May 2027**, **crew of 6**) has a dedicated showcase (itinerary, legs, ports, NAVIGUIDE weather, formalities) and is bookable like other voyages.
- In a zone with no offer, the map still shows ports, MPAs, and EEZs rather than an empty state.
- Checkout shows cost + PSP fees + €0.01 breakdown before confirmation.

### Legal

- NaviBoat remains a matching intermediary, not a lessor or carrier.
- Opening Modes A and B together increases—not reduces—the need for traceability: two publish flows, two document sets, two contract models, two invoice types.
- Mode A: caps, ledger, skipper share, profit prohibition; align with the French Secretary of State for the Sea flyer (July 2024) and transport code article L. 3132-1 on non-remuneration principle.
- Mode B: vessel title (NUC or equivalent), skipper certificate (Capitaine 200 / BACPN or recognized title), passenger liability insurance, dematerialized contract.
- DAC7 applies when transport means are rented; Mode A, if pure cost-sharing, must be qualified with counsel and declared or excluded per that qualification—no product improvisation.
- ORIAS registration is required only if NaviBoat intermediates insurance. Phase 1 may require owner policy or broker partnership without carrying risk.

---

## Operational guardrails

- Never merge Mode A and Mode B in the same listing, price label, or invoice.
- Never present a paid skipper, hull rental, or priced cabin as co-navigation.
- Display and log Mode A cap; block publish or checkout if cap exceeded or skipper share missing.
- Require and store, in Mode B, proof of vessel title, skipper credentials, and passenger liability insurance before confirmed booking (`skippered_charter`, `cabin`, and commercial `voyage_leg`).
- Do not hard-code any NaviBoat fee; any change (including dropping the one-cent fee) goes through `TariffConfig`.
- Pass through real PSP fees with documented rounding, displayed to the cent.
- Do not limit search to a basin; use Blue Intelligence as the world map layer from first deploy.
- Treat the Berry-Mappemonde route as inaugural showcase (**38,747 nautical miles**, departure **15 May 2027**, **crew of 6**), not the only inventory.
- In product, marketing, and documentation, use only official figures here for the expedition (**38,747 nautical miles**, **15 May 2027**, **crew of 6**) and Blue Intelligence (**31,780 marinas**, **4,195 MPAs**, **285 EEZs**).
- Do not carry insurance risk at launch, do not hold user funds outside a licensed PSP, and do not scrape competitor listings or private APIs.