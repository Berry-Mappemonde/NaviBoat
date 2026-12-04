from app.schemas.common import PortOut
from pydantic import BaseModel, Field


class ViewportPort(BaseModel):
    id: str
    name: str
    latitude: float
    longitude: float


class PortCluster(BaseModel):
    latitude: float
    longitude: float
    count: int


class ViewportPorts(BaseModel):
    clusters: list[PortCluster] = Field(default_factory=list)
    ports: list[ViewportPort] = Field(default_factory=list)
    next_cursor: str | None = None


class AreaContext(BaseModel):
    id: str
    name: str
    source_id: str
    source_version: str
    sovereignty: str | None
    jurisdiction: str | None


class PortContext(BaseModel):
    port: PortOut
    mpas: list[AreaContext]
    eezs: list[AreaContext]
