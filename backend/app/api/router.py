from fastapi import APIRouter

from app.api.routes import bookings, health, offers, ports, pricing, voyages

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(offers.router)
api_router.include_router(ports.router)
api_router.include_router(voyages.router)
api_router.include_router(pricing.router)
api_router.include_router(bookings.router)
