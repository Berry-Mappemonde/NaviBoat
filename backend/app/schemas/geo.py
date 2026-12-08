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
    source: str | None = None
    contour_withheld: bool = False


class MpaCatalog(BaseModel):
    protectedseas: int = 0
    protectedseas_without_contour: int = 0
    unesco: int = 0
    natura2000: int = 0


class PortContext(BaseModel):
    port: PortOut
    mpas: list[AreaContext]
    eezs: list[AreaContext]
    mpa_catalog: MpaCatalog = Field(default_factory=MpaCatalog)
