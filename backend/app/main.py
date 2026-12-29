from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agent_public import serve_agent_artifacts
from app.api.router import api_router
from app.config import settings
from app.database import engine, prepare_storage
from app.http_policy import RequestMiddleware, unexpected_error
from app.ingest.blue_intelligence.bootstrap import ensure_geo_catalog
from app.observability import configure_logging, configure_tracing
from app.rate_limit import RateLimitMiddleware
from app.seed.run_seed import seed_if_empty


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.seed_demo_on_startup:
        seed_if_empty()
    else:
        prepare_storage()
        ensure_geo_catalog()
    yield


app = FastAPI(
    title="NaviBoat API",
    version="0.1.0-mvp",
    lifespan=lifespan,
    # NaviBoat configures its own instrumentation only when a collector is set.
    telemetry={"tracing": False, "metrics": False, "logs": False, "auto_configure": False},
)

app.add_exception_handler(Exception, unexpected_error)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "Retry-After", "X-Nsdeploy-LLM-Route"],
)

app.middleware("http")(serve_agent_artifacts)
app.add_middleware(RequestMiddleware)

app.include_router(api_router, prefix="/api")
configure_logging()
configure_tracing(app, engine)
