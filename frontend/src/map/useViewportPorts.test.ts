import { act, renderHook } from "@testing-library/react";
import { latLngBounds } from "leaflet";
import { afterEach, expect, it, vi } from "vitest";
import { fetchViewportPorts } from "../api";
import { useViewportPorts, viewportBbox } from "./useViewportPorts";

const leaflet = vi.hoisted(() => ({ map: vi.fn() }));
vi.mock("react-leaflet", () => ({ useMap: leaflet.map }));
vi.mock("../api", () => ({ fetchViewportPorts: vi.fn() }));

afterEach(() => {
  vi.useRealTimers();
  vi.resetAllMocks();
});

it("normalizes a date-line crossing and requests the whole world at most once", () => {
  expect(viewportBbox(latLngBounds([-15, 170], [22, 190]))).toBe("170,-15,-170,22");
  expect(viewportBbox(latLngBounds([-15, -200], [22, 200]))).toBe("-180,-15,180,22");
});

it("debounces zoom and move events, aborts stale reads, and ignores a late reply", async () => {
  vi.useFakeTimers();
  let onMove = () => {};
  let zoom = 2;
  let longitude = 0;
  leaflet.map.mockReturnValue({
    on: (_: string, handler: () => void) => { onMove = handler; },
    off: vi.fn(),
    getCenter: () => ({ lng: longitude }),
    getZoom: () => zoom,
    getBounds: () => latLngBounds([-10, longitude], [10, longitude + 10]),
  });
  const fetcher = vi.mocked(fetchViewportPorts);
  type Page = Awaited<ReturnType<typeof fetchViewportPorts>>;
  let resolveOld!: (page: Page) => void;
  const old = new Promise<Page>(resolve => { resolveOld = resolve; });
  const newest = {
    clusters: [], ports: [{ id: "newer", name: "Newer", longitude: 21, latitude: 0 }],
    next_cursor: null,
  };
  fetcher.mockReturnValueOnce(old).mockResolvedValueOnce(newest);

  const { result, unmount } = renderHook(() => useViewportPorts());
  act(() => { vi.advanceTimersByTime(249); });
  expect(fetcher).not.toHaveBeenCalled();
  act(() => { vi.advanceTimersByTime(1); });
  expect(fetcher).toHaveBeenCalledTimes(1);
  const previousSignal = fetcher.mock.calls[0][3];

  act(() => { zoom = 8; onMove(); });
  expect(previousSignal.aborted).toBe(true);
  act(() => { vi.advanceTimersByTime(200); longitude = 20; onMove(); });
  expect(fetcher).toHaveBeenCalledTimes(1);
  await act(async () => { vi.advanceTimersByTime(250); });
  expect(fetcher).toHaveBeenCalledTimes(2);
  expect(fetcher.mock.calls[1].slice(0, 3)).toEqual(["20,-10,30,10", 8, null]);
  expect(result.current.ports).toEqual(newest.ports);
  await act(async () => { resolveOld({ clusters: [{ latitude: 0, longitude: 0, count: 42 }], ports: [], next_cursor: null }); });
  expect(result.current.ports).toEqual(newest.ports);
  expect(result.current.clusters).toEqual([]);
  unmount();
});
