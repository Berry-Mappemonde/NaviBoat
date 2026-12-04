from datetime import datetime
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.time_utils import utc_now


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("sender_user_id <> recipient_user_id", name="ck_messages_participants"),
        Index("ix_messages_thread_id_id", "thread_id", "id"),
        Index("ix_messages_sender_id", "sender_user_id", "id"),
        Index("ix_messages_recipient_id", "recipient_user_id", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    thread_id: Mapped[str] = mapped_column(String(64))
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id"))
    booking_id: Mapped[str | None] = mapped_column(ForeignKey("bookings.id"))
    sender_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    recipient_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now()
    )


class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (
        UniqueConstraint("booking_id", "reviewer_user_id", name="uq_reviews_booking_reviewer"),
        CheckConstraint("role IN ('guest', 'skipper_owner')", name="ck_reviews_role"),
        CheckConstraint("rating BETWEEN 1 AND 5", name="ck_reviews_rating"),
        CheckConstraint("reviewer_user_id <> reviewee_user_id", name="ck_reviews_participants"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    booking_id: Mapped[str] = mapped_column(ForeignKey("bookings.id"))
    reviewer_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    reviewee_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    role: Mapped[str] = mapped_column(String(16))
    rating: Mapped[int]
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now()
    )


class CheckEvent(Base):
    __tablename__ = "check_events"
    __table_args__ = (
        CheckConstraint("phase IN ('check_in', 'check_out')", name="ck_check_events_phase"),
        UniqueConstraint(
            "booking_id", "recorded_by", "phase", name="uq_check_events_booking_actor_phase"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    booking_id: Mapped[str] = mapped_column(ForeignKey("bookings.id"))
    phase: Mapped[str] = mapped_column(String(9))
    photo_refs_json: Mapped[list[str]] = mapped_column(JSON)
    checklist_json: Mapped[dict[str, bool]] = mapped_column(JSON)
    notes: Mapped[str | None] = mapped_column(Text)
    recorded_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now()
    )


class CheckEventPhoto(Base):
    __tablename__ = "check_event_photos"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: uuid4().hex)
    check_event_id: Mapped[int] = mapped_column(ForeignKey("check_events.id"), index=True)
    media_type: Mapped[str] = mapped_column(String(16))
    content: Mapped[bytes] = mapped_column(LargeBinary)


class Contract(Base):
    __tablename__ = "contracts"
    __table_args__ = (
        CheckConstraint("legal_mode = 'commercial_charter'", name="ck_contracts_legal_mode"),
        CheckConstraint("length(contract_sha256) = 64", name="ck_contracts_sha256"),
        CheckConstraint(
            "weather_trigger_type IS NULL OR weather_trigger_type IN "
            "('bms', 'named_storm', 'government_warning')",
            name="ck_contracts_weather_type",
        ),
        CheckConstraint(
            "(weather_clause_triggered AND weather_trigger_type IS NOT NULL "
            "AND weather_notice_reference IS NOT NULL) OR "
            "(NOT weather_clause_triggered AND weather_trigger_type IS NULL "
            "AND weather_notice_reference IS NULL)",
            name="ck_contracts_weather_trigger",
        ),
    )

    booking_id: Mapped[str] = mapped_column(ForeignKey("bookings.id"), primary_key=True)
    legal_mode: Mapped[str] = mapped_column(String(24))
    contract_sha256: Mapped[str] = mapped_column(String(64))
    terms_text: Mapped[str] = mapped_column(Text)
    signed_by_guest_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    signed_by_host_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    weather_clause_triggered: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )
    weather_trigger_type: Mapped[str | None] = mapped_column(String(24))
    weather_notice_reference: Mapped[str | None] = mapped_column(String(512))


class EmergencyAlert(Base):
    __tablename__ = "emergency_alerts"
    __table_args__ = (
        CheckConstraint("demo_mode", name="ck_emergency_alerts_demo_mode"),
        CheckConstraint("lat BETWEEN -90 AND 90", name="ck_emergency_alerts_lat"),
        CheckConstraint("lon BETWEEN -180 AND 180", name="ck_emergency_alerts_lon"),
        CheckConstraint("leg_index >= 0", name="ck_emergency_alerts_leg_index"),
        Index("ix_emergency_alerts_voyage_leg", "voyage_id", "leg_index"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    voyage_id: Mapped[str] = mapped_column(ForeignKey("voyages.id"))
    leg_index: Mapped[int]
    triggered_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    last_known_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    contacts_notified_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    demo_mode: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now()
    )
