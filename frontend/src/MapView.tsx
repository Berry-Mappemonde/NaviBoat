import { useEffect, useMemo } from "react";
import { MapContainer, Marker, Polyline, Popup, TileLayer, useMap } from "react-leaflet";
import L from "leaflet";
import type { Offer, Port, VoyageLeg } from "./api";

const portIcon = L.divIcon({
  className: "nb-port-marker",
  html: '<div style="width:10px;height:10px;border-radius:50%;background:#3db8d6;border:2px solid #0b1622"></div>',
});

function FitBounds({ points }: { points: [number, number][] }) {
  const map = useMap();
  useEffect(() => {
    if (points.length === 0) return;
    const bounds = L.latLngBounds(points);
    map.fitBounds(bounds, { padding: [30, 30] });
  }, [map, points]);
  return null;
}

interface MapViewProps {
  ports: Port[];
  offers: Offer[];
  selectedOfferId: string | null;
  showcaseLegs: VoyageLeg[];
  activeLegId: string | null;
  onSelectLeg: (leg: VoyageLeg) => void;
}

export function MapView({
  ports,
  offers,
  selectedOfferId,
  showcaseLegs,
  activeLegId,
  onSelectLeg,
}: MapViewProps) {
  const portById = useMemo(() => new Map(ports.map((p) => [p.id, p])), [ports]);

  const offerMarkers = offers
    .map((o) => {
      const portId = o.origin_port_id;
      if (!portId) return null;
      const p = portById.get(portId);
      if (!p) return null;
      return { offer: o, lat: p.latitude, lon: p.longitude };
    })
    .filter(Boolean) as { offer: Offer; lat: number; lon: number }[];

  const legLines: [number, number][][] = showcaseLegs
    .map((leg) => {
      const o = portById.get(leg.origin_port_id);
      const d = portById.get(leg.dest_port_id);
      if (!o || !d) return null;
      return [
        [o.latitude, o.longitude],
        [d.latitude, d.longitude],
      ] as [number, number][];
    })
    .filter(Boolean) as [number, number][][];

  const focusPoints: [number, number][] = [];
  if (activeLegId) {
    const leg = showcaseLegs.find((l) => l.id === activeLegId);
    if (leg) {
      const o = portById.get(leg.origin_port_id);
      const d = portById.get(leg.dest_port_id);
      if (o && d) {
        focusPoints.push([o.latitude, o.longitude], [d.latitude, d.longitude]);
      }
    }
  } else if (selectedOfferId) {
    const sel = offers.find((o) => o.id === selectedOfferId);
    if (sel?.origin_port_id) {
      const p = portById.get(sel.origin_port_id);
      if (p) focusPoints.push([p.latitude, p.longitude]);
    }
  }

  return (
    <MapContainer center={[20, 0]} zoom={2} scrollWheelZoom className="map-pane">
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      {focusPoints.length > 0 && <FitBounds points={focusPoints} />}
      {legLines.map((line, i) => (
        <Polyline
          key={`leg-${i}`}
          positions={line}
          pathOptions={{
            color: showcaseLegs[i]?.id === activeLegId ? "#7ee0ff" : "#3db8d6",
            weight: showcaseLegs[i]?.id === activeLegId ? 5 : 3,
            opacity: 0.85,
          }}
          eventHandlers={{
            click: () => {
              const leg = showcaseLegs[i];
              if (leg) onSelectLeg(leg);
            },
          }}
        />
      ))}
      {ports.map((p) => (
        <Marker key={p.id} position={[p.latitude, p.longitude]} icon={portIcon}>
          <Popup>
            <strong>{p.name}</strong>
            <br />
            {p.country_code}
          </Popup>
        </Marker>
      ))}
      {offerMarkers.map(({ offer, lat, lon }) => (
        <Marker
          key={offer.id}
          position={[lat, lon]}
          opacity={selectedOfferId && selectedOfferId !== offer.id ? 0.5 : 1}
        >
          <Popup>
            <strong>{offer.title}</strong>
            <br />
            {offer.legal_mode === "co_navigation" ? "Mode A — co-navigation" : "Mode B — commercial"}
          </Popup>
        </Marker>
      ))}
    </MapContainer>
  );
}