import { AgenticAssistant } from "./components/AgenticAssistant";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  fetchBerryShowcase,
  fetchCatalogStats,
  fetchOffer,
  fetchOfferCompliance,
  fetchOffers,
  fetchPortContext,
  fetchPortsByIds,
  fetchPricingCents,
  fetchVoyageLeg,
  fetchVoyageTracking,
  fetchVoyages,
  type Offer,
  type ViewportPort,
  type VoyageLeg,
} from "./api";
import { AccountWorkspace } from "./components/AccountWorkspace";
import { BerryShowcase } from "./components/BerryShowcase";
import { MessagingDrawer, type MessagingTarget } from "./components/MessagingDrawer";
import { VoyageTracker } from "./components/VoyageTracker";
import { OfferCard } from "./components/OfferCard";
import { OfferDetails, StructuralCheck } from "./components/OfferDetails";
import { OfferFilters } from "./components/OfferFilters";
import { PriceBreakdown } from "./components/PriceBreakdown";
import { CatalogCounts } from "./map/CatalogCounts";
import { PortContextCard } from "./map/PortContextCard";
import { MapView } from "./MapView";
import {
  emptyFilters,
  filterOffers,
  findOfferLeg,
  hasScheduleFilter,
  indexLegs,
  readLocation,
  writeLocation,
  type LocationState,
} from "./search";

type Loader<T> = (signal: AbortSignal) => Promise<T>;
type ReadResult<T> = { data: T; error?: never } | { data?: never; error: string };

function useRead<T>(load: Loader<T> | null, refreshEveryMs?: number) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ load: Loader<T>; attempt: number; value: ReadResult<T> }>();

  useEffect(() => {
    if (!load) return;
    const controller = new AbortController();
    const publish = (value: ReadResult<T>) => {
      if (!controller.signal.aborted) setResult({ load, attempt, value });
    };
    void load(controller.signal).then(
      data => publish({ data }),
      error => publish({ error: error instanceof Error ? error.message : "The request failed." }),
    );
    return () => controller.abort();
  }, [load, attempt]);

  useEffect(() => {
    if (!load || !refreshEveryMs) return;
    const timer = window.setInterval(() => setAttempt(count => count + 1), refreshEveryMs);
    return () => window.clearInterval(timer);
  }, [load, refreshEveryMs]);

  const current = result?.load === load && result.attempt === attempt;
  const value = current || (refreshEveryMs && result?.load === load && result?.value.data)
    ? result?.value : undefined;
  return {
    data: value?.data,
    error: value?.error,
    loading: load !== null && !value,
    retry: () => setAttempt(count => count + 1),
  };
}

interface ReadStatusProps {
  resource: string;
  loading: boolean;
  error?: string;
  retry: () => void;
}

function ReadStatus({ resource, loading, error, retry }: ReadStatusProps) {
  if (error) return (
    <div className="resource-error">
      <p className="error" role="alert">{error}</p>
      <button className="secondary" type="button" onClick={retry}>Retry {resource}</button>
    </div>
  );
  return loading ? <p className="meta" role="status">Loading {resource}…</p> : null;
}

const emptyOffers: Offer[] = [];
const emptyLegs: VoyageLeg[] = [];

