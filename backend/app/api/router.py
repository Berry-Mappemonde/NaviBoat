from fastapi import APIRouter

from app.api.routes import (
    agent_llm,
    auth,
    booking_trust,
    bookings,
    compliance,
    documents,
    expedition_gear,
    fleet,
    geo,
    health,
    maritime_safety,
    messages,
    offers,
    ports,
    pricing,
    voyages,
)

api_router = APIRouter()
api_router.include_router(agent_llm.router)
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(auth.me_router)
api_router.include_router(offers.router)
api_router.include_router(ports.router)
api_router.include_router(geo.router)
api_router.include_router(voyages.router)
api_router.include_router(maritime_safety.router)
api_router.include_router(pricing.router)
api_router.include_router(bookings.router)
api_router.include_router(booking_trust.router)
api_router.include_router(messages.router)
api_router.include_router(fleet.router)
api_router.include_router(documents.router)
api_router.include_router(compliance.router)
api_router.include_router(expedition_gear.router)
