import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { MapContainer, Marker, Pane, Polyline, TileLayer, Tooltip, useMap } from "react-leaflet";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type { Offer, Port, VectorLayer, ViewportPort, VoyageLeg } from "./api";
import { OfferClusters } from "./components/OfferClusters";
import { useViewportPorts } from "./map/useViewportPorts";
import { VectorTiles } from "./map/VectorTiles";
import { useI18n } from "./i18n/core";
import { legGeometry, portCoordinates, type Coordinates } from "./search";

const worldCenter: Coordinates = [20, 0];
const trackIcon = L.divIcon({ className: "nb-track-marker", iconSize: [16, 16] });
const portIcon = L.divIcon({ className: "nb-port-marker", iconSize: [22, 22] });
const marineRegionsAttribution = '<a href="https://www.marineregions.org/">Marine Regions</a> (CC BY 4.0)';
const mpaAttribution = [
  '<a href="https://navigatormap.org">ProtectedSeas Navigator</a>',
  '<a href="https://doi.org/10.14284/592">UNESCO World Heritage Marine Sites</a>',
  marineRegionsAttribution,
].join(" · ");

function splitAtDateline(points: Coordinates[]): Coordinates[][] {
  const segments: Coordinates[][] = [[]];
  for (const point of points) {
    const current = segments[segments.length - 1];
    const last = current[current.length - 1];
    if (last && Math.abs(point[1] - last[1]) > 180) segments.push([point]);
    else current.push(point);
  }
  return segments;
}

function unwrapLongitudes(points: Coordinates[]): Coordinates[] {
  const unwrapped: Coordinates[] = [];
  for (const [latitude, longitude] of points) {
    const previous = unwrapped[unwrapped.length - 1]?.[1] ?? longitude;
    unwrapped.push([latitude, longitude + 360 * Math.round((previous - longitude) / 360)]);
  }
  return unwrapped;
}

function MapViewport({ points }: { points: Coordinates[] | null }) {
  const map = useMap();
  const lastTarget = useRef<string>();
  useEffect(() => {
    const target = points?.join(";") ?? "";
    if (lastTarget.current === target) return;
    lastTarget.current = target;
    if (points?.length) {
      map.fitBounds(L.latLngBounds(points), { padding: [30, 30], maxZoom: 7 });
    } else {
      map.setView(worldCenter, map.getSize().x < 600 ? 1 : 2);
    }
  }, [map, points]);

  useEffect(() => {
    const resize = new ResizeObserver(() => map.invalidateSize({ debounceMoveend: true }));
    resize.observe(map.getContainer());
    return () => resize.disconnect();
  }, [map]);
  return null;
}

function ViewportMarkers({ onSelectPort }: { onSelectPort: (port: ViewportPort) => void }) {
  const map = useMap();
  const { t, plural, error: describe } = useI18n();
  const { ports, clusters, center, error, retry } = useViewportPorts();
  const visibleLongitude = (longitude: number) => longitude + 360 * Math.round((center - longitude) / 360);

  return (
    <>
      <Pane name="ports" style={{ zIndex: 590 }}>
        {clusters.map(({ latitude, longitude, count }, index) => {
          const position: Coordinates = [latitude, visibleLongitude(longitude)];
          const label = plural("map.zoomPorts", count);
          return <Marker key={`${latitude},${longitude},${count},${index}`} position={position} title={label}
            icon={L.divIcon({ className: "nb-port-cluster", html: String(count), iconSize: [32, 32] })}
            eventHandlers={{
              add: event => (event.target as L.Marker).getElement()?.setAttribute("aria-label", label),
              click: () => map.setView(position, Math.min(map.getZoom() + 2, 8)),
            }} />;
        })}
        {ports.map(port => (
          <Marker key={port.id} position={[port.latitude, visibleLongitude(port.longitude)]}
            icon={portIcon} title={port.name} alt={port.name}
            eventHandlers={{ click: () => onSelectPort(port) }} />
        ))}
      </Pane>
      {error !== null && <div className="map-port-error" role="alert">
        <span>{describe(error)}</span> <button type="button" className="secondary" onClick={retry}>{t("map.retryPorts")}</button>
      </div>}
    </>
  );
}

interface MapViewProps {
  ports: ReadonlyMap<string, Port>;
  offers: readonly Offer[];
  selectedOfferId: string | null;
  selectedOriginId: string | null;
  showcaseLegs: readonly VoyageLeg[];
  activeLegId: string | null;
  trackPosition?: { lat: number; lon: number } | null;
  onSelectLeg: (leg: VoyageLeg) => void;
  onSelectOffer: (id: string) => void;
  onSelectPort: (port: ViewportPort) => void;
  context: ReactNode;
}

