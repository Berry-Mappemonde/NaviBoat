import { VectorTile } from "@mapbox/vector-tile";
import L from "leaflet";
import Pbf from "pbf";
import { useEffect } from "react";
import { useMap } from "react-leaflet";
import type { VectorLayer } from "../api";
import { naviboatApiUrl } from "../apiOrigin";

const styles = {
  mpas: { fill: "rgba(92, 206, 143, 0.32)", stroke: "#70df9f", zIndex: 320 },
  eezs: { fill: "rgba(66, 145, 231, 0.19)", stroke: "#70afe9", zIndex: 310 },
};

class PolygonTiles extends L.GridLayer {
  private requests = new Map<HTMLElement, AbortController>();

  constructor(private layerName: VectorLayer) {
    super({
      ...styles[layerName],
      maxNativeZoom: 18,
      maxZoom: 19,
      className: `nb-${layerName}-tiles`,
    });
    this.on("tileunload", ({ tile }: L.TileEvent) => this.requests.get(tile)?.abort());
  }

  createTile(coords: L.Coords, done: L.DoneCallback) {
    const canvas = document.createElement("canvas");
    const size = this.getTileSize();
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = size.x * ratio;
    canvas.height = size.y * ratio;
    const controller = new AbortController();
    this.requests.set(canvas, controller);
    const draw = async () => {
      const url = naviboatApiUrl(`/api/geo/tiles/${this.layerName}/${coords.z}/${coords.x}/${coords.y}.mvt`);
      const response = await fetch(url, { signal: controller.signal });
      if (!response.ok) throw new Error(`Could not load ${this.layerName.toUpperCase()} tiles.`);
      const tile = new VectorTile(new Pbf(await response.arrayBuffer()));
      const layer = tile.layers[this.layerName];
      const ctx = canvas.getContext("2d");
      if (!layer || !ctx || controller.signal.aborted) return;

      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      for (let index = 0; index < layer.length; index++) {
        const feature = layer.feature(index);
        if (feature.type !== 3) continue;
        const unesco = this.layerName === "mpas" && feature.properties.source === "unesco";
        ctx.strokeStyle = unesco ? "#e2b657" : styles[this.layerName].stroke;
        ctx.fillStyle = unesco ? "rgba(226, 182, 87, 0.38)" : styles[this.layerName].fill;
        const scale = size.x / feature.extent;
        ctx.beginPath();
        for (const ring of feature.loadGeometry()) {
          ring.forEach(({ x, y }, point) => {
            if (point === 0) ctx.moveTo(x * scale, y * scale);
            else ctx.lineTo(x * scale, y * scale);
          });
          ctx.closePath();
        }
        ctx.fill("evenodd");
        ctx.stroke();
      }
    };
    void draw().then(
      () => { if (!controller.signal.aborted) done(undefined, canvas); },
      (error: Error) => { if (!controller.signal.aborted) done(error, canvas); },
    ).finally(() => this.requests.delete(canvas));
    return canvas;
  }
}

export function VectorTiles({ layer, onError }: { layer: VectorLayer; onError: () => void }) {
  const map = useMap();
  useEffect(() => {
    const tiles = new PolygonTiles(layer);
    tiles.on("tileerror", onError);
    tiles.addTo(map);
    return () => { tiles.remove(); };
  }, [map, layer, onError]);
  return null;
}
