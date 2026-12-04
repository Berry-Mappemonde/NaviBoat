from fastapi import APIRouter

from app.api.routes import (
    auth,
    bookings,
    compliance,
    documents,
    fleet,
    geo,
    health,
    offers,
    ports,
    pricing,
    voyages,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(auth.me_router)
api_router.include_router(offers.router)
api_router.include_router(ports.router)
api_router.include_router(geo.router)
api_router.include_router(voyages.router)
api_router.include_router(pricing.router)
api_router.include_router(bookings.router)
api_router.include_router(fleet.router)
api_router.include_router(documents.router)
api_router.include_router(compliance.router)
