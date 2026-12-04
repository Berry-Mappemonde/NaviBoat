import { useCallback, useState } from "react";
import { confirmParticipantBooking, listParticipantBookings, newBookingKey } from "../api";
import { messageFor, useWorkspaceData } from "../workspace";
import { BookingTrustPanel } from "./BookingTrustPanel";
import { LegalModeBadge } from "./LegalModeBadge";
import type { MessagingTarget } from "./MessagingDrawer";

export function ParticipantBookings({ token, onMessage }: {
  token: string;
  onMessage: (target: MessagingTarget) => void;
}) {
  const load = useCallback((signal: AbortSignal) => listParticipantBookings(token, signal), [token]);
  const bookings = useWorkspaceData(load);
  const [selected, setSelected] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const booking = bookings.data?.find(item => item.id === selected);

  async function confirm(id: string) {
    setBusy(true);
    setError("");
    try {
      await confirmParticipantBooking(token, id, newBookingKey());
      bookings.reload();
    } catch (reason) {
      setError(messageFor(reason));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="work-panel" aria-label="Your bookings">
      <h3>Your bookings</h3>
      {bookings.loading && <p role="status">Loading bookings…</p>}
      {bookings.error && <><p className="error" role="alert">{bookings.error}</p>
        <button type="button" className="secondary" onClick={bookings.reload}>Retry bookings</button></>}
      {bookings.data?.length === 0 && <p>Bookings made with your account and requests for your offers appear here.</p>}
      {Boolean(bookings.data?.length) && <ul className="p7-inbox">{bookings.data?.map(item =>
        <li key={item.id}><button type="button" className="secondary" aria-pressed={selected === item.id}
          disabled={busy} onClick={() => { setError(""); setSelected(item.id); }}>
          {item.offer_title} · {item.status} · {item.role === "guest" ? "Guest" : "Host"}
          <span>{item.id}</span>
        </button></li>)}</ul>}
      {booking && <div className="p7-card">
        <h4>{booking.offer_title} <LegalModeBadge mode={booking.legal_mode} /></h4>
        <p>Booking status · {booking.status}</p>
        {error && <p className="error" role="alert">{error}</p>}
        {booking.role === "skipper_owner" && booking.status === "pending" &&
          <button type="button" disabled={busy} onClick={() => void confirm(booking.id)}>Confirm booking</button>}
        <BookingTrustPanel key={booking.id} token={token} bookingId={booking.id} title={booking.offer_title}
          onMessage={onMessage} onWeather={bookings.reload} dataVersion={booking.status} />
      </div>}
    </section>
  );
}
