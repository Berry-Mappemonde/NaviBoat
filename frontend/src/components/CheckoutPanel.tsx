import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  ApiError, fetchPricingCents, fetchRentalAvailability, issueBookingInvoice, newBookingKey, progressEscrow,
  readBooking, submitBooking,
  type BookingReceipt, type BookingView, type EscrowEvent, type EscrowStatus,
  type Offer, type PriceBreakdown as Price, type VoyageLeg,
} from "../api";
import { isMoneyAmount, validPreview } from "../format";
import { addGuestBooking } from "../guestBookings";
import { useI18n, type MessageKey } from "../i18n/core";
import { BookingTrustPanel, GuestContractPreview } from "./BookingTrustPanel";
import { ConfirmDialog, type ConfirmRequest } from "./ConfirmAction";
import type { MessagingTarget } from "./MessagingDrawer";
import { PriceBreakdown } from "./PriceBreakdown";

const milestones = ["authorized", "capture_scheduled", "captured", "payout_pending", "paid_out"] as const;

const escrowLabelKey = (status: EscrowStatus): MessageKey => `escrow.${status}`;

function EscrowTimeline({ escrow }: { escrow: BookingView["escrow"] }) {
  const { t } = useI18n();
  const reached = [true, escrow.capture_scheduled_at, escrow.captured_at, escrow.payout_pending_at, escrow.released_at];
  const status = escrow.status;
  const exceptional = status === "voided" || status === "refunded" || status === "disputed";
  return (
    <section aria-label={t("escrow.region")}>
      <h4>{t("escrow.region")}</h4>
      <p role="status" data-testid="escrow-status">{t("escrow.current")} <strong>{t(escrowLabelKey(status))}</strong></p>
      <ol className="escrow-timeline">
        {milestones.map((step, index) => (!exceptional || reached[index]) && (
          <li key={step} data-reached={Boolean(reached[index])} aria-current={status === step ? "step" : undefined}>
            {t(escrowLabelKey(step))}
          </li>
        ))}
        {exceptional && <li aria-current="step">{t(escrowLabelKey(status))}</li>}
      </ol>
    </section>
  );
}

function BookingBreakdown({ view, offer }: { view: BookingView; offer: Offer }) {
  const { t, money: format } = useI18n();
  const { cash_box: cash, invoice } = view;
  const money = (cents: number | null) => format(cents, offer.currency);
  if (cash && offer.legal_mode === "co_navigation") {
    return (
      <section aria-label={t("cash.region")}>
        <h4>{t("cash.region")}</h4>
        <dl className="facts">
          <dt>{t("cash.dailyCap")}</dt><dd>{money(cash.daily_cap_per_person_cents)}</dd>
          <dt>{t("cash.days")}</dt><dd>{cash.days}</dd>
          <dt>{t("cash.expenses")}</dt><dd>{money(cash.actual_cost_cents)}</dd>
          {cash.settled_at && <>
            <dt>{t("cash.people")}</dt><dd>{cash.people}</dd>
            <dt>{t("cash.dailyShare")}</dt><dd>{money(cash.actual_daily_share_per_person_cents)}</dd>
            <dt>{t("cash.skipperShare")}</dt><dd>{money(cash.skipper_equal_share_cents)}</dd>
            {cash.skipper_contribution_cents !== cash.skipper_equal_share_cents &&
              <><dt>{t("cash.skipperContribution")}</dt><dd>{money(cash.skipper_contribution_cents)}</dd></>}
            <dt>{t("cash.refund")}</dt><dd>{money(cash.guest_refund_cents)}</dd>
          </>}
        </dl>
        {cash.items.length > 0 && <ul>
          {cash.items.map(item => <li key={item.id}>{item.description} · {money(item.amount_cents)}</li>)}
        </ul>}
        {!cash.settled_at && <p className="meta">{t("cash.pending")}</p>}
      </section>
    );
  }
  if (invoice && offer.legal_mode === "commercial_charter") {
    return (
      <section aria-label={t("invoice.region")}>
        <h4>{t("invoice.region")}</h4>
        <p>{invoice.number ? t("invoice.number", { number: invoice.number }) : t("invoice.estimate")}</p>
        <dl className="facts">
          <dt>{t("invoice.contract")}</dt><dd>{view.booking.contract_reference}</dd>
          <dt>{t("invoice.net")}</dt><dd>{money(invoice.net_amount_cents)}</dd>
          <dt>{t("invoice.vat", { rate: invoice.vat_rate_bps / 100 })}</dt><dd>{money(invoice.vat_amount_cents)}</dd>
          <dt>{t("invoice.gross")}</dt><dd>{money(invoice.gross_amount_cents)}</dd>
        </dl>
      </section>
    );
  }
  return null;
}

