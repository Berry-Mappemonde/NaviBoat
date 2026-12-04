import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  ApiError, fetchPricingCents, fetchRentalAvailability, issueBookingInvoice, newBookingKey, progressEscrow,
  readBooking, submitBooking,
  type BookingReceipt, type BookingView, type EscrowEvent, type EscrowStatus,
  type Offer, type PriceBreakdown as Price, type VoyageLeg,
} from "../api";
import { formatCents, isMoneyAmount, validPreview } from "../format";
import { BookingTrustPanel, GuestContractPreview } from "./BookingTrustPanel";
import type { MessagingTarget } from "./MessagingDrawer";
import { PriceBreakdown } from "./PriceBreakdown";

const escrowLabels: Record<EscrowStatus, string> = {
  authorized: "Authorized", capture_scheduled: "Capture scheduled", captured: "Captured",
  payout_pending: "Payout pending", paid_out: "Paid out", voided: "Voided",
  refunded: "Refunded", disputed: "Disputed",
};

const milestones = ["authorized", "capture_scheduled", "captured", "payout_pending", "paid_out"] as const;

function EscrowTimeline({ escrow }: { escrow: BookingView["escrow"] }) {
  const reached = [true, escrow.capture_scheduled_at, escrow.captured_at, escrow.payout_pending_at, escrow.released_at];
  const status = escrow.status;
  const exceptional = status === "voided" || status === "refunded" || status === "disputed";
  return (
    <section aria-label="Escrow timeline">
      <h4>Escrow timeline</h4>
      <p role="status">Current status: <strong>{escrowLabels[status]}</strong></p>
      <ol className="escrow-timeline">
        {milestones.map((step, index) => (!exceptional || reached[index]) && (
          <li key={step} data-reached={Boolean(reached[index])} aria-current={status === step ? "step" : undefined}>
            {escrowLabels[step]}
          </li>
        ))}
        {exceptional && <li aria-current="step">{escrowLabels[status]}</li>}
      </ol>
    </section>
  );
}

function BookingBreakdown({ view, currency }: { view: BookingView; currency: string }) {
  const { cash_box: cash, invoice } = view;
  const money = (cents: number | null) => formatCents(cents, currency);
  if (cash) {
    return (
      <section aria-label="Ship’s Cash Box">
        <h4>Ship’s Cash Box</h4>
        <dl className="facts">
          <dt>Daily cap per person</dt><dd>{money(cash.daily_cap_per_person_cents)}</dd>
          <dt>Chargeable days</dt><dd>{cash.days}</dd>
          <dt>Receipted expenses</dt><dd>{money(cash.actual_cost_cents)}</dd>
          {cash.settled_at && <>
            <dt>People including skipper</dt><dd>{cash.people}</dd>
            <dt>Daily share per person (before cent allocation)</dt><dd>{money(cash.actual_daily_share_per_person_cents)}</dd>
            <dt>Skipper’s equal share</dt><dd>{money(cash.skipper_equal_share_cents)}</dd>
            {cash.skipper_contribution_cents !== cash.skipper_equal_share_cents &&
              <><dt>Skipper’s contribution including shortfall</dt><dd>{money(cash.skipper_contribution_cents)}</dd></>}
            <dt>Guest regularization refund</dt><dd>{money(cash.guest_refund_cents)}</dd>
          </>}
        </dl>
        {cash.items.length > 0 && <ul>
          {cash.items.map(item => <li key={item.id}>{item.description} · {money(item.amount_cents)}</li>)}
        </ul>}
        {!cash.settled_at && <p className="meta">The skipper’s share and any refund are calculated at settlement.</p>}
      </section>
    );
  }
  if (invoice) {
    return (
      <section aria-label="VAT invoice summary">
        <h4>VAT invoice summary</h4>
        <p>{invoice.number ? `Simulated invoice ${invoice.number}` : "Estimate · Invoice available after simulated payout"}</p>
        <dl className="facts">
          <dt>Contract reference</dt><dd>{view.booking.contract_reference}</dd>
          <dt>Charter fare before VAT</dt><dd>{money(invoice.net_amount_cents)}</dd>
          <dt>Simulated VAT ({invoice.vat_rate_bps / 100}%)</dt><dd>{money(invoice.vat_amount_cents)}</dd>
          <dt>Charter fare including VAT</dt><dd>{money(invoice.gross_amount_cents)}</dd>
        </dl>
      </section>
    );
  }
  return null;
}