export default function App() {
  const [location, setLocation] = useState(() => readLocation(window.location.search));
  const [draft, setDraft] = useState(location.filters);
  const [accountOpen, setAccountOpen] = useState(false);
  const [token, setAccountToken] = useState(() => sessionStorage.getItem("naviboat.session"));
  const [messages, setMessages] = useState<{ target?: MessagingTarget } | null>(null);
  const setToken = useCallback((value: string | null) => {
    if (value) sessionStorage.setItem("naviboat.session", value);
    else {
      sessionStorage.removeItem("naviboat.session");
      setMessages(null);
    }
    setAccountToken(value);
  }, []);
  const openAccount = () => {
    setMessages(null);
    setAccountOpen(true);
    setSelectedPort(null);
  };
  const openMessages = (target: MessagingTarget) => setMessages({ target });
  const [selectedPort, setSelectedPort] = useState<ViewportPort | null>(null);
  const portTrigger = useRef<HTMLElement | null>(null);
  const selectPort = useCallback((port: ViewportPort) => {
    portTrigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setSelectedPort(port);
  }, []);
  const closePort = () => {
    setSelectedPort(null);
    portTrigger.current?.focus({ preventScroll: true });
  };
  const currentLocation = useRef(location);
  const { filters, view, offerId } = location;
  const detailsRef = useRef<HTMLElement>(null);

  useEffect(() => {
    const onPopState = () => {
      const next = readLocation(window.location.search);
      currentLocation.current = next;
      setLocation(next);
      setDraft(next.filters);
      setAccountOpen(false);
      setMessages(null);
      setSelectedPort(null);
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const navigate = useCallback((update: Partial<LocationState>) => {
    const next = { ...currentLocation.current, ...update };
    const search = writeLocation(next);
    if (search !== window.location.search) {
      window.history.pushState(null, "", `${window.location.pathname}${search}${window.location.hash}`);
      currentLocation.current = next;
      setLocation(next);
    }
  }, []);

  const type = view === "explore" ? filters.type || filters.skipper : "";
  const mode = view === "explore" ? filters.mode : "";
  const loadOffers = useCallback((signal: AbortSignal) => {
    const params: Record<string, string> = {};
    if (type) params.offer_type = type;
    if (mode) params.legal_mode = mode;
    return fetchOffers(params, signal);
  }, [type, mode]);

  const offers = useRead(loadOffers);
  const voyages = useRead(fetchVoyages);
  const berry = useRead(view === "berry" ? fetchBerryShowcase : null);
  const stats = useRead(fetchCatalogStats);
  const portId = selectedPort?.id;
  const loadPortContext = useCallback((signal: AbortSignal) => fetchPortContext(portId!, signal), [portId]);
  const portContext = useRead(portId ? loadPortContext : null);
  const loadOffer = useCallback((signal: AbortSignal) => fetchOffer(offerId!, signal), [offerId]);
  const loadCompliance = useCallback((signal: AbortSignal) => fetchOfferCompliance(offerId!, signal), [offerId]);
  const detail = useRead(offerId ? loadOffer : null);
  const compliance = useRead(detail.data ? loadCompliance : null);
  const priceOfferId = detail.data?.id;
  const base = detail.data?.base_amount_cents;
  const loadPrice = useMemo(() => priceOfferId && base !== undefined
    ? (signal: AbortSignal) => fetchPricingCents(base, signal)
    : null, [priceOfferId, base]);
  const price = useRead(loadPrice);

  const legsById = useMemo(() => indexLegs([
    ...(voyages.data ?? []), ...(berry.data ? [berry.data] : []),
  ]), [voyages.data, berry.data]);
  const catalogue = offers.data ?? emptyOffers;
  const portKeys = JSON.stringify([...new Set([
    ...catalogue.flatMap(offer => [offer.origin_port_id, offer.dest_port_id]),
    ...[...legsById.values()].flatMap(leg => [leg.origin_port_id, leg.dest_port_id]),
    detail.data?.origin_port_id, detail.data?.dest_port_id,
  ].filter((id): id is string => Boolean(id)))].sort());
  const loadPorts = useCallback((signal: AbortSignal) => fetchPortsByIds(JSON.parse(portKeys), signal), [portKeys]);
  const ports = useRead(loadPorts);
  const portsById = useMemo(() => new Map(ports.data?.map(port => [port.id, port])), [ports.data]);
  const offersById = useMemo(() => new Map(catalogue.map(offer => [offer.id, offer])), [catalogue]);
  const visibleOffers = useMemo(
    () => filterOffers(catalogue, filters, portsById, legsById),
    [catalogue, filters, portsById, legsById],
  );

  const showcaseLegs = berry.data?.legs ?? emptyLegs;
  const selectedLeg = showcaseLegs.find(leg =>
    offerId ? leg.offer_id === offerId : leg.id === location.legId);
  const activeLegId = selectedLeg?.id ?? null;
  const activeLegIndex = selectedLeg?.leg_index;
  const activeVoyageId = selectedLeg?.voyage_id;
  const loadLeg = useMemo(() => activeVoyageId && activeLegIndex !== undefined
    ? (signal: AbortSignal) => fetchVoyageLeg(activeVoyageId, activeLegIndex, signal)
    : null, [activeVoyageId, activeLegIndex]);
  const legDetail = useRead(loadLeg);
  const trackingVoyageId = !accountOpen && view === "berry" ? berry.data?.id : undefined;
  const loadTracking = useMemo(() => trackingVoyageId
    ? (signal: AbortSignal) => fetchVoyageTracking(trackingVoyageId, activeLegIndex, signal)
    : null, [trackingVoyageId, activeLegIndex]);
  const tracking = useRead(loadTracking, 30_000);
  const mapOffers = useMemo(() => {
    if (view === "explore") return visibleOffers;
    const ids = new Set(showcaseLegs.map(leg => leg.offer_id));
    return catalogue.filter(offer => ids.has(offer.id));
  }, [view, visibleOffers, catalogue, showcaseLegs]);
  const originId = detail.data
    ? detail.data.origin_port_id
    : offerId ? offersById.get(offerId)?.origin_port_id : null;
  const selectOffer = useCallback((id: string) => navigate({ offerId: id, legId: null }), [navigate]);
  const selectLeg = useCallback((leg: VoyageLeg) =>
    navigate({ view: "berry", legId: leg.id, offerId: leg.offer_id }), [navigate]);

  useEffect(() => {
    if (offerId && view === "explore") detailsRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [offerId, view]);

  const filtersWaiting = (Boolean(filters.area) && !ports.data) ||
    (hasScheduleFilter(filters) && !voyages.data);
  const offerDetails = offerId && (
    <section className="offer-details" aria-label="Offer details" ref={detailsRef} aria-busy={detail.loading}>
      <div className="details-actions">
        <button className="secondary" type="button"
          onClick={() => navigate({ offerId: null, legId: null })}>Close details</button>
      </div>
      {detail.data ? (
        <OfferDetails
          key={detail.data.id}
          offer={detail.data}
          token={token} onMessage={openMessages}
          leg={findOfferLeg(detail.data, legsById)}
          ports={portsById}
          compliance={compliance.data ? <StructuralCheck result={compliance.data} /> :
            <ReadStatus resource="structural check" {...compliance} />}
          price={price.data ? <PriceBreakdown price={price.data} offer={detail.data} onRetry={price.retry} /> :
            <ReadStatus resource="price preview" {...price} />}
        />
      ) : <ReadStatus resource="offer details" {...detail} />}
    </section>
  );

  return (
    <div className="app-shell">
      <header>
        <div>
          <h1>NaviBoat</h1>
          <p>Worldwide maritime marketplace</p>
        </div>
        <nav aria-label="Main navigation" className="actions">
          <button className={!accountOpen && view === "explore" ? "" : "secondary"} type="button" aria-current={!accountOpen && view === "explore" ? "page" : undefined}
            onClick={() => { setAccountOpen(false); navigate({ view: "explore", legId: null, offerId: null }); }}>Explore</button>
          <button className={!accountOpen && view === "berry" ? "" : "secondary"} type="button" aria-current={!accountOpen && view === "berry" ? "page" : undefined}
            onClick={() => { setAccountOpen(false); navigate({ view: "berry", legId: null, offerId: null }); }}>Berry-Mappemonde</button>
          <button className={accountOpen ? "" : "secondary"} aria-current={accountOpen ? "page" : undefined}
            type="button" onClick={openAccount}>Account</button>
          <button className="secondary" type="button" aria-haspopup="dialog"
            onClick={() => setMessages({})}>Messages</button>
          <AgenticAssistant />
        </nav>
      </header>

      {messages && <MessagingDrawer token={token} target={messages.target}
        onDismiss={() => setMessages(null)} onAccount={openAccount} />}
      {accountOpen ? <AccountWorkspace ports={ports.data ?? []} voyages={voyages.data ?? []}
        token={token} setToken={setToken} onMessage={openMessages}
        onChange={() => { offers.retry(); voyages.retry(); stats.retry(); detail.retry(); }}
        onPublished={offer => {
          setAccountOpen(false);
          navigate({ view: "explore", offerId: offer.id, legId: null });
        }} /> : <main className="layout">
        <aside className="sidebar" aria-label="Marketplace">
          {view === "explore" && offerDetails}
          {view === "explore" ? (
            <OfferFilters filters={draft} onChange={setDraft}
              onApply={() => {
                const applied = { ...draft, area: draft.area.trim() };
                setDraft(applied);
                navigate({ filters: applied });
              }}
              onReset={() => {
                setDraft(emptyFilters);
                navigate({ filters: emptyFilters });
              }} />
          ) : (
            berry.data ? (
              <BerryShowcase voyage={berry.data} ports={portsById} offers={offersById}
                activeLegId={activeLegId} onSelectLeg={selectLeg}
                detail={legDetail.data} detailStatus={<ReadStatus resource="leg details" {...legDetail} />}
                offerDetails={offerDetails}
                tracker={tracking.data ? <VoyageTracker
                  key={`${tracking.data.voyage_id}:${tracking.data.leg_index}`}
                  tracking={tracking.data} token={token} onAccount={openAccount} />
                  : <ReadStatus resource="leg tracking" {...tracking} />} />
            ) : <ReadStatus resource="showcase" {...berry} />
          )}

          {view === "berry" && !activeLegId && offerDetails}

          <ReadStatus resource="ports" {...ports} />
          <ReadStatus resource="voyage legs" {...voyages} />
          <ReadStatus resource="offers" {...offers} />
          {view === "explore" && offers.data && !filtersWaiting && (
            <section aria-label="Explore offers">
              <p className="meta" role="status">
                {visibleOffers.length === 0 ? "No offers match these filters." :
                  `${visibleOffers.length} ${visibleOffers.length === 1 ? "offer" : "offers"}`}
              </p>
              {visibleOffers.map(offer => (
                <OfferCard key={offer.id} offer={offer} ports={portsById}
                  selected={offer.id === offerId} onSelect={selectOffer} />
              ))}
            </section>
          )}

          <section className="catalogue meta" aria-label="Map catalogue">
            <ReadStatus resource="catalogue counts" {...stats} />
            {stats.data && <CatalogCounts stats={stats.data} />}
          </section>
        </aside>

        <MapView ports={portsById} offers={mapOffers} selectedOfferId={offerId}
          selectedOriginId={originId ?? null} showcaseLegs={showcaseLegs} activeLegId={activeLegId}
          trackPosition={tracking.data?.position ?? null}
          onSelectLeg={selectLeg} onSelectOffer={selectOffer} onSelectPort={selectPort}
          context={selectedPort && <PortContextCard selected={selectedPort} context={portContext.data}
            stats={stats.data} status={<ReadStatus resource="port context" {...portContext} />}
            onClose={closePort} />} />
      </main>}
    </div>
  );
}
