import { useEffect, useRef, useState } from "react";
import {
  ApiError, fetchOffer, newBookingKey, progressEscrow, readBooking, type BookingView, type Offer,
} from "../api";
import { removeGuestBooking, useGuestBookings, type GuestBookingEntry } from "../guestBookings";
import { useI18n } from "../i18n/core";
import { bookingStatusLabel } from "./bookingStatus";
import { ConfirmDialog, type ConfirmRequest } from "./ConfirmAction";
import { Dialog } from "./Dialog";
import { LegalModeBadge } from "./LegalModeBadge";

type Loaded = { view?: BookingView; offer?: Offer; gone?: boolean; error?: unknown };

function GuestBookingItem({ entry, onChange }: { entry: GuestBookingEntry; onChange: () => void }) {
  const { t, money, dateTime, error: describe } = useI18n();
  const [revision, setRevision] = useState(0);
  const [loaded, setLoaded] = useState<Loaded>({});
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<unknown>(null);
  const [confirming, setConfirming] = useState<ConfirmRequest | null>(null);
  const cancelKey = useRef<string | null>(null);
  const inFlight = useRef(false);

  useEffect(() => {
    let active = true;
    Promise.all([
      readBooking(entry.booking_id, entry.booking_token),
      fetchOffer(entry.offer_id).catch(() => undefined),
    ]).then(([view, offer]) => {
      if (active) setLoaded({ view, offer });
    }, (reason: unknown) => {
      if (active) setLoaded(reason instanceof ApiError && reason.status === 404 ? { gone: true } : { error: reason });
    });
    return () => { active = false; };
  }, [entry, revision]);

  const { view, offer } = loaded;
  const escrow = view?.escrow.status;
  const closed = escrow === "paid_out" || escrow === "voided" || escrow === "refunded";
  const cancellable = view && !closed && !view.cash_box?.settled_at;

  async function cancel() {
    if (!view || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setFailure(null);
    cancelKey.current ??= newBookingKey();
    try {
      await progressEscrow(view.escrow.id, "cancel", cancelKey.current, entry.booking_token);
      cancelKey.current = null;
      setRevision(value => value + 1);
      onChange();
    } catch (reason) {
      if (reason instanceof ApiError && reason.status < 500) cancelKey.current = null;
      setFailure(reason);
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  function askCancel() {
    if (!view || !offer) return;
    setConfirming({
      action: "action.cancelBooking", offerTitle: offer.title, mode: offer.legal_mode,
      amount: view.escrow.authorized_amount_cents === undefined ? undefined
        : { label: "confirm.authorized", cents: view.escrow.authorized_amount_cents, currency: offer.currency },
      details: [["confirm.reference", () => entry.booking_id]],
      onConfirm: () => void cancel(),
    });
  }

  return (
    <li className="tab-booking" data-testid={`tab-booking-${entry.booking_id}`}>
      <div className="tab-booking-heading">
        <strong>{offer?.title ?? entry.offer_id}</strong>
        {offer && <LegalModeBadge mode={offer.legal_mode} />}
      </div>
      <p className="meta tab-booking-ref">{entry.booking_id}</p>
      {!view && !loaded.gone && loaded.error === undefined && <p role="status">{t("tab.loading")}</p>}
      {loaded.gone && <p className="error" role="alert" data-testid="tab-booking-gone">{t("tab.gone")}</p>}
      {loaded.error !== undefined && <p className="error" role="alert">{describe(loaded.error)}</p>}
      {view && <dl className="facts">
        <dt>{t("tab.status")}</dt>
        <dd data-testid="tab-booking-status">{bookingStatusLabel(t, view.booking.status)}</dd>
        <dt>{t("tab.escrowStatus")}</dt><dd data-testid="tab-booking-escrow">{t(`escrow.${view.escrow.status}`)}</dd>
        {offer && view.escrow.authorized_amount_cents !== undefined && <>
          <dt>{t("tab.total")}</dt>
          <dd data-testid="tab-booking-total">{money(view.escrow.authorized_amount_cents, offer.currency)}</dd>
        </>}
        <dt>{t("tab.created")}</dt><dd>{dateTime(entry.created_at)}</dd>
      </dl>}
      {failure !== null && <p className="error" role="alert">{describe(failure)}</p>}
      <div className="actions">
        {cancellable && offer && <button type="button" className="secondary" disabled={busy}
          data-testid="tab-booking-cancel" onClick={askCancel}>{t("tab.cancel")}</button>}
        {!loaded.gone && (view || loaded.error !== undefined) &&
          <button type="button" className="secondary" disabled={busy} data-testid="tab-booking-refresh"
            onClick={() => setRevision(value => value + 1)}>{t("tab.refresh")}</button>}
        {loaded.gone && <button type="button" className="secondary" data-testid="tab-booking-remove"
          onClick={() => removeGuestBooking(entry.booking_id)}>{t("tab.remove")}</button>}
      </div>
      {confirming && <ConfirmDialog request={confirming} onDismiss={() => setConfirming(null)} />}
    </li>
  );
}

export function GuestBookingsDrawer({ onDismiss, onChange = () => {} }: { onDismiss: () => void; onChange?: () => void }) {
  const { t } = useI18n();
  const entries = useGuestBookings();
  return (
    <Dialog title={t("tab.title")} onDismiss={onDismiss} drawer>
      <section className="tab-bookings" aria-label={t("tab.title")} data-testid="tab-bookings-panel">
        <p className="meta">{t("tab.subtitle")}</p>
        {entries.length === 0
          ? <p role="status" data-testid="tab-bookings-empty">{t("tab.empty")}</p>
          : <ul className="tab-booking-list">{entries.map(entry => <GuestBookingItem key={entry.booking_id} entry={entry} onChange={onChange} />)}</ul>}
      </section>
    </Dialog>
  );
}
