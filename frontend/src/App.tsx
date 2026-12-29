import { AgenticAssistant } from "./components/AgenticAssistant";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ApiError,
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
import { ExpeditionGear } from "./components/ExpeditionGear";
import { GuestBookingsDrawer } from "./components/GuestBookingsPanel";
import { LanguageSwitch } from "./components/LanguageSwitch";
import { useGuestBookings } from "./guestBookings";
import { TimeoutError, useI18n, type MessageKey } from "./i18n/core";
import { I18nProvider } from "./i18n/I18nProvider";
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
type ReadResult<T> = { data: T; error?: never } | { data?: never; error: unknown };

// Render free tier cold start: say so after 4 s, give up (with Retry) after 90 s.
const wakingAfterMs = 4_000;
const timeoutAfterMs = 90_000;

function useRead<T>(load: Loader<T> | null, refreshEveryMs?: number) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ load: Loader<T>; attempt: number; value: ReadResult<T> }>();
  const [slowRead, setSlowRead] = useState<{ load: Loader<T>; attempt: number }>();

  useEffect(() => {
    if (!load) return;
    const controller = new AbortController();
    const publish = (value: ReadResult<T>) => {
      if (!controller.signal.aborted) setResult({ load, attempt, value });
    };
    const waking = window.setTimeout(() => setSlowRead({ load, attempt }), wakingAfterMs);
    const timeout = window.setTimeout(() => {
      publish({ error: new TimeoutError() });
      controller.abort();
    }, timeoutAfterMs);
    void load(controller.signal).then(
      data => publish({ data }),
      error => publish({ error: error ?? new Error() }),
    ).finally(() => {
      window.clearTimeout(waking);
      window.clearTimeout(timeout);
    });
    return () => {
      window.clearTimeout(waking);
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, [load, attempt]);

  useEffect(() => {
    if (!load || !refreshEveryMs) return;
    const timer = window.setInterval(() => setAttempt(count => count + 1), refreshEveryMs);
    return () => window.clearInterval(timer);
  }, [load, refreshEveryMs]);

  const current = result?.load === load && result.attempt === attempt;
  const value = current || (refreshEveryMs && result?.load === load && result?.value.data)
    ? result?.value : undefined;
  const loading = load !== null && !value;
  return {
    data: value?.data,
    error: value?.error,
    loading,
    slow: loading && slowRead?.load === load && slowRead.attempt === attempt,
    retry: () => setAttempt(count => count + 1),
  };
}

interface ReadStatusProps {
  resource: MessageKey;
  loading: boolean;
  error?: unknown;
  retry: () => void;
  retryLabel?: MessageKey;
}

function ReadStatus({ resource, loading, error, retry, retryLabel }: ReadStatusProps) {
  const { t, error: describe } = useI18n();
  if (error !== undefined) return (
    <div className="resource-error">
      <p className="error" role="alert">{describe(error)}</p>
      <button className="secondary" type="button" onClick={retry}>
        {retryLabel ? t(retryLabel) : t("status.retry", { resource: t(resource) })}
      </button>
    </div>
  );
  return loading ? <p className="meta" role="status">{t("status.loading", { resource: t(resource) })}</p> : null;
}

const emptyOffers: Offer[] = [];
const emptyLegs: VoyageLeg[] = [];

export default function App() {
  return <I18nProvider><Marketplace /></I18nProvider>;
}

function Marketplace() {
  const { t, plural } = useI18n();
  const guestBookings = useGuestBookings();
  const [tabBookingsOpen, setTabBookingsOpen] = useState(false);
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
  const priceOfferId = detail.data && !detail.data.price_on_request ? detail.data.id : null;
  const base = priceOfferId ? detail.data?.base_amount_cents ?? 0 : 0;
  const loadPrice = useMemo(() => priceOfferId && base > 0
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
  const selectedLeg = showcaseLegs.find(leg => leg.id === location.legId)
    ?? showcaseLegs.find(leg => offerId != null && (leg.offer_id === offerId || leg.cabin_offer_id === offerId));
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
    const ids = new Set(showcaseLegs.flatMap(leg => [leg.offer_id, leg.cabin_offer_id]));
    return catalogue.filter(offer => ids.has(offer.id));
  }, [view, visibleOffers, catalogue, showcaseLegs]);
  const originId = detail.data
    ? detail.data.origin_port_id
    : offerId ? offersById.get(offerId)?.origin_port_id : null;
  const selectOffer = useCallback((id: string) => navigate({ offerId: id, legId: null }), [navigate]);
  const selectLeg = useCallback((leg: VoyageLeg) =>
    navigate({ view: "berry", legId: leg.id, offerId: leg.offer_id }), [navigate]);
  const selectCabin = useCallback((leg: VoyageLeg) =>
    navigate({ view: "berry", legId: leg.id, offerId: leg.cabin_offer_id ?? null }), [navigate]);

  useEffect(() => {
    if (offerId && view === "explore") detailsRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [offerId, view]);

  const resetFilters = () => {
    setDraft(emptyFilters);
    navigate({ filters: emptyFilters });
  };
  const filtersWaiting = (Boolean(filters.area) && !ports.data) ||
    (hasScheduleFilter(filters) && !voyages.data);
  const closeDetails = () => navigate({ offerId: null, legId: null });
  const offerMissing = detail.error instanceof ApiError && detail.error.status === 404;
  const waking = [offers, voyages, ports, stats, detail, price].some(read => read.slow);
  const offerDetails = offerId && (
    <section className="offer-details" aria-label={t("details.region")} ref={detailsRef} aria-busy={detail.loading}
      data-testid="offer-details">
      <div className="details-actions">
        <button className="secondary" type="button" data-testid="close-details-button"
          onClick={closeDetails}>{t("details.close")}</button>
      </div>
      {detail.data ? (
        <OfferDetails
          key={detail.data.id}
          offer={detail.data}
          token={token} onMessage={openMessages}
          leg={findOfferLeg(detail.data, legsById)}
          ports={portsById}
          compliance={compliance.data ? <StructuralCheck result={compliance.data} /> :
            <ReadStatus resource="resource.structuralCheck" {...compliance} />}
          price={detail.data.price_on_request ? null
            : price.data ? <PriceBreakdown price={price.data} offer={detail.data} onRetry={price.retry} /> :
            <ReadStatus resource="resource.pricePreview" retryLabel="price.retry" {...price} />}
        />
      ) : offerMissing ? (
        <div className="resource-error" data-testid="offer-not-found">
          <p className="error" role="alert">{t("error.offerNotFound")}</p>
          <button className="secondary" type="button" data-testid="offer-not-found-back" onClick={closeDetails}>
            {t("error.backToList")}
          </button>
        </div>
      ) : <ReadStatus resource="resource.offerDetails" {...detail} />}
    </section>
  );

  return (
    <div className="app-shell">
      <header>
        <div>
          <h1 className="brand"><img src="/naviboat-logo.svg" alt="" width="36" height="36" />NaviBoat</h1>
          <p>{t("app.tagline")}</p>
        </div>
        <nav aria-label={t("nav.label")} className="actions">
          <button className={!accountOpen && view === "explore" ? "" : "secondary"} type="button" aria-current={!accountOpen && view === "explore" ? "page" : undefined}
            data-testid="nav-explore" onClick={() => { setAccountOpen(false); navigate({ view: "explore", legId: null, offerId: null }); }}>{t("nav.explore")}</button>
          <button className={!accountOpen && view === "berry" ? "" : "secondary"} type="button" aria-current={!accountOpen && view === "berry" ? "page" : undefined}
            data-testid="nav-berry" onClick={() => { setAccountOpen(false); navigate({ view: "berry", legId: null, offerId: null }); }}>{t("nav.berry")}</button>
          <button className={!accountOpen && view === "equipment" ? "" : "secondary"} type="button" aria-current={!accountOpen && view === "equipment" ? "page" : undefined}
            data-testid="nav-gear" onClick={() => { setAccountOpen(false); navigate({ view: "equipment", legId: null, offerId: null }); }}>{t("nav.gear")}</button>
          <button className={accountOpen ? "" : "secondary"} aria-current={accountOpen ? "page" : undefined}
            type="button" data-testid="nav-account" onClick={openAccount}>{t("nav.account")}</button>
          <button className="secondary" type="button" aria-haspopup="dialog" data-testid="nav-messages"
            onClick={() => setMessages({})}>{t("nav.messages")}</button>
          <button className="secondary" type="button" aria-haspopup="dialog" data-testid="nav-my-bookings"
            onClick={() => setTabBookingsOpen(true)}>
            {t("nav.myBookings")}{guestBookings.length > 0 &&
              <span className="nav-count" data-testid="nav-my-bookings-count"> · {guestBookings.length}</span>}
          </button>
          <AgenticAssistant />
        </nav>
        <LanguageSwitch />
      </header>
      {waking && <p className="waking-banner" role="status" data-testid="waking-banner">{t("status.waking")}</p>}
      {tabBookingsOpen && <GuestBookingsDrawer onDismiss={() => setTabBookingsOpen(false)}
        onChange={() => { voyages.retry(); berry.retry(); }} />}

      {messages && <MessagingDrawer token={token} target={messages.target}
        onDismiss={() => setMessages(null)} onAccount={openAccount} />}
      {accountOpen ? <AccountWorkspace ports={ports.data ?? []} voyages={voyages.data ?? []}
        token={token} setToken={setToken} onMessage={openMessages}
        onChange={() => { offers.retry(); voyages.retry(); stats.retry(); detail.retry(); }}
        onPublished={offer => {
          setAccountOpen(false);
          navigate({ view: "explore", offerId: offer.id, legId: null });
        }} /> : view === "equipment" ? (
        <main className="equipment-page">
          <ExpeditionGear />
        </main>
      ) : <main className="layout">
        <aside className="sidebar" aria-label={t("marketplace.label")}>
          {view === "explore" && offerDetails}
          {view === "explore" ? (
            <OfferFilters filters={draft} onChange={setDraft}
              onApply={() => {
                const applied = { ...draft, area: draft.area.trim() };
                setDraft(applied);
                navigate({ filters: applied });
              }}
              onReset={resetFilters} />
          ) : (
            berry.data ? (
              <BerryShowcase voyage={berry.data} ports={portsById} offers={offersById}
                activeLegId={activeLegId} onSelectLeg={selectLeg} onSelectCabin={selectCabin}
                detail={legDetail.data} detailStatus={<ReadStatus resource="resource.legDetails" {...legDetail} />}
                offerDetails={offerDetails}
                tracker={tracking.data ? <VoyageTracker
                  key={`${tracking.data.voyage_id}:${tracking.data.leg_index}`}
                  tracking={tracking.data} token={token} onAccount={openAccount} />
                  : <ReadStatus resource="resource.legTracking" {...tracking} />} />
            ) : <ReadStatus resource="resource.showcase" {...berry} />
          )}

          {view === "berry" && !activeLegId && offerDetails}

          <ReadStatus resource="resource.ports" {...ports} />
          <ReadStatus resource="resource.voyageLegs" {...voyages} />
          <ReadStatus resource="resource.offers" {...offers} />
          {view === "explore" && offers.data && !filtersWaiting && (
            <section aria-label={t("explore.region")} data-testid="explore-offers">
              {visibleOffers.length === 0 ? (
                <div className="empty-state" data-testid="explore-empty">
                  <p role="status"><strong>{t("explore.empty")}</strong></p>
                  <p className="meta">{t("explore.emptyHint")}</p>
                  <button type="button" className="secondary" data-testid="explore-empty-clear" onClick={resetFilters}>
                    {t("filters.clear")}
                  </button>
                </div>
              ) : <p className="meta" role="status" data-testid="explore-count">{plural("explore.count", visibleOffers.length)}</p>}
              {visibleOffers.map(offer => (
                <OfferCard key={offer.id} offer={offer} ports={portsById}
                  selected={offer.id === offerId} onSelect={selectOffer} />
              ))}
            </section>
          )}

          <section className="catalogue meta" aria-label={t("catalogue.region")}>
            <ReadStatus resource="resource.catalogueCounts" {...stats} />
            {stats.data && <CatalogCounts stats={stats.data} />}
          </section>
        </aside>

        <MapView ports={portsById} offers={mapOffers} selectedOfferId={offerId}
          selectedOriginId={originId ?? null} showcaseLegs={showcaseLegs} activeLegId={activeLegId}
          trackPosition={tracking.data?.position ?? null}
          onSelectLeg={selectLeg} onSelectOffer={selectOffer} onSelectPort={selectPort}
          context={selectedPort && <PortContextCard selected={selectedPort} context={portContext.data}
            stats={stats.data} status={<ReadStatus resource="resource.portContext" {...portContext} />}
            onClose={closePort} />} />
      </main>}
    </div>
  );
}
