import { useEffect, useMemo } from "react";
import L from "leaflet";
import "leaflet.markercluster";
import markerUrl from "leaflet/dist/images/marker-icon.png";
import retinaUrl from "leaflet/dist/images/marker-icon-2x.png";
import shadowUrl from "leaflet/dist/images/marker-shadow.png";
import { useMap } from "react-leaflet";
import type { Offer, Port } from "../api";
import { useI18n } from "../i18n/core";
import { portCoordinates } from "../search";

const offerIcon = L.icon({
  iconUrl: markerUrl, iconRetinaUrl: retinaUrl, shadowUrl,
  iconSize: [25, 41], iconAnchor: [12, 41], popupAnchor: [1, -34], shadowSize: [41, 41],
});

interface Props {
  offers: readonly Offer[];
  ports: ReadonlyMap<string, Port>;
  selectedOfferId: string | null;
  onSelectOffer: (id: string) => void;
}

export function OfferClusters({ offers, ports, selectedOfferId, onSelectOffer }: Props) {
  const map = useMap();
  const { t } = useI18n();
  const markers = useMemo(() => offers.flatMap(offer => {
    const position = portCoordinates(ports.get(offer.origin_port_id ?? ""));
    if (!position) return [];
    const marker = L.marker(position, {
      icon: offerIcon,
      title: offer.title,
      alt: t("map.offerMarker", { title: offer.title }),
    });
    const popup = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = offer.title;
    popup.append(title, document.createElement("br"), t(`legalMode.${offer.legal_mode}`));
    marker.bindPopup(popup, { autoPan: false });
    return [{ marker, id: offer.id }];
  }), [offers, ports, t]);

  useEffect(() => {
    const group = L.markerClusterGroup({
      showCoverageOnHover: false,
      maxClusterRadius: 48,
      iconCreateFunction(cluster) {
        const count = cluster.getChildCount();
        return L.divIcon({
          className: "offer-cluster",
          html: `<span aria-label="${t("map.clusterOffers", { count })}">${count}</span>`,
          iconSize: [36, 36],
        });
      },
    });
    const listeners = markers.map(({ marker, id }) => {
      const select = () => onSelectOffer(id);
      marker.on("click", select);
      group.addLayer(marker);
      return () => marker.off("click", select);
    });
    map.addLayer(group);
    return () => {
      map.removeLayer(group);
      group.clearLayers();
      for (const remove of listeners) remove();
    };
  }, [map, markers, onSelectOffer, t]);

  useEffect(() => {
    for (const { marker, id } of markers) {
      marker.setOpacity(selectedOfferId && selectedOfferId !== id ? 0.6 : 1);
      marker.setZIndexOffset(selectedOfferId === id ? 500 : 0);
    }
  }, [markers, selectedOfferId]);

  return null;
}
