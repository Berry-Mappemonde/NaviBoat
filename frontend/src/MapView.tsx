import { useEffect, useMemo } from "react";
import { MapContainer, Marker, Pane, Polyline, Popup, TileLayer, useMap } from "react-leaflet";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type { Offer, Port, VoyageLeg } from "./api";
import { OfferClusters } from "./components/OfferClusters";
import { legGeometry, portCoordinates, type Coordinates } from "./search";

const worldCenter: Coordinates = [20, 0];

const portIcon = L.divIcon({
  className: "nb-port-marker",
  iconSize: [10, 10],
});

function MapViewport({ points }: { points: Coordinates[] | null }) {
  const map = useMap();
  useEffect(() => {
    if (points?.length) {
      map.fitBounds(L.latLngBounds(points), { padding: [30, 30], maxZoom: 7 });
    } else {
      map.setView(worldCenter, 2);
    }
  }, [map, points]);

  useEffect(() => {
    const resize = new ResizeObserver(() => map.invalidateSize({ debounceMoveend: true }));
    resize.observe(map.getContainer());
    return () => resize.disconnect();
  }, [map]);
  return null;
}

interface MapViewProps {
  ports: ReadonlyMap<string, Port>;
  offers: readonly Offer[];
  selectedOfferId: string | null;
  selectedOriginId: string | null;
  showcaseLegs: readonly VoyageLeg[];
  activeLegId: string | null;
  onSelectLeg: (leg: VoyageLeg) => void;
  onSelectOffer: (id: string) => void;
}

export function MapView({
  ports,
  offers,
  selectedOfferId,
  selectedOriginId,
  showcaseLegs,
  activeLegId,
  onSelectLeg,
  onSelectOffer,
}: MapViewProps) {
  const portMarkers = useMemo(() => Array.from(ports.values()).flatMap(port => {
    const position = portCoordinates(port);
    return position ? [{ position, port }] : [];
  }), [ports]);
  const legLines = useMemo(() => legGeometry(showcaseLegs, ports), [showcaseLegs, ports]);
  const focusPoints = useMemo(() => {
    const leg = legLines.find(({ leg }) => leg.id === activeLegId);
    if (leg) return leg.points;
    const origin = portCoordinates(ports.get(selectedOriginId ?? ""));
    if (origin) return [origin];
    return legLines.length ? legLines.flatMap(({ points }) => points) : null;
  }, [activeLegId, selectedOriginId, legLines, ports]);

  return (
    <MapContainer center={worldCenter} zoom={2} maxZoom={19} scrollWheelZoom className="map-pane">
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        maxZoom={19}
      />
      <MapViewport points={focusPoints} />
      {legLines.map(({ leg, points }) => (
        <Polyline
          key={leg.id}
          positions={points}
          pathOptions={{
            color: leg.id === activeLegId ? "#7ee0ff" : "#3db8d6",
            weight: leg.id === activeLegId ? 5 : 3,
            opacity: 0.85,
          }}
          eventHandlers={{ click: () => onSelectLeg(leg) }}
        />
      ))}
      <Pane name="ports" style={{ zIndex: 590 }}>
        {portMarkers.map(({ port, position }) => (
          <Marker key={port.id} position={position} icon={portIcon} title={port.name}>
            <Popup>
              <strong>{port.name}</strong>
              <br />
              {port.country_code}
            </Popup>
          </Marker>
        ))}
      </Pane>
      <OfferClusters offers={offers} ports={ports} selectedOfferId={selectedOfferId} onSelectOffer={onSelectOffer} />
    </MapContainer>
  );
}
