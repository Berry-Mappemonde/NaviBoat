from datetime import datetime

from app.models.enums import LegalMode, OfferType
from pydantic import BaseModel, ConfigDict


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


class OfferCreate(BaseModel):
    id: str
    offer_type: OfferType
    legal_mode: LegalMode
    title: str
    description: str | None = None
    origin_port_id: str | None = None
    dest_port_id: str | None = None
    voyage_id: str | None = None
    voyage_leg_id: str | None = None
    base_amount_eur: float
    currency: str = "EUR"
    daily_cost_cap_per_person_eur: float | None = None
    zero_profit_acknowledged: bool = False
    skipper_equal_share: bool = False
    nuc_flag: bool | None = None
    skipper_credential: str | None = None
    passenger_liability_insurance_ref: str | None = None
    deposit_amount_eur: float | None = None
    is_active: bool = True


class OfferUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    legal_mode: LegalMode | None = None
    base_amount_eur: float | None = None
    is_active: bool | None = None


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


class VoyageLegOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    voyage_id: str
    leg_index: int
    origin_port_id: str
    dest_port_id: str
    distance_nm: float | None
    berths_total: int
    berths_left: int
    departure_at: datetime | None = None
    arrival_eta: datetime | None = None
    offer_id: str | None = None


class VoyageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    showcase_flag: bool
    total_distance_nm: float | None
    departure_date: str | None
    crew_size: int | None
    planned_route_note: str | None
    legs: list[VoyageLegOut] = []


class BookingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    offer_id: str
    guest_name: str
    status: str


class EscrowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    booking_id: str
    status: str
    capture_trigger: str
    authorized_amount_eur: float
    captured_at: str | None = None
    released_at: str | None = None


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
