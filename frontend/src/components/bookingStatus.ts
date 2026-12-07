import type { I18n, MessageKey } from "../i18n/core";

const known = ["pending", "confirmed", "cancelled", "completed", "voided", "refunded"];

// Booking statuses are API enums; unknown values are shown exactly as returned.
export function bookingStatusLabel(t: I18n["t"], status: string) {
  return known.includes(status) ? t(`bookingStatus.${status}` as MessageKey) : status;
}
