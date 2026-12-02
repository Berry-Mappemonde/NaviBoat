# Uber of circumnavigation — MVP product specification

MVP specification for an Airbnb × SamBoat × Uber/BlaBlaCar mix, focused on multi-leg voyage, operational trust, and per-leg escrow.

100% public, sourced analysis—no copying of code or private listings. Sources consulted 2 December 2026 (Toronto time, UTC−5).

Interactive page: [Uber of circumnavigation — MVP product specification](https://cursor.com/canvas/store-44a3dc71-7ec9-4b11-9a75-a8cdae45cc03/6ba72ef5-bb7a-48a0-82ab-04f98226348f).

## Table of contents

- [Executive summary and positioning](#executive-summary-and-positioning)
- [Consolidated charter market](#consolidated-charter-market)
- [Sourced platform comparison](#sourced-platform-comparison)
  - [Scope](#scope)
  - [Economics](#economics)
  - [Trust, deposit, and insurance](#trust-deposit-and-insurance)
  - [Cancellation and weather clause](#cancellation-and-weather-clause)
  - [Acquisition and SEO](#acquisition-and-seo)
- [Mechanics to import](#mechanics-to-import)
  - [Airbnb](#airbnb)
  - [Uber](#uber)
  - [BlaBlaCar](#blablacar)
- [Crew-finding boards](#crew-finding-boards)
- [Critical legal framework](#critical-legal-framework)
- [Architecture and data model](#architecture-and-data-model)
- [MVP roadmap](#mvp-roadmap)
- [Decisions to make](#decisions-to-make)
- [Primary sources](#primary-sources)

---

## Executive summary and positioning

> **Do not clone a hull catalog.** A pure SamBoat clone hits an already consolidated, expensive-to-acquire market. The realistic opening is an “Uber of circumnavigation”: a voyage split into legs, with skipper ↔ crew matching, a smart nautical map, formalities and weather per stop, and escrow captured at leg departure.

This document is functional reverse engineering from public sources only (help centers, terms of use, insurance pages, press releases, institutional sites). No proprietary code, private APIs, or listing scrapes were used. Unpublished or contradictory figures are flagged as such, with source and date.

The target synthesis combines three mechanic families:

- boat catalog, deposit, and insurance from SamBoat / Click&Boat-style marketplaces;
- Airbnb-style trust, map-first UX, and stay/cabin patterns;
- sub-trip segmentation, matching, and tracking from Uber and especially BlaBlaCar.

Assets already available from Clément Filisetti make this buildable: Blue Intelligence (**31,780 marinas**, **4,195 marine protected areas**, **285 exclusive economic zones (EEZs)**), NAVIGUIDE Simulator (routing, weather, port briefs), and BI Escales (authorization then conditional capture at watch departure or port arrival).

```mermaid
flowchart LR
  cat["Catalog<br/>SamBoat / Click&Boat"] -->|boat, deposit, contract| cible["Target product<br/>Multi-leg voyage"]
  trust["Trust<br/>Airbnb"] -->|map, reviews, Instant Book| cible
  legs["Legs<br/>BlaBlaCar / Uber"] -->|matching and legs| cible
  nav["Smart sea<br/>NAVIGUIDE / BI"] -->|weather, EEZ, escrow| cible
```

### Why this angle holds

- The real need on a circumnavigation or long cruise is to fill crew or cabins leg by leg—not only to rent a hull at departure.
- Current crew boards match people but almost never carry payment, routing, formalities, or structured verification.
- Blue Intelligence, NAVIGUIDE, and BI Escales already cover map, weather per leg, and conditional escrow.

### Why a pure clone is heavy

- Click&Boat absorbed Nautal, Scansail, and Océans Évasion; SamBoat belongs to Dream Yacht Group; Boatsetter and GetMyBoat announced their merger on 18 December 2025, brands still separate.
- Owner acquisition and local SEO are already expensive on a plain boat directory.
- The legal line between cost-sharing and commercial transport is narrow, enforced, and requires two clear product modes.

---

## Consolidated charter market

Two poles structure the global online rental market, plus a US consolidation.

### Click&Boat Group

Public acquisitions: Océans Évasion (July 2019), Scansail (March 2020), and Nautal (July 2020), after Sailsharing and Captain’Flit. The Nautal release then cited a fleet growing from 35,000 to 45,000 boats and five acquisitions in six years. Later mergers of Scansail and Océans Évasion into Clickandboat SAS (legal notices 2023). Significant investment from Permira-advised funds, alongside Boats Group, announced 19 July 2021 (strategic partnership, not full acquisition per the release). Click&Boat is ORIAS-registered no. 15 005 093 as insurance intermediary agent (terms, 15 October 2025).

### SamBoat / Dream Yacht Group

SamBoat acquired by Dream Yacht Charter announced November 2018 (La Tribune, Challenges, eCAP Partner). Site publisher LACANI SAS (RCS Bordeaux 799 758 412), legal representative “DYgroup”, ORIAS no. 16001576 as insurance agent. Terms updated 4 April 2026. Dream Yacht Charter programs (Performance, Guarantee) are fleet management, distinct from the SamBoat marketplace.

### Boatsetter + GetMyBoat

Merger announced 18 December 2025, combined HQ Miami, CEO Michael Farb. Both brands and apps remain active, no immediate user change (GetMyBoat release, updated 19 November 2026). Release claims over half a billion dollars of bookings across 184 countries: corporate figure, not auditable here.

---

## Sourced platform comparison

Four boat marketplaces, plus Airbnb mechanics useful for boating. Percentages not public or contradictory across official pages are stated explicitly.

### Scope

| Platform | Public scope | Visible offer |
| --- | --- | --- |
| SamBoat | Global, private and professional | Sailboats, catamarans, motorboats, with or without skipper, day or cruise. Help pages claim “50,000+ boats”: marketing figure, not independently verified. |
| Click&Boat | Global, private, professional, and co-navigation in France | Same typology, plus co-navigation framed in terms. Help footer cites “40,000+ boats”. Optional Instant Booking, claimed “up to +20% bookings” (help center, 15 April 2026). |
| GetMyBoat | Global, mainly US + international | Rental with or without captain, add-ons, configurable instant booking. Merger release cites 180,000+ boats in 160+ countries and 2M customers: corporate figures. |
| Boatsetter | Strong US foothold, also outside US | Day boat, captain, peer-to-peer and commercial operators. Instant Book available. Outside the US, default cancellation is “Strict” unless stated on the listing. |
| Airbnb (reference) | Stays, not boating | Map-first, conditional Instant Book, dual ratings, total price before payment. Trust reference, not a direct competitor. |

### Economics

| Platform | Owner side | Renter side |
| --- | --- | --- |
| SamBoat | 20% commission charged to owner. 10% on online-paid extras, including mandatory extras, except skipper. Official help (“Operation and referencing of the advertisements”). | Listed prices VAT-inclusive and “include boat insurance and service fees” per same page. No distinct public renter fee percentage on consulted help pages. Card Visa/Mastercard or wire; Mangopay for escrow. Owner payout within 24 h after first rental day. |
| Click&Boat | “26% max. commission (except special deals)”, fixed, on rental price excluding insurance and options (help, 11 Feb 2026 / 2 Jun 2026). Deducted on confirmation. | Renter service fees cited “10–23% of rental price” in a 13 Feb 2024 help article: older range, re-check at booking. Payment via Stripe or Dalenys (terms, 15 Oct 2025). Private payout within 24 h after start unless claim before 2 p.m. on handover day. SEPA transfers Mon/Thu off-season, Mon/Wed/Fri 1 May–30 Sep (help, 30 Jul 2025). |
| GetMyBoat | 11.5% on USD transactions, 14.5% on other currencies (Owner Quick Tips, 16 Nov 2026). Direct Bookings via Charge: 1.5% USD / 3% other. | Help (10 Nov 2026): 10% USD, 13% other currencies. Terms (9 Feb 2026) say “up to 13%” plus $20 US flat, plus 3% conversion if applicable. Official gap to resolve at checkout. Service fees non-refundable on cancel except exceptional circumstances. |
| Boatsetter | Official Fee Policy: owner receives 65–88.5% of listed price depending on boat and insurance. FAQ updated 16 Feb 2026 still cites 90% with own commercial insurance and 65–80% with peer “GEICO” policy: older text, inconsistent with Fee Policy and Buoy partner in Boatsetter Promise. Prefer Fee Policy and verify per account. | Renter service fee charged, non-refundable; rate not published on Fee Policy. Ancillary payment processing (fuel, deposit, etc.): 3.0% + $0.15 per operation. |
| Airbnb | From 2026, most hosts pay a single 15.5% fee (16% Brazil and Mexico), deducted from price and optional fees. Airbnb Resource Center, 13 Oct 2026. Exceptions remain possible. | “Split fee” (host + guest) described as retired in favor of single host-side fee and clearer guest price. Taxes in total before payment. |

### Trust, deposit, and insurance

| Platform | Deposit and insurance | Contract and verification |
| --- | --- | --- |
| SamBoat | SamBoat no longer offers owner insurance: lessor must insure with a third party (help “Is insurance offered to cover my boat?”). Renter side: deposit buy-down from €30, displayed €5,000 guarantee; cancellation insurance from €20, displayed €20,000 guarantee (Insurance page). | Secure matching, rental contract, ownership and insurance docs required to list. Diverting renters off-platform is grounds for delisting. |
| Click&Boat | Owner must insure rental or co-navigation. All-risk day pleasure craft insurance via partners (terms: AXA and Allianz), recommended if < 15 rental days/year, owner-paid and deducted from revenue. Renter cancel/assistance via Assur-travel. Deposit: hold at booking for private owners; help suggests €1,000–3,000 on average, at least franchise level (22 Apr 2022). | Mandatory in/out condition report + signed contract, especially with partner insurance. Claim possible within 2 h after check-in. Loss file within 24 h after return, with photos and quotes. Instant Booking confirms without platform pre-check of license: ID/license verified on day of handover. |
| GetMyBoat | GetMyBoat “does not offer insurance” (Owner Quick Tips). Terms clarify platform is not insurer, broker, or agent; may only refer to third parties. | No systematic upfront deposit: “security allowance” debited only after valid claim, typically within 48 h. GetMyBoat defines itself as a “venue”, not party to rental contract. |
| Boatsetter | Every listing presented as insured, via owner commercial insurance (state and USCG proofs) or peer Buoy partner. Buoy commercial coverage “at no additional cost to the Owner” for Florida (SB 606). Feb 2026 FAQ still cites GEICO: historical partner, do not treat as current without verification. No verified public mention of Pantaenius or BoatUS as current Boatsetter partner in consulted pages. | Minimum $500 deposit on card, released 72 h after end if no claim. If deposit cannot be taken, rental may be cancelled. |
| Airbnb | In many markets most hosts cannot require a deposit. Where deposit remains allowed, must be disclosed before booking. | Instant Book can be conditioned (verified ID, clean history, pre-question). Dual host ↔ guest ratings. Anti-circumvention messaging and payout after check-in. |

### Cancellation and weather clause

| Platform | Cancellation policies | Weather clause |
| --- | --- | --- |
| SamBoat | Flexible: refund until eve, excluding SamBoat fees. Zen (default): at 5+ days owner keeps 30%; under 5 days, 100%. Moderate: 50% beyond 2 weeks, 100% below. Strict: no refund except force majeure (BMS) for full duration. Custom: professionals only. | BMS for full duration or major natural disaster allows cancel without fee regardless of owner terms. Optional weather cover: 3% of price, min €6, for day rentals up to €2,500; full refund if BMS or owner confirms bad weather. Service non-refundable once purchased. |
| Click&Boat | Flexible: 100% until eve, excluding fees and commission. Moderate: 70% until 10 days before, 0% after. Strict: 60% until 30 days before, 0% after. Custom for some professionals. Owner cancel without valid reason: full renter refund and penalties. | Half-day or day only: BMS or owner judgment. Without Weather Guarantee, renter refunded rental price; service fees and commission become credit. Help (6 Aug 2025) cites 90-day credit; Cancellation Policy page cites one year. Inconsistency to resolve. With Weather Guarantee, full refund except guarantee price. Owner neither paid nor penalized. |
| GetMyBoat | Per-listing policy. Default: full refund until 5 days before departure (help, 10 Sep 2026). Terms also describe Flexible (100% > 24 h, 50% within 24 h), Moderate, Strict. Service fees remain non-refundable. | No institutional BMS-style weather clause found in consulted help. Weather risk mostly listing policy and owner agreement. |
| Boatsetter | Standardized policies chosen by owner (Flexible, Moderate, Strict). Exact scales not in official Cancellation Policy body consulted 2 Dec 2026, which focuses on extenuating circumstances: do not reconstruct from third-party sites. Owner cancel: no payout; 20% of boat price fee if ≤ 7 days before departure. | Named or numbered storm within 150 miles. Emergencies, alerts, or official notices only if they affect place and duration and are in force within 8 hours before scheduled time. “Ordinary” rain, including Florida, not valid. Routine bad weather at owner or captain discretion. |
| Airbnb | Flexible, Moderate, Limited, Firm, etc., with 24 h full refund window if booking confirmed at least 7 days before arrival (standard stays). | No BMS equivalent. Extenuating circumstances exist, but boating needs a specific weather clause closer to SamBoat or Click&Boat than Airbnb. |

### Acquisition and SEO

| Platform | Public URL architecture | Booking and ranking |
| --- | --- | --- |
| SamBoat | `https://www.samboat.fr/location-bateau/{ville}` then `/{type}/{id}`, e.g. `/location-bateau/menton/voilier/45505`. | “Recommended” ranking by response time, reviews, freshness, completion rate, certification. Sort by price, ratings, discount. Booking request or confirmed flow per listing. |
| Click&Boat | Listing: `/location-bateau/{ville}/{type}/{slug}`. Hub: `/location/type-voiliers/pays-france/departement-alpes-maritimes/ville-cannes`. Country / region / city / type mesh. | Optional Instant Booking, claimed better SEO. Owner cancellation rate hurts visibility. Classic request: owner has 1–72 h to accept, else expiry without payment. |
| GetMyBoat | Place hub: `/boat-rental/Miami--FL--United-States/`. Listing: `/trips/{id}/`. | Configurable Instant Book (dates, durations, captain, rate). Else manual offer acceptance. |
| Boatsetter | `/boat-rentals/{ville}--{etat}--united-states`, plus type silos (`/yacht-rentals/`, `/pontoon-boat-rentals/`) and by state. | Instant Book available. Post-rental verified reviews. Trust promise (“Boatsetter Promise”) as acquisition lever. |
| Airbnb | Dense local SEO on place, type, experience pages. | Split map/list, real-time filters, Instant Book, bidirectional reviews. UX standard to import, not nautical mesh to copy. |

---

## Mechanics to import

### Airbnb

To transpose into boating, adapted to nautical CV, weather, and deposit.

- Map-first search, shared map/list screen, real-time filters by sailing area, boat type, with/without skipper, day vs cruise, berths.
- Transparent all-in pricing before payment, on the Airbnb 15.5% single host fee model (Resource Center, 13 Oct 2026), rather than opaque split fee.
- Instant Book only if nautical CV, license, and ID already verified: do not reproduce Click&Boat gap where license is checked on handover day.
- Photo checklist guided check-in/out, signed contract, payment hold if quick claim after handover.
- Anti-circumvention messaging (SamBoat delisting ground; Click&Boat terms forbid off-platform renewals).
- Dual rating owner ↔ renter/skipper/crew, escrow paid D+1 after successful check-in unless dispute.

### Uber

Uber is not a single global take-rate model to copy: its take is not one public worldwide percentage and varies by city and product. Its operational mechanics transfer well to sea voyages if timelines are days or weeks, not minutes.

- Geolocated offer/demand matching: captain publishes a leg (port A → port B, dates, berths); crew or passengers matched by zone, weather window, CV, and remaining berths. Not instant urban hail.
- Onboarding and verification: Uber US uses identity, MVR, background, annual resubmission, periodic face verification (Safety / Algorithmic Transparency 2026). Nautical equivalent: identity, license or certificate, nautical CV, boat documents, insurance, renewal before season.
- Live leg tracking: AIS position or, failing that, NAVIGUIDE simulator route points, actual departure, port ETA, deviation from planned route.
- Dynamic pricing: relevant on commercial flow (cabin charter, scarce berths on seasonal leg). Incompatible with strict cost-sharing where price is capped by real costs.
- Frictionless payment: authorization on booking, capture at leg departure (BI Escales logic), captain payout after confirmed completion.
- Safety: emergency button with position, emergency contacts, 24/7 support on offshore legs, dual captain ↔ crew rating, optional minimum threshold like Uber Rider Rating Preference (2025).

### BlaBlaCar

BlaBlaCar is the key reference for circumnavigation: a long trip split into sub-trips, with seats sold or shared segment by segment.

- Stop cities and “sub-trips”: driver publishes a route with intermediate stops; each segment has its own suggested price, adjustable within anti-abuse limits (BlaBlaCar terms effective 15 Jun 2026; official calculator).
- Remaining seats per segment: passenger A→C and B→C do not consume the same resource for the whole trip. Map to berths or crew posts per leg.
- Cost-sharing, not profit: French transport code article L. 3132-1. Ministry of Ecological Transition (update 26 Jun 2025) reminds only travel costs are shareable (wear, maintenance, fuel, insurance, tolls, parking) and recommends offers ≤ €0.20/km per passenger against a €0.60/km fiscal ceiling. Exceeding risks reclassification.
- Platform economics: BlaBlaCar takes no commission on amount paid to driver (“if you offer €20, you receive €20”). Passenger service fees, variable by distance, place, and price, paid by passenger and shown before booking. No single percentage in consulted help article.
- Escrow then payout after trip: passenger pays on booking; driver paid one hour after scheduled arrival if all went well (transfer up to 3 business days, PayPal within one business day). Pattern to mirror leg by leg with BI Escales.
- Nautical ship’s cash box: on an ocean passage, real costs (fuel, port dues, formalities, provisioning, communications) must be tracked, shared including skipper share, and capped. Without that ledger, “cobaturage” quickly becomes commercial profit.

---

## Crew-finding boards

These players prove demand for skipper ↔ crew matching, and especially what they lack to carry a circumnavigation.

| Player | Public model | Observed limits |
| --- | --- | --- |
| VogAvecMoi | Flat membership, no commission on boardings. Public rates 2 Dec 2026: observer free; Club Liberté €14.99/mo (2-month minimum); 6 months €49; 12 months €79. Official blog opposes this to BlaBlaCar commission, noting many owners (blog claims 50%) ask no participation. | Community matching. No ship’s cash escrow, no route/weather engine, no port-entry formalities, no per-stop payment capture. Co-navigation explicitly non-profit there. |
| Cobaturage | Historical platform launched 2014 (cobaturage.fr), free, participation often cash at departure (Voile & Moteur, 2015). 2021 articles still described marketplace and online payment project. | As of 2 Dec 2026, cobaturage.fr no longer appears as that marketplace; cobaturage.com mainly editorial on collaborative sailing, linking notably to VogAvecMoi. Do not treat as active transactional competitor. |
| ShareMySea (FR context) | Active boating classifieds. Free tier (30-day ads, 1 photo, co-navigation cost simulator). Premium €19.90 TTC/year, Premium+ €39.90 TTC/year, 7-day trial (/nos-offres). FAQ states no co-navigation commission. | Still directory and simulator, not per-leg escrow or circumnavigation route engine. |
| FindACrew | Worldwide network (launched 1 Dec 2004, Nautycal Pty Ltd, Australia). Free signup, search, profiles, “no commissions”. At least one party must be Premium to exchange coordinates and personal messages. Public pricing (Pricing page, AUD): Premium 30 days A$75, 90 days A$150, 180 days A$270; optional photo ID verification (PIV) A$25. | Contact tool, not crew agency, not party to contracts, no escrow, no routing or formalities. ID verification optional, not transactional trust base. |
| CrewBay | Freemium. Free: profile, ad, messages. Optional Premium (visibility, unlimited messages, photos, contact details). Official pages consulted do not publish Premium price. Terms indicate auto-renewal and no prorated refund. | Explicit clause: “Crewbay does not screen crew or boat members” and does not guarantee fitness or vessel condition. Introduction service only, no escrow or voyage tracking. |

The market gap is therefore not “find crew,” already served by clubs and boards. It is chaining, for one voyage, matching, ship’s cash or cabin price, escrow, weather, entry formalities, and proof of completion at each port of call.

---

## Critical legal framework

> **Two product modes—never mixed in the same listing.** In France, co-navigation is legal only as strict, non-remunerated cost-sharing. Once there is profit, paid skipper, or “rental with skipper” by a private individual, it becomes commercial transport or charter, with vessel titles, professional certificate, passenger insurance, and possible criminal penalties.

The official flyer from the Secretary of State for the Sea (“La co-navigation”, DICOM/MER, July 2024) is the reference—not the sometimes broader wording in some marketplace terms. Participation must not exceed costs generated by the outing (fuel, mooring, picnic, drinks, etc.) divided by people on board, including skipper. “Making a business of it is an offense.” Paid passenger boarding and rental with skipper by private individuals are forbidden unless the vessel is titled for commercial use and the master holds a merchant marine certificate.

Ille-et-Vilaine state services (release updated 23 May 2025) confirm online listing controls for rental with skipper, prosecutions for undeclared work and irregular command, and state that a commercial seafarer must at minimum hold Capitaine 200 or BACPN (Brevet d’aptitude à la conduite des petits navires — small-craft competency certificate). Penalties cited: up to 3 years imprisonment, €45,000 fine, possible boat confiscation. Outside French flag, a frequent equivalent is a commercial Yachtmaster-type certificate—verify per flag and zone, do not automatically equate to French law.

| Mode | What is allowed | What the product must enforce |
| --- | --- | --- |
| A — Co-navigation / ship’s cash box | Voyage the skipper would take anyway; participation limited to real outing or leg costs, skipper share included, zero profit. | Expense ledger with receipts, automatic cap, no “rent” commission. BlaBlaCar-style platform service fee (crew side, displayed, capped) fits better than captain commission. No dynamic pricing. |
| B — Commercial / cabin charter or rental | Lucrative service, bareboat rental, paid cabin, or paid skipper. | NUC (Navire à Utilisation Commerciale — commercial-use vessel) or flag equivalent, professional skipper (Capitaine 200 / BACPN or recognized foreign title), passenger liability insurance, commercial contract, possible platform commission, deposit and condition reports. |

Other non-negotiable constraints for the operating company:

- define as matching intermediary, not lessor or carrier;
- do not hold funds without payment service provider (PSP) license (EU PSD2) and use a licensed PSP (Stripe Connect, or Mangopay-class equivalent used by SamBoat);
- register with ORIAS only if intermediating insurance;
- report sellers under DAC7, which explicitly covers rental of transport means (French CGI articles 1649 ter A to 1649 ter E, operations from 1 January 2023, [impots.gouv.fr — DAC7](https://www.impots.gouv.fr/transfert-dinformations-en-application-des-dispositifs-dpi-dac7-plateformes-deconomie-collaborative)).

---

## Architecture and data model

Recommended stack, aligned with Clément’s habits while serving geospatial and escrow: FastAPI, PostgreSQL/PostGIS (rather than MongoDB or SQLite for legs, availability, and zone queries), React/Leaflet, Stripe Connect, object storage (S3 or R2) for contracts, licenses, condition photos, and ship’s cash receipts. Blue Intelligence feeds ports, MPAs, and EEZs; NAVIGUIDE computes route and weather window per leg; BI Escales handles authorization and capture.

```text
Users
  roles: skipper, owner, crew, guest, pro_charter
  identity_status, payout_account (Stripe Connect)

NauticalCV
  licenses[] (coastal, inland, Capitaine 200, BACPN, Yachtmaster…)
  sea_miles_declared, references, insurance_docs
  verification: pending | verified | rejected | expired

Boats
  kind, home_port_id, commercial_flag (NUC or equivalent)
  compliance_docs[], insurance_policy, deposit_amount

Voyages
  skipper_id, boat_id, mode: cost_share | commercial
  title, season, planned_route (NAVIGUIDE link)

Legs
  voyage_id, origin_port_id, dest_port_id
  departure_at, arrival_eta, berths_total, berths_left
  weather_window, entry_formalities, eez_alerts[]
  price_or_cost_share_cap, cancellation_policy

Availability & SeasonalPricing   // bareboat rental, mode B
Skippers                         // attached pro skippers, current credentials
Bookings
  leg_id or boat_id, mode, status
  weather_clause (BMS, named_storm, gov_warning, discretionary)

Payments / Escrow / Deposits
  authorization_id, capture_at (leg_departure | arrival | checkin)
  deposit_hold, payout_at (D+1 post check-in, unless dispute)

CostShareLedger                  // mode A only
  items[] (fuel, berth, provisioning, formalities)
  receipts[], skipper_share, crew_shares[], cap_respected

CheckInOutReports, Reviews, Messages
VesselPositions                  // optional AIS, else simulator points
EmergencyEvents
Ports / Marinas                  // 31,780 Blue Intelligence ports
```

Recommended payment flow, close to Click&Boat, SamBoat, and BlaBlaCar, but split per leg.

```mermaid
flowchart TD
  book["Booking<br/>Debit or leg price authorization"] --> escrow["PSP escrow<br/>Stripe Connect, not held in-house"]
  escrow -->|separate hold| hold["Deposit<br/>Hold near check-in"]
  escrow --> depart["Leg departure<br/>BI Escales capture"]
  depart -->|check-in OK| payout["D+1 payout<br/>Unless dispute before cut-off"]
```

Critical banking limit: online card authorization typically expires in 7 days (Stripe docs: 7 days for customer-initiated Visa, Mastercard, Amex, Discover; ~5 days for Visa MIT). Cannot block a deposit weeks before a cruise. Recommended practice: authorize trip price on booking (or deposit + balance at D−30 as Click&Boat beyond €500 and 45 days), and run deposit hold only in days before check-in, possibly extended authorization if MCC allows. Do not assume boat rental automatically gets the 30-day window for some MCCs (lodging).

---

## MVP roadmap

Deliverable scope in 4–6 weeks with Cursor cloud agents, single repo, provided legal mode and pilot basin are chosen before the first line.

### Phase 1 — 4–6 weeks, one or two pilot basins

Accounts foundation, nautical CV (upload + manual review), boat profiles, multi-leg voyage, legs with remaining berths/bunks, Leaflet search on Blue Intelligence ports, messaging, PDF contract, photo check-in/out, BMS / official notice-style weather clause, Stripe Connect escrow and capture at leg departure. Mode A: capped ship’s cash ledger. Mode B only if a pilot lessor or pro skipper is identified. No in-house insurance: require owner policy and prepare broker partnership. Typical routes: Mediterranean (short stops) and/or seasonal Atlantic corridor (e.g. Canaries – Cape Verde – Caribbean), not worldwide yet.

### Phase 2 — Trust and network

Instant Book conditioned on verified CV, dual ratings, port-entry formalities and MPA/EEZ alerts per leg, NAVIGUIDE weather window, leg tracking (simulator points, optional AIS), emergency button with position, port/leg SEO pages, DAC7 declaration, insurance partnership and deposit buy-down.

### Phase 3 — Scale

More basins and seasons, credential-verified pro skippers, commercial cabin pricing, dynamic pricing in mode B only, deeper formalities automation, mobile app, owner tools (calendar, seasonal pricing).

### Explicitly out of Phase 1 scope

- Carrying insurance risk in-house, or selling policies without ORIAS status.
- Disguised lucrative co-navigation, surge pricing in cost-share mode, Uber-style real-time hail.
- All oceans, scraping competitor offers, or ingesting third-party inventories.
- Holding user funds outside a licensed PSP.

---

## Decisions to make

Status as of 2 December 2026 (Toronto time, UTC−5): none of these decisions are yet made by Clément.

- [ ] Phase 1 priority product: crew legs (ship’s cash), commercial cabin charter, bareboat rental, or a hybrid deliberately reduced to one basin.
- [ ] Pilot basins or routes (e.g. French Riviera / Balearics, and/or seasonal Atlantic corridor).
- [ ] Economic model: Airbnb-style single host fee, split fee, BlaBlaCar-style passenger fee without captain commission, or VogAvecMoi-style membership.
- [ ] Open co-navigation (mode A) in MVP, or start with commercial flow (mode B) only, legally clearer.
- [ ] Insurance: owner policy only, or Phase 1 broker partnership (without carrying risk).
- [ ] Confirm PostgreSQL/PostGIS + Stripe Connect stack and legal vehicle (intermediary, PSP, possible ORIAS registration).

The four arbitrages to decide before opening Phase 1 development are the first four in this list (product, basins, fee model, co-navigation opening).

---

## Primary sources

Selection of official pages used. Other help articles and releases are cited in the body. Consulted 2 December 2026 (Toronto time, UTC−5).

1. [SamBoat — operation, 20% commission, Mangopay, D+1 payout](https://www.samboat.com/help/operation-and-referencing-of-the-advertisements-133)
2. [SamBoat — cancellation terms and BMS clause](https://www.samboat.fr/aide/quelles-sont-les-conditions-dannulation-dune-location-41)
3. [Click&Boat — owner commission, max. 26%](https://help.clickandboat.com/hc/fr/articles/4416564482578-Calculer-les-tarifs-des-r%C3%A9servations-sur-mon-annonce) (2 Jun 2026)
4. [Click&Boat — terms (AXA/Allianz insurance, Stripe/Dalenys, deposit, payment)](https://www.clickandboat.com/en/terms-and-conditions) (15 Oct 2025)
5. [GetMyBoat — owner fees 11.5% / 14.5%](https://getmyboat.zendesk.com/hc/en-us/articles/14264870432027-Owner-Quick-Tips) (16 Nov 2026)
6. [Boatsetter — Fee Policy (65–88.5%, $500 deposit, service fee not published)](https://www.boatsetter.com/legal/fee_policy)
7. [Boatsetter × GetMyBoat — merger release](https://www.getmyboat.com/journal/company-news/boatsetter-getmyboat-merge/) (19 Nov 2026)
8. [Airbnb — single host fee 15.5%](https://www.airbnb.com/resources/hosting-homes/a/how-much-does-airbnb-charge-hosts-288) (13 Oct 2026)
9. [BlaBlaCar — passenger service fees, no driver commission](https://support.blablacar.com/fr-fr/contents/Frais-de-service-OFAtqpgO)
10. [French Ministry of the Sea — official co-navigation flyer](https://www.mer.gouv.fr/sites/default/files/2023-07/Flyer%20co-navigation_web.pdf) (July 2024)
11. [Ille-et-Vilaine prefecture — skipper listing controls, Capitaine 200 / BACPN](https://www.ille-et-vilaine.gouv.fr/Actualites/Espace-presse/2025/Travail-illegal-Controles-des-annonces-en-ligne-de-location-de-navire-avec-skipper) (23 May 2025)
12. [impots.gouv.fr — DAC7, rental of transport means](https://www.impots.gouv.fr/transfert-dinformations-en-application-des-dispositifs-dpi-dac7-plateformes-deconomie-collaborative)
13. [Stripe — card hold duration (7-day window)](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method)
14. [VogAvecMoi — membership pricing](https://www.vogavecmoi.com/fr/club/shop/plans)
15. [FindACrew — Premium pricing (AUD)](https://www.findacrew.com/pricing)
16. [ShareMySea — plans €19.90 and €39.90 TTC/year](https://sharemysea.fr/nos-offres)