from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import uuid4

from app.expedition import EXPEDITION_DESCRIPTION, is_seed_description
from app.models.enums import LegalMode, OfferType
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


class PriceBreakdownOut(BaseModel):
    base_amount_eur: float
    psp_fee_eur: float
    naviboat_fee_eur: float
    total_eur: float
    base_amount_cents: int
    psp_fee_cents: int
    naviboat_fee_cents: int
    total_amount_cents: int
    currency: str
    label_naviboat_fee: str | None = None


class PortOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    country_code: str
    latitude: float
    longitude: float
    region: str | None = None
    is_marina: bool = True


OfferId = Annotated[
    str, StringConstraints(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
]
Cents = Annotated[int, Field(strict=True, ge=0, le=2**63 - 1)]
Euro = Annotated[Decimal, Field(ge=0, le=Decimal("92233720368547758.07"))]
OfferTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)]


class OfferUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: OfferTitle | None = None
    description: str | None = None
    legal_mode: LegalMode | None = None
    origin_port_id: OfferId | None = None
    dest_port_id: OfferId | None = None
    voyage_id: OfferId | None = None
    voyage_leg_id: OfferId | None = None
    base_amount_cents: Cents | None = None
    base_amount_eur: Euro | None = None
    daily_cost_cap_per_person_cents: Cents | None = None
    daily_cost_cap_per_person_eur: Euro | None = None
    deposit_amount_cents: Cents | None = None
    deposit_amount_eur: Euro | None = None
    zero_profit_acknowledged: bool = False
    skipper_equal_share: bool = False
    commercial_invoice_requested: bool = False
    vessel_id: OfferId | None = None
    skipper_credential_id: OfferId | None = None
    insurance_policy_id: OfferId | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def unique_amount_units(self) -> Self:
        for field in ("base_amount", "daily_cost_cap_per_person", "deposit_amount"):
            if self.model_fields_set.issuperset({f"{field}_cents", f"{field}_eur"}):
                raise ValueError(f"Supply one unit for {field}")
        return self


class OfferCreate(OfferUpdate):
    id: OfferId = Field(default_factory=lambda: f"offer-{uuid4().hex}")
    offer_type: OfferType
    legal_mode: LegalMode
    title: OfferTitle
    currency: Literal["EUR"] = "EUR"
    is_active: bool = False

    # Legacy listing declarations may be sent, but never establish verified status.
    nuc_flag: bool | None = None
    skipper_credential: str | None = None
    passenger_liability_insurance_ref: str | None = None

    @model_validator(mode="after")
    def require_base_amount(self) -> Self:
        if self.base_amount_cents is None and self.base_amount_eur is None:
            raise ValueError("A base amount is required")
        return self


class OfferOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    offer_type: OfferType
    legal_mode: LegalMode
    title: str
    description: str | None
    origin_port_id: str | None
    dest_port_id: str | None
    voyage_id: str | None
    voyage_leg_id: str | None
    base_amount_eur: float
    base_amount_cents: int
    currency: str
    daily_cost_cap_per_person_eur: float | None
    daily_cost_cap_per_person_cents: int | None
    zero_profit_acknowledged: bool
    skipper_equal_share: bool
    nuc_flag: bool | None
    skipper_credential: str | None
    passenger_liability_insurance_ref: str | None
    deposit_amount_eur: float | None
    deposit_amount_cents: int | None
    is_active: bool
    catalog_kind: Literal["expedition", "example", "publisher"] = "publisher"
    price_on_request: bool = False
    price_source: str | None = None
    stage_leg_id: str | None = None
    vessel_id: str | None
    skipper_credential_id: str | None
    insurance_policy_id: str | None
    published_at: datetime | None
    commercial_invoice_requested: bool

    @model_validator(mode="after")
    def current_expedition_copy(self) -> Self:
        # Older databases can be served with startup seeding disabled.
        if self.catalog_kind == "expedition" and is_seed_description(self.description):
            self.description = EXPEDITION_DESCRIPTION
        return self


class PublicVessel(BaseModel):
    name: str
    flag_state: str
    length_m: float | None = None
    cabins: int | None = None
    capacity: int | None = None


class CommercialVerification(BaseModel):
    nuc: bool
    insurance: bool
    skipper: bool | None


class OfferDetailOut(OfferOut):
    has_host: bool
    checkout_base_amount_cents: int
    vessel: PublicVessel | None = None
    commercial_verification: CommercialVerification | None = None


class RentalAvailability(BaseModel):
    available: bool
    reason: str | None = None


class LegLineString(BaseModel):
    type: Literal["LineString"]
    coordinates: list[tuple[float, float]]


class VoyageLegOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    voyage_id: str
    leg_index: int
    origin_port_id: str
    dest_port_id: str
    distance_nm: float | None
    berths_total: int | None
    berths_left: int | None
    planned_route_note: str | None = None
    departure_at: datetime | None = None
    arrival_eta: datetime | None = None
    offer_id: str | None = None
    cabin_offer_id: str | None = None
    source_distance_nm: int | None = None
    route: LegLineString | None = None


class VoyageLegDetailOut(VoyageLegOut):
    weather_window: dict | list | str | None
    formalities: dict | list | str | None
    mpa_eez_alerts: dict | None
    degraded: bool = False
    degraded_reason: str | None = None


class VoyageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    showcase_flag: bool
    total_distance_nm: float | None
    distance_is_approximate: bool | None = None
    planned_stopovers: int | None = None
    vessel_acquired: bool | None = None
    expedition_summary: str | None = None
    departure_date: str | None
    crew_size: int | None
    planned_route_note: str | None
    routed_distance_nm: int | None = None
    distance_gap_nm: int | None = None
    official_source: str | None = None
    route_source: str | None = None
    degraded: bool = False
    degraded_reason: str | None = None
    legs: list[VoyageLegOut] = []


class BookingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    offer_id: str
    guest_name: str
    instant_book: bool
    status: str
    simulation: bool
    start_date: date | None
    end_date: date | None
    seats_reserved: int | None
    contract_reference: str | None


class EscrowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    booking_id: str
    status: str
    capture_trigger: str
    authorized_amount_eur: float
    authorized_amount_cents: int
    deposit_amount_cents: int | None
    deposit_released_at: datetime | None
    capture_scheduled_at: datetime | None
    captured_at: datetime | None
    payout_pending_at: datetime | None
    released_at: datetime | None


class ReferenceCatalogOut(BaseModel):
    marinas: int = 31780
    mpas: int = 4195
    eezs: int = 285


class IngestedCountsOut(BaseModel):
    marinas: int
    mpas: int
    eezs: int


class LastGeoIngestRunOut(BaseModel):
    source_version: str
    entity_kind: str
    record_count: int
    ingested_at: str


class CatalogStatsOut(BaseModel):
    marinas_reference_count: int = 31780
    mpa_reference_count: int = 4195
    eez_reference_count: int = 285
    reference_catalog: ReferenceCatalogOut = ReferenceCatalogOut()
    ingested_counts: IngestedCountsOut
    ports_seeded: int
    offers_count: int
    last_geo_ingest_runs: list[LastGeoIngestRunOut] = []