export function CheckoutPanel({ offer, leg, token, onMessage }: {
  offer: Offer;
  leg?: VoyageLeg;
  token: string | null;
  onMessage: (target: MessagingTarget) => void;
}) {
  const wholeBoat = offer.offer_type === "bareboat" || offer.offer_type === "skippered_charter";
  const [seats, setSeats] = useState("1");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [guest, setGuest] = useState("");
  const [quote, setQuote] = useState<Price | null>(null);
  const [quoteError, setQuoteError] = useState("");
  const [quoteRetry, retryQuote] = useState(0);
  const [availability, setAvailability] = useState<{ window: string; open: boolean; message: string; failed?: boolean }>();
  const [availabilityRetry, retryAvailability] = useState(0);
  const [receipt, setReceipt] = useState<BookingReceipt | null>(null);
  const [view, setView] = useState<BookingView | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const attempt = useRef<{ signature: string; key: string } | null>(null);
  const unitPrice = offer.checkout_base_amount_cents ?? offer.base_amount_cents;
  const quantity = wholeBoat ? 1 : Number(seats);
  const base = unitPrice * quantity;
  const quotedOffer = { ...offer, base_amount_cents: base };
  const hasInventory = wholeBoat || Boolean(offer.voyage_leg_id && (leg?.berths_left ?? 1) > 0);
  const canQuote = hasInventory && Number.isSafeInteger(quantity) && quantity > 0 &&
    (wholeBoat || leg?.berths_left == null || quantity <= leg.berths_left) && isMoneyAmount(base) && base > 0;
  const currentQuote = quote?.base_amount_cents === base ? quote : null;
  const priceValid = canQuote && currentQuote && validPreview(currentQuote, quotedOffer);
  const datesValid = !wholeBoat || Boolean(startDate && endDate && endDate > startDate);
  const rentalWindow = `${offer.id}:${startDate}:${endDate}`;
  const currentAvailability = availability?.window === rentalWindow ? availability : undefined;
  const canBook = datesValid && (!wholeBoat || currentAvailability?.open);

  useEffect(() => {
    if (!canQuote || receipt) return;
    const controller = new AbortController();
    setQuote(null);
    setQuoteError("");
    fetchPricingCents(base, controller.signal).then(setQuote).catch((reason: unknown) => {
      if (!controller.signal.aborted) setQuoteError(reason instanceof Error ? reason.message : "Could not load price.");
    });
    return () => controller.abort();
  }, [base, canQuote, quoteRetry, receipt]);

  useEffect(() => {
    if (!wholeBoat || !datesValid || receipt) return;
    const controller = new AbortController();
    fetchRentalAvailability(offer.id, startDate, endDate, controller.signal).then(result => {
      if (!controller.signal.aborted) setAvailability({
        window: rentalWindow, open: result.available,
        message: result.available ? "Selected dates are available." : result.reason || "Selected dates are unavailable.",
      });
    }).catch(() => {
      if (!controller.signal.aborted) setAvailability({
        window: rentalWindow, open: false, message: "Could not check rental dates.", failed: true,
      });
    });
    return () => controller.abort();
  }, [availabilityRetry, datesValid, endDate, offer.id, receipt, rentalWindow, startDate, wholeBoat]);

  async function perform(signature: string, operation: (key: string) => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError("");
    if (attempt.current?.signature !== signature) attempt.current = { signature, key: newBookingKey() };
    try {
      await operation(attempt.current.key);
      attempt.current = null;
    } catch (reason) {
      if (reason instanceof ApiError && reason.status < 500) attempt.current = null;
      if (wholeBoat && !receipt && reason instanceof ApiError && reason.status === 409) {
        setAvailability(undefined);
        retryAvailability(retry => retry + 1);
      }
      setError(reason instanceof Error ? reason.message : "The simulation could not complete.");
    } finally {
      setBusy(false);
    }
  }

  function book(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!priceValid || !currentQuote || !canBook || !guest.trim()) return;
    const payload = {
      offer_id: offer.id, guest_name: guest.trim(), simulation: true,
      expected_total_amount_cents: currentQuote.total_amount_cents,
      ...(wholeBoat ? { start_date: startDate, end_date: endDate } : { seats_requested: quantity }),
    };
    void perform(JSON.stringify(payload), async key => {
      const result = await submitBooking(payload, key, token ?? undefined).catch((reason: unknown) => {
        if (reason instanceof ApiError && reason.status === 409) retryQuote(n => n + 1);
        throw reason;
      });
      setReceipt(result);
      setView(result);
    });
  }

  function advance(event: EscrowEvent) {
    if (!receipt || !view) return;
    void perform(event, async key => {
      const escrow = await progressEscrow(view.escrow.id, event, key, receipt.booking_token);
      // Update the timeline even if loading the supplemental booking details fails.
      setView({ ...view, escrow });
      setView(await readBooking(view.booking.id, receipt.booking_token));
    });
  }

  function refresh() {
    if (!receipt) return;
    void perform("refresh", async () => {
      setView(await readBooking(receipt.booking.id, receipt.booking_token));
    });
  }

  function invoice() {
    if (!receipt || !view) return;
    void perform("invoice", async key => {
      const result = await issueBookingInvoice(view.booking.id, key, receipt.booking_token);
      setView({ ...view, invoice: result });
    });
  }

  const status = view?.escrow.status;
  const captureEvent = view?.escrow.capture_trigger === "leg_arrival" ? "arrival" : "departure";
  const canRelease = status === "payout_pending" || (status === "disputed" && view?.escrow.payout_pending_at);
  const closed = status === "paid_out" || status === "voided" || status === "refunded";

  return (
    <section className="checkout-panel" aria-label="Booking simulation">
      <h3>Simulate a booking</h3>
      <p className="simulation-banner"><strong>Demonstration simulation — no real payment or card charge occurs</strong></p>
      {error && <p className="error" role="alert">{error}</p>}
      {view && receipt ? (
        <>
          <p>Booking reference <strong>{view.booking.id}</strong></p>
          {view.booking.status === "pending" && <p role="status">Awaiting confirmation from the offer manager.</p>}
          <p>Authorized booking total: <strong>{formatCents(receipt.pricing.total_amount_cents, offer.currency)}</strong></p>
          {Boolean(view.escrow.deposit_amount_cents) && <p>
            {view.escrow.deposit_released_at ? "Simulated deposit released" : "Separate simulated deposit hold"}:{" "}
            {formatCents(view.escrow.deposit_amount_cents, offer.currency)}
          </p>}
          <EscrowTimeline escrow={view.escrow} />
          <div className="actions">
            {view.booking.simulation && <>
              {status === "authorized" && <button disabled={busy} onClick={() => advance(captureEvent)}>Schedule capture</button>}
              {status === "capture_scheduled" && <button disabled={busy} onClick={() => advance(captureEvent)}>Simulate capture</button>}
              {status === "captured" && <button disabled={busy} onClick={() => advance("arrival")}>Simulate arrival</button>}
              {canRelease && <button disabled={busy} onClick={() => advance("release")}>Simulate payout</button>}
              {(status === "captured" || status === "payout_pending") &&
                <button className="secondary" disabled={busy} onClick={() => advance("dispute")}>Simulate dispute</button>}
            </>}
            {!closed && !view.cash_box?.settled_at &&
              <button className="secondary" disabled={busy} onClick={() => advance("cancel")}>Cancel simulation</button>}
            <button className="secondary" disabled={busy} onClick={refresh}>Refresh booking</button>
          </div>
          <BookingBreakdown view={view} currency={offer.currency} />
          {view.invoice && !view.invoice.number && status === "paid_out" &&
            <button type="button" disabled={busy} onClick={invoice}>Generate simulated VAT invoice</button>}
          {token ? <BookingTrustPanel token={token} bookingId={view.booking.id} title={offer.title}
            onMessage={onMessage} onWeather={refresh} dataVersion={`${view.booking.status}:${status}`} /> :
            <>
              {offer.legal_mode === "commercial_charter" &&
                <GuestContractPreview bookingId={view.booking.id} bookingToken={receipt.booking_token} />}
              <p className="meta">Sign in before booking to use messages, condition reports, reviews, and contract signatures.</p>
            </>}
        </>
      ) : hasInventory ? (
        <form className="checkout-form" onSubmit={book}>
          <label>Guest name<input value={guest} onChange={event => setGuest(event.target.value)} maxLength={256} required autoComplete="name" /></label>
          {wholeBoat ? (
            <div className="checkout-dates">
              <label>Start date<input type="date" value={startDate} onChange={event => setStartDate(event.target.value)} required /></label>
              <label>End date<input type="date" value={endDate} min={startDate || undefined} onChange={event => setEndDate(event.target.value)} required /></label>
            </div>
          ) : <label>Seats<input type="number" min="1" max={leg?.berths_left ?? undefined}
            step="1" value={seats} onChange={event => setSeats(event.target.value)} required /></label>}
          {wholeBoat && startDate && endDate && !datesValid && <p className="error">End date must follow start date.</p>}
          {wholeBoat && datesValid && <p role="status">{currentAvailability?.message || "Checking rental dates…"}</p>}
          {currentAvailability?.failed && <button className="secondary" type="button"
            onClick={() => { setAvailability(undefined); retryAvailability(retry => retry + 1); }}>Retry rental dates</button>}
          {unitPrice < offer.base_amount_cents && <p className="meta">The daily cost cap reduces the amount authorized at checkout.</p>}
          {currentQuote && canQuote && <PriceBreakdown price={currentQuote} offer={quotedOffer} onRetry={() => retryQuote(n => n + 1)} />}
          {quoteError && <div>
            <p className="error" role="alert">{quoteError}</p>
            <button className="secondary" type="button" onClick={() => retryQuote(n => n + 1)}>Retry price preview</button>
          </div>}
          {canQuote && !currentQuote && !quoteError && <p role="status">Loading checkout price…</p>}
          <button type="submit" disabled={busy || !priceValid || !canBook || !guest.trim()}>Submit simulated booking</button>
        </form>
      ) : <p role="status">There are no bookable berths for this offer.</p>}
    </section>
  );
}
