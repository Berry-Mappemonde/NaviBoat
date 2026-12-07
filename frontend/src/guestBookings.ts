import { useSyncExternalStore } from "react";

// Guest booking capabilities for this tab only: sessionStorage, never the URL, localStorage or logs.
export interface GuestBookingEntry {
  booking_id: string;
  booking_token: string;
  offer_id: string;
  created_at: string;
}

export const guestBookingsKey = "naviboat.guestBookings.v1";
const listeners = new Set<() => void>();
const empty: GuestBookingEntry[] = [];
let snapshot: { raw: string | null; entries: GuestBookingEntry[] } = { raw: null, entries: empty };

function valid(entry: unknown): entry is GuestBookingEntry {
  if (!entry || typeof entry !== "object") return false;
  const record = entry as Record<string, unknown>;
  return ["booking_id", "booking_token", "offer_id", "created_at"].every(key =>
    typeof record[key] === "string" && record[key] !== "");
}

function rawValue() {
  try {
    return sessionStorage.getItem(guestBookingsKey);
  } catch {
    return null;
  }
}

export function listGuestBookings(): GuestBookingEntry[] {
  const raw = rawValue();
  if (raw === snapshot.raw) return snapshot.entries;
  let entries = empty;
  try {
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    if (Array.isArray(parsed)) entries = parsed.filter(valid);
  } catch {
    entries = empty;
  }
  snapshot = { raw, entries };
  return entries;
}

function write(entries: GuestBookingEntry[]) {
  try {
    sessionStorage.setItem(guestBookingsKey, JSON.stringify(entries));
  } catch {
    return;
  }
  for (const listener of listeners) listener();
}

export function addGuestBooking(entry: GuestBookingEntry) {
  write([entry, ...listGuestBookings().filter(item => item.booking_id !== entry.booking_id)]);
}

export function removeGuestBooking(bookingId: string) {
  write(listGuestBookings().filter(item => item.booking_id !== bookingId));
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useGuestBookings() {
  return useSyncExternalStore(subscribe, listGuestBookings);
}