export function MapView({
  ports,
  offers,
  selectedOfferId,
  selectedOriginId,
  showcaseLegs,
  activeLegId,
  trackPosition,
  onSelectLeg,
  onSelectOffer,
  onSelectPort,
  context,
}: MapViewProps) {
  const { t } = useI18n();
  const [layers, setLayers] = useState({ mpas: false, eezs: true });
  const [layerErrors, setLayerErrors] = useState({ mpas: false, eezs: false });
  const layerError = useCallback((layer: VectorLayer) =>
    setLayerErrors(previous => ({ ...previous, [layer]: true })), []);
  const mpaError = useCallback(() => layerError("mpas"), [layerError]);
  const eezError = useCallback(() => layerError("eezs"), [layerError]);
  const legLines = useMemo(() => legGeometry(showcaseLegs, ports), [showcaseLegs, ports]);
  const focusPoints = useMemo(() => {
    const leg = legLines.find(({ leg }) => leg.id === activeLegId);
    if (leg) return unwrapLongitudes(leg.points);
    const origin = portCoordinates(ports.get(selectedOriginId ?? ""));
    if (origin) return [origin];
    return legLines.length ? legLines.flatMap(({ points }) => points) : null;
  }, [activeLegId, selectedOriginId, legLines, ports]);

  const trackLng = trackPosition && trackPosition.lon + 360 *
    Math.round(((activeLegId ? focusPoints?.[0]?.[1] ?? 0 : 0) - trackPosition.lon) / 360);

  return (
    <div className="map-panel">
      <MapContainer center={worldCenter} zoom={2} maxZoom={19} scrollWheelZoom className="map-pane">
        <TileLayer
          attribution={`&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>${
            layers.eezs ? ` · ${marineRegionsAttribution}` : ""}${
            layers.mpas ? ` · ${mpaAttribution}` : ""}`}
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          maxZoom={19}
        />
        <MapViewport points={focusPoints} />
        {trackPosition && trackLng !== null && trackLng !== undefined &&
          <Marker position={[trackPosition.lat, trackLng]} icon={trackIcon} interactive={false} keyboard={false}
            alt={t("map.track")} title={t("map.track")}>
            <Tooltip>{t("map.track")}</Tooltip>
          </Marker>}
        {layers.eezs && <VectorTiles layer="eezs" onError={eezError} />}
        {layers.mpas && <VectorTiles layer="mpas" onError={mpaError} />}
        {legLines.map(({ leg, points }) => (
          <Polyline
            key={leg.id}
            positions={leg.id === activeLegId || !leg.route
              ? unwrapLongitudes(points)
              : splitAtDateline(points)}
            className={leg.route ? "voyage-route" : "voyage-route-fallback"}
            pathOptions={{
              color: leg.id === activeLegId ? "#7ee0ff" : "#3db8d6",
              weight: leg.id === activeLegId ? 5 : 3,
              opacity: 0.85,
              dashArray: leg.route ? undefined : "6 6",
            }}
            eventHandlers={{ click: () => onSelectLeg(leg) }}
          >
            <Tooltip>{leg.route ? t("map.route") : t("map.straight")}</Tooltip>
          </Polyline>
        ))}
        <ViewportMarkers onSelectPort={onSelectPort} />
        <OfferClusters offers={offers} ports={ports} selectedOfferId={selectedOfferId} onSelectOffer={onSelectOffer} />
      </MapContainer>
      <fieldset className="map-layers">
        <legend>{t("map.layers")}</legend>
        {legLines.some(({ leg }) => !leg.route) && <p>{t("map.dashed")}</p>}
        {(["mpas", "eezs"] as const).map(layer => (
          <label key={layer} className={`map-layer-${layer}`}>
            <input type="checkbox" checked={layers[layer]} onChange={event => {
              const checked = event.target.checked;
              setLayers(previous => ({ ...previous, [layer]: checked }));
              setLayerErrors(previous => ({ ...previous, [layer]: false }));
            }} />
            {layer === "mpas" ? t("map.mpas") : t("map.eezs")}
          </label>
        ))}
        {(layerErrors.mpas || layerErrors.eezs) && <p role="status">
          {t(layerErrors.mpas && layerErrors.eezs ? "map.tilesError.both" : layerErrors.mpas ? "map.tilesError.mpas" : "map.tilesError.eezs")}
        </p>}
        <p className="map-layer-credit">
          <a href="https://navigatormap.org">{t("map.credit.protectedseas")}</a>
          {" · "}
          <a href="https://doi.org/10.14284/592">{t("map.credit.unesco")}</a>
          {" · "}
          <a href="https://www.marineregions.org/">{t("map.credit.marineRegions")}</a>
          {` (${t("map.credit.license")})`}
        </p>
        <p className="map-layer-credit">{t("map.credit.natura")}</p>
      </fieldset>
      {context}
    </div>
  );
}