type Failure = { reason: unknown; conflict?: boolean };

export function CheckoutPanel({ offer, leg, token, onMessage }: {
  offer: Offer;
  leg?: VoyageLeg;
  token: string | null;
  onMessage: (target: MessagingTarget) => void;
}) {
  const { t, money, error: describe } = useI18n();
  const wholeBoat = offer.offer_type === "bareboat" || offer.offer_type === "skippered_charter";
  const commercial = offer.legal_mode === "commercial_charter";
  const [seats, setSeats] = useState("1");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [guest, setGuest] = useState("");
  const [quote, setQuote] = useState<Price | null>(null);
  const [quoteError, setQuoteError] = useState<unknown>(null);
  const [quoteRetry, retryQuote] = useState(0);
  const [availability, setAvailability] = useState<{ window: string; open: boolean; reason?: string; failed?: boolean }>();
  const [availabilityRetry, retryAvailability] = useState(0);
  const [receipt, setReceipt] = useState<BookingReceipt | null>(null);
  const [view, setView] = useState<BookingView | null>(null);
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);
  const [failure, setFailure] = useState<Failure | null>(null);
  const [confirming, setConfirming] = useState<ConfirmRequest | null>(null);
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
    setQuoteError(null);
    fetchPricingCents(base, controller.signal).then(setQuote).catch((reason: unknown) => {
      if (!controller.signal.aborted) setQuoteError(reason ?? new Error());
    });
    return () => controller.abort();
  }, [base, canQuote, quoteRetry, receipt]);

  useEffect(() => {
    if (!wholeBoat || !datesValid || receipt) return;
    const controller = new AbortController();
    fetchRentalAvailability(offer.id, startDate, endDate, controller.signal).then(result => {
      if (!controller.signal.aborted) setAvailability({
        window: rentalWindow, open: result.available, reason: result.reason || undefined,
      });
    }).catch(() => {
      if (!controller.signal.aborted) setAvailability({ window: rentalWindow, open: false, failed: true });
    });
    return () => controller.abort();
  }, [availabilityRetry, datesValid, endDate, offer.id, receipt, rentalWindow, startDate, wholeBoat]);

  async function perform(signature: string, operation: (key: string) => Promise<void>) {
    if (busy || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setFailure(null);
    if (attempt.current?.signature !== signature) attempt.current = { signature, key: newBookingKey() };
    try {
      await operation(attempt.current.key);
      attempt.current = null;
    } catch (reason) {
      if (reason instanceof ApiError && reason.status < 500) attempt.current = null;
      const conflict = !receipt && reason instanceof ApiError && reason.status === 409;
      if (wholeBoat && conflict) {
        setAvailability(undefined);
        retryAvailability(retry => retry + 1);
      }
      setFailure({ reason, conflict });
    } finally {
      inFlight.current = false;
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
    const window = { start: startDate, end: endDate };
    const details: NonNullable<ConfirmRequest["details"]> = [
      ["confirm.guest", () => payload.guest_name],
      wholeBoat
        ? ["confirm.dates", i18n => i18n.t("confirm.datesValue", { start: i18n.date(window.start), end: i18n.date(window.end) })]
        : ["confirm.seats", i18n => i18n.count(quantity)],
    ];
    const deposit = offer.deposit_amount_cents;
    if (commercial && isMoneyAmount(deposit) && deposit > 0) {
      details.push(["confirm.deposit", i18n => i18n.money(deposit, offer.currency)]);
    }
    setConfirming({
      action: "action.book", offerTitle: offer.title, mode: offer.legal_mode,
      amount: { label: "confirm.total", cents: currentQuote.total_amount_cents, currency: currentQuote.currency },
      details,
      onConfirm: () => void perform(JSON.stringify(payload), async key => {
        const result = await submitBooking(payload, key, token ?? undefined).catch((reason: unknown) => {
          if (reason instanceof ApiError && reason.status === 409) retryQuote(n => n + 1);
          throw reason;
        });
        if (!token) addGuestBooking({
          booking_id: result.booking.id, booking_token: result.booking_token,
          offer_id: offer.id, created_at: new Date().toISOString(),
        });
        setReceipt(result);
        setView(result);
      }),
    });
  }

  function ask(action: MessageKey, run: () => void) {
    if (!receipt) return;
    setConfirming({
      action, offerTitle: offer.title, mode: offer.legal_mode,
      amount: { label: "confirm.authorized", cents: receipt.pricing.total_amount_cents, currency: offer.currency },
      details: view ? [["confirm.reference", () => view.booking.id]] : undefined,
      onConfirm: run,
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
    if (!receipt || !view || !commercial) return;
    void perform("invoice", async key => {
      const result = await issueBookingInvoice(view.booking.id, key, receipt.booking_token);
      setView({ ...view, invoice: result });
    });
  }

  const status = view?.escrow.status;
  const captureEvent = view?.escrow.capture_trigger === "leg_arrival" ? "arrival" : "departure";
  const canRelease = status === "payout_pending" || (status === "disputed" && view?.escrow.payout_pending_at);
  const closed = status === "paid_out" || status === "voided" || status === "refunded";
  const step = (action: MessageKey, event: EscrowEvent, secondary = false) => (
    <button type="button" className={secondary ? "secondary" : undefined} disabled={busy}
      data-testid={`escrow-${action.slice(7)}-button`} onClick={() => ask(action, () => advance(event))}>{t(action)}</button>
  );
  const failureText = failure && (failure.conflict && failure.reason instanceof ApiError
    ? [t("checkout.conflict"), failure.reason.detail].filter(Boolean).join(" ")
    : describe(failure.reason));

  return (
    <section className="checkout-panel" aria-label={t("checkout.region")} data-testid="checkout-panel">
      <h3>{t("checkout.heading")}</h3>
      <p className="simulation-banner" data-testid="checkout-simulation-banner"><strong>{t("checkout.banner")}</strong></p>
      {failureText && <p className="error" role="alert" data-testid="checkout-error">{failureText}</p>}
      {view && receipt ? (
        <>
          <p>{t("checkout.reference")} <strong data-testid="checkout-booking-reference">{view.booking.id}</strong></p>
          {!token && <p className="meta">{t("checkout.savedInTab")}</p>}
          {view.booking.status === "pending" && <p role="status">{t("checkout.pending")}</p>}
          <p>{t("checkout.authorizedTotal")} <strong>{money(receipt.pricing.total_amount_cents, offer.currency)}</strong></p>
          {commercial && Boolean(view.escrow.deposit_amount_cents) && <p data-testid="checkout-deposit">
            {t(view.escrow.deposit_released_at ? "checkout.depositReleased" : "checkout.depositHold",
              { amount: money(view.escrow.deposit_amount_cents, offer.currency) })}
          </p>}
          <EscrowTimeline escrow={view.escrow} />
          <div className="actions">
            {view.booking.simulation && <>
              {status === "authorized" && step("action.scheduleCapture", captureEvent)}
              {status === "capture_scheduled" && step("action.capture", captureEvent)}
              {status === "captured" && step("action.arrival", "arrival")}
              {canRelease && step("action.payout", "release")}
              {(status === "captured" || status === "payout_pending") && step("action.dispute", "dispute", true)}
            </>}
            {!closed && !view.cash_box?.settled_at && step("action.cancel", "cancel", true)}
            <button type="button" className="secondary" disabled={busy} onClick={refresh}>{t("checkout.refresh")}</button>
          </div>
          <BookingBreakdown view={view} offer={offer} />
          {commercial && view.invoice && !view.invoice.number && status === "paid_out" &&
            <button type="button" disabled={busy} data-testid="escrow-invoice-button"
              onClick={() => ask("action.invoice", invoice)}>{t("action.invoice")}</button>}
          {token ? <BookingTrustPanel token={token} bookingId={view.booking.id} title={offer.title}
            onMessage={onMessage} onWeather={refresh} dataVersion={`${view.booking.status}:${status}`} /> :
            <>
              {commercial && <GuestContractPreview bookingId={view.booking.id} bookingToken={receipt.booking_token} />}
              <p className="meta">{t(commercial ? "checkout.signInHint" : "checkout.signInHintModeA")}</p>
            </>}
        </>
      ) : hasInventory ? (
        <form className="checkout-form" onSubmit={book}>
          <label>{t("checkout.guestName")}<input value={guest} onChange={event => setGuest(event.target.value)} maxLength={256}
            required autoComplete="name" data-testid="checkout-guest-name" /></label>
          {wholeBoat ? (
            <div className="checkout-dates">
              <label>{t("checkout.startDate")}<input type="date" value={startDate} data-testid="checkout-start-date"
                onChange={event => setStartDate(event.target.value)} required /></label>
              <label>{t("checkout.endDate")}<input type="date" value={endDate} min={startDate || undefined} data-testid="checkout-end-date"
                onChange={event => setEndDate(event.target.value)} required /></label>
            </div>
          ) : <label>{t("checkout.seats")}<input type="number" min="1" max={leg?.berths_left ?? undefined} data-testid="checkout-seats"
            step="1" value={seats} onChange={event => setSeats(event.target.value)} required /></label>}
          {wholeBoat && startDate && endDate && !datesValid && <p className="error">{t("checkout.dateOrder")}</p>}
          {wholeBoat && datesValid && <p role="status" data-testid="checkout-availability">{!currentAvailability
            ? t("checkout.checkingDates")
            : currentAvailability.failed ? t("checkout.datesCheckFailed")
              : currentAvailability.open ? t("checkout.datesAvailable")
                : currentAvailability.reason || t("checkout.datesUnavailable")}</p>}
          {currentAvailability?.failed && <button className="secondary" type="button"
            onClick={() => { setAvailability(undefined); retryAvailability(retry => retry + 1); }}>{t("checkout.retryDates")}</button>}
          {unitPrice < offer.base_amount_cents && <p className="meta">{t("checkout.capNote")}</p>}
          {currentQuote && canQuote && <PriceBreakdown price={currentQuote} offer={quotedOffer} onRetry={() => retryQuote(n => n + 1)} />}
          {quoteError !== null && <div>
            <p className="error" role="alert" data-testid="checkout-quote-error">{describe(quoteError)}</p>
            <button className="secondary" type="button" data-testid="checkout-quote-retry"
              onClick={() => retryQuote(n => n + 1)}>{t("price.retry")}</button>
          </div>}
          {canQuote && !currentQuote && quoteError === null && <p role="status">{t("checkout.loadingPrice")}</p>}
          <button type="submit" data-testid="checkout-submit"
            disabled={busy || !priceValid || !canBook || !guest.trim()}>{t("checkout.submit")}</button>
        </form>
      ) : <p role="status">{t("checkout.noBerths")}</p>}
      {confirming && <ConfirmDialog request={confirming} onDismiss={() => setConfirming(null)} />}
    </section>
  );
}
