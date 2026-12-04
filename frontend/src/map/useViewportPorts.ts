import { useEffect, useState } from "react";
import type { LatLngBounds } from "leaflet";
import { useMap } from "react-leaflet";
import { fetchViewportPorts, type PortCluster, type ViewportPort } from "../api";

interface ViewportFeatures {
  clusters: PortCluster[];
  ports: ViewportPort[];
}

const wrapLongitude = (lon: number) => ((lon + 180) % 360 + 360) % 360 - 180;

export function viewportBbox(bounds: LatLngBounds) {
  const rawWest = bounds.getWest();
  const rawEast = bounds.getEast();
  const world = rawEast - rawWest >= 360;
  const west = world ? -180 : wrapLongitude(rawWest);
  const east = world ? 180 : wrapLongitude(rawEast);
  const south = Math.max(-90, bounds.getSouth());
  const north = Math.min(90, bounds.getNorth());
  return [west, south, east, north].join(",");
}

export function useViewportPorts() {
  const map = useMap();
  const [features, setFeatures] = useState<ViewportFeatures>({ clusters: [], ports: [] });
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [center, setCenter] = useState(() => map.getCenter().lng);

  useEffect(() => {
    let timer: number | undefined;
    let controller: AbortController | undefined;
    let completedKey: string | undefined;

    const schedule = () => {
      window.clearTimeout(timer);
      controller?.abort();
      setCenter(map.getCenter().lng);
      const bbox = viewportBbox(map.getBounds());
      const zoom = map.getZoom();
      const key = `${bbox}:${zoom}`;
      if (key === completedKey) return;

      timer = window.setTimeout(() => {
        const request = new AbortController();
        controller = request;
        const load = async () => {
          const result: ViewportFeatures = { clusters: [], ports: [] };
          let after: string | null = null;
          do {
            const page = await fetchViewportPorts(bbox, zoom, after, request.signal);
            if (request.signal.aborted) return;
            result.clusters.push(...page.clusters);
            result.ports.push(...page.ports);
            after = page.next_cursor;
          } while (after);
          completedKey = key;
          setFeatures(result);
          setError("");
        };
        void load().catch((failure: unknown) => {
          if (!request.signal.aborted) {
            setError(failure instanceof Error ? failure.message : "Could not load map ports.");
          }
        });
      }, 250);
    };

    map.on("moveend zoomend", schedule);
    schedule();
    return () => {
      map.off("moveend zoomend", schedule);
      window.clearTimeout(timer);
      controller?.abort();
    };
  }, [map, attempt]);

  return { ...features, center, error, retry: () => setAttempt(value => value + 1) };
}
