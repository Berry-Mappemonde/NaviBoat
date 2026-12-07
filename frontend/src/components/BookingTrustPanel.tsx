import { phrase } from "../i18n/phrases";
import { useConfirm } from "./useConfirm";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  fetchBookingTrust, fetchCheckPhoto, postBookingReview, postCheckEvent,
  readCharterContract, recordWeatherClause, signCharterContract,
  type BookingTrust, type CharterContract, type Checklist, type CheckPhase, type CheckPhoto, type WeatherType,
} from "../api";
import { useI18n } from "../i18n/core";
import { messageFor, useWorkspaceData } from "../workspace";
import { Dialog } from "./Dialog";
import type { MessagingTarget } from "./MessagingDrawer";

const checklistItems = {
  hull_and_deck: phrase("Hull and deck"),
  safety_equipment: phrase("Safety equipment"),
  cabin_and_gear: phrase("Cabin and gear"),
} satisfies Record<keyof Checklist, string>;
const checklistKeys = Object.keys(checklistItems) as (keyof Checklist)[];
const phaseLabels = { check_in: phrase("Check-in"), check_out: phrase("Check-out") } satisfies Record<CheckPhase, string>;
const weatherLabels = {
  bms: phrase("BMS (marine weather bulletin)"), named_storm: phrase("Named storm"), government_warning: phrase("Government warning"),
} satisfies Record<WeatherType, string>;

function encodePhoto(file: File): Promise<CheckPhoto> {
  if (file.size > 1024 * 1024 || !["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
    return Promise.reject(new Error("Use JPEG, PNG, or WebP photos up to 1 MiB each."));
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("The photo could not be read."));
    reader.onload = () => resolve({ media_type: file.type, content_base64: String(reader.result).split(",")[1] });
    reader.readAsDataURL(file);
  });
}

function ConditionPhoto({ token, bookingId, photoId, index }: {
  token: string;
  bookingId: string;
  photoId: string;
  index: number;
}) {
  const { t } = useI18n();
  const [opened, setOpened] = useState(false);
  const [src, setSrc] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    if (!opened) return;
    let url = "";
    let cancelled = false;
    void fetchCheckPhoto(token, bookingId, photoId).then(blob => {
      if (cancelled) return;
      url = URL.createObjectURL(blob);
      setSrc(url);
    }, reason => { if (!cancelled) setError(messageFor(reason)); });
    return () => {
      cancelled = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, [opened, token, bookingId, photoId]);

  const n = index + 1;
  return <li>
    <button type="button" className="secondary" aria-expanded={opened} onClick={() => {
      setOpened(!opened);
      setSrc("");
      setError("");
    }}>{t(opened ? "Hide condition photo {n}" : "View condition photo {n}", { n })}</button>
    {opened && (error ? <p role="alert" className="error">{error}</p>
      : src ? <img className="p7-condition-photo" src={src} alt={t("Condition photo {n}", { n })} />
      : <p role="status">{t("Loading photo…")}</p>)}
  </li>;
}

function ConditionAndReviews({ token, id, trust, onChange }: {
  token: string;
  id: string;
  trust: BookingTrust;
  onChange: () => void;
}) {
  const { t, dateTime: localTime } = useI18n();
  const { ask, dialog } = useConfirm();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState("");
  const phase = trust.check_in_available ? "check_in" : trust.check_out_available ? "check_out" : null;

  async function save(operation: () => Promise<unknown>, confirmation: string) {
    if (busy) return;
    setBusy(true);
    setError("");
    setResult("");
    try {
      await operation();
      setResult(confirmation);
      onChange();
    } catch (reason) {
      setError(messageFor(reason));
    } finally {
      setBusy(false);
    }
  }

  function recordCondition(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!phase) return;
    const form = new FormData(event.currentTarget);
    const action = phase === "check_in" ? "Record check-in" : "Record check-out";
    ask({ action, simulation: false, onConfirm: () => void save(async () => {
      const photos = form.getAll("photos").filter((value): value is File => value instanceof File && value.size > 0);
      if (photos.length < 1 || photos.length > 3) throw new Error("Select one to three condition photos.");
      const checklist = {
        hull_and_deck: form.get("hull_and_deck") === "on",
        safety_equipment: form.get("safety_equipment") === "on",
        cabin_and_gear: form.get("cabin_and_gear") === "on",
      };
      await postCheckEvent(token, id, phase, checklist, await Promise.all(photos.map(encodePhoto)),
        String(form.get("notes")));
    }, t(phase === "check_in" ? "Check-in recorded." : "Check-out recorded.")) });
  }

  function review(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    ask({ action: "Submit review", target: `${form.get("rating")} / 5`, simulation: false,
      onConfirm: () => void save(() => postBookingReview(token, id, Number(form.get("rating")), String(form.get("comment"))),
        t("Review saved.")) });
  }

  return (
    <>
      {error && <p role="alert" className="error">{error}</p>}
      {result && <p role="status">{result}</p>}
      <h3>{t("Vessel condition")}</h3>
      {Boolean(trust.check_events.length) && (
        <ul className="p7-records">{trust.check_events.map(record => <li key={record.id}>
          <details>
            <summary>{t(phaseLabels[record.phase])} · {record.recorded_by === trust.actor_user_id ? t("You") : t("Other participant")}</summary>
            <p className="meta">{localTime(record.recorded_at)}</p>
            <ul>{checklistKeys.map(key => <li key={key}>
              {t(checklistItems[key])} · {record.checklist_json[key] ? t("Checked") : t("Not checked")}
            </li>)}</ul>
            {record.notes && <p className="p7-wrap">{record.notes}</p>}
            {Boolean(record.photo_ids.length) && <ul className="p7-records">{record.photo_ids.map((photo, index) =>
              <ConditionPhoto key={photo} token={token} bookingId={id} photoId={photo} index={index} />)}</ul>}
            {record.photo_refs_json.filter(ref => !record.photo_ids.some(photo => ref === `photo:${photo}`))
              .map((ref, index) => <p className="p7-wrap" key={index}>{t("Evidence reference · {ref}", { ref })}</p>)}
          </details>
        </li>)}</ul>
      )}
      {phase ? <form className="work-form" key={phase} onSubmit={recordCondition}>
        <fieldset className="p7-checklist" disabled={busy}>
          <legend>{t(phase === "check_in" ? "Check-in checklist" : "Check-out checklist")}</legend>
          <p className="meta">{t("Mark each item you inspected. Note any damage or missing equipment.")}</p>
          {checklistKeys.map(key => <label key={key}><input type="checkbox" name={key} />{t(checklistItems[key])}</label>)}
        </fieldset>
        <label>{t("Condition photos")}<input name="photos" type="file" accept="image/jpeg,image/png,image/webp" multiple required /></label>
        <p className="meta">{t("Add 1–3 JPEG, PNG, or WebP photos, up to 1 MiB each.")}</p>
        <label>{t("Condition notes")}<textarea name="notes" maxLength={2000} /></label>
        <button type="submit" disabled={busy}>{t(phase === "check_in" ? "Record check-in" : "Record check-out")}</button>
      </form> : !trust.check_events.length && <p>{t("Condition reports are available after booking confirmation.")}</p>}
      <h3>{t("Guest and host reviews")}</h3>
      {Boolean(trust.reviews.length) && <ul className="p7-records">{trust.reviews.map(record =>
        <li key={record.reviewer_user_id}>
          <strong>{record.role === "guest" ? t("Guest") : t("Skipper or owner")} · {record.rating} / 5</strong>
          {record.comment && <p className="p7-wrap">{record.comment}</p>}
        </li>)}</ul>}
      {trust.review_available ? <form className="work-form" onSubmit={review}>
        <label>{t("Rating")}<select name="rating" defaultValue="" required>
          <option value="" disabled>{t("Choose a rating")}</option>
          {[5, 4, 3, 2, 1].map(rating => <option key={rating} value={rating}>{rating} / 5</option>)}
        </select></label>
        <label>{t("Review comment")}<textarea name="comment" maxLength={2000} /></label>
        <button type="submit" disabled={busy}>{t("Submit review")}</button>
      </form> : !trust.reviews.some(record => record.reviewer_user_id === trust.actor_user_id) &&
        <p>{trust.has_counterpart ? t("You can review the other participant once the booking is complete.")
          : t("A signed-in guest and host are needed for reviews.")}</p>}
      {dialog}
    </>
  );
}

function ContractCard({ contract, token, id, canSign, canRecordWeather, onChange, onWeather }: {
  contract: CharterContract;
  token?: string;
  id: string;
  canSign?: boolean;
  canRecordWeather?: boolean;
  onChange?: () => void;
  onWeather?: () => void;
}) {
  const { t, dateTime } = useI18n();
  const { ask, dialog } = useConfirm();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState("");
  const { contract_sha256: hash, signed_by_guest_at: guest, signed_by_host_at: host } = contract;

  async function update(operation: () => Promise<string>) {
    if (busy) return;
    setBusy(true);
    setError("");
    setResult("");
    try {
      setResult(await operation());
      onChange?.();
    } catch (reason) {
      setError(messageFor(reason));
    } finally {
      setBusy(false);
    }
  }

  function weather(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;
    const form = new FormData(event.currentTarget);
    const trigger = form.get("trigger") as WeatherType;
    ask({ action: "Apply weather clause", mode: "commercial_charter", simulation: false,
      target: `${t(weatherLabels[trigger])} · ${form.get("reference")}`, onConfirm: () => void update(async () => {
      const response = await recordWeatherClause(token, id, form.get("trigger") as WeatherType,
        String(form.get("reference")));
      onWeather?.();
      return response.escrow.status === "voided"
        ? t("Weather notice recorded. The authorization was voided.")
        : t("Weather notice recorded. The captured funds were refunded.");
    }) });
  }

  return (
    <section className="p7-card" aria-label={t("contract.region")}>
      <h4>{t("contract.region")}</h4>
      <dl className="facts">
        <dt>{t("contract.hash")}</dt><dd><code className="p7-wrap">{hash}</code></dd>
        <dt>{t("contract.guestSignature")}</dt><dd>{guest ? t("contract.signed", { date: dateTime(guest) }) : t("contract.awaitingGuest")}</dd>
        <dt>{t("contract.hostSignature")}</dt><dd>{host ? t("contract.signed", { date: dateTime(host) }) : t("contract.awaitingHost")}</dd>
        <dt>{t("contract.weather")}</dt><dd>{contract.weather_trigger_type
          ? t("contract.weatherTriggered", { type: t(`weather.${contract.weather_trigger_type}`) }) : t("contract.weatherNone")}</dd>
        {contract.weather_notice_reference && <>
          <dt>{t("contract.noticeReference")}</dt><dd className="p7-wrap">{contract.weather_notice_reference}</dd>
        </>}
      </dl>
      <details>
        <summary>{t("contract.readTerms")}</summary>
        <p className="p7-wrap">{contract.terms_text}</p>
        {canSign && token && <form className="work-form" onSubmit={event => {
          event.preventDefault();
          ask({ action: "Sign contract", mode: "commercial_charter", simulation: false, target: hash.slice(0, 16),
            onConfirm: () => void update(async () => {
              await signCharterContract(token, id, hash);
              return t("Contract signed.");
            }) });
        }}>
          <label className="p7-checkline"><input type="checkbox" required />{t("I agree to these charter terms.")}</label>
          <button type="submit" disabled={busy}>{t("Sign contract")}</button>
        </form>}
      </details>
      {canRecordWeather && token && <details>
        <summary>{t("Record an official weather notice")}</summary>
        <form className="work-form" onSubmit={weather}>
          <p>{t("Recording a notice that affects this booking cancels it through simulated escrow.")}</p>
          <label>{t("Weather trigger")}<select name="trigger" defaultValue="" required>
            <option value="" disabled>{t("Choose a trigger")}</option>
            {Object.entries(weatherLabels).map(([value, name]) => <option key={value} value={value}>{t(name)}</option>)}
          </select></label>
          <label>{t("Official notice reference")}<input name="reference" required maxLength={512} /></label>
          <button type="submit" disabled={busy}>{t("Apply weather clause")}</button>
        </form>
      </details>}
      {error && <p role="alert" className="error">{error}</p>}
      {result && <p role="status">{result}</p>}
      {dialog}
    </section>
  );
}

export function BookingTrustPanel({ token, bookingId, title, onMessage, onWeather, dataVersion }: {
  token: string;
  bookingId: string;
  title: string;
  onMessage: (target: MessagingTarget) => void;
  onWeather?: () => void;
  dataVersion?: string;
}) {
  const { t } = useI18n();
  const load = useCallback((signal: AbortSignal) => fetchBookingTrust(token, bookingId, signal), [token, bookingId]);
  const trust = useWorkspaceData(load, dataVersion);
  const [open, setOpen] = useState(false);

  return (
    <section className="p7-trust" aria-label={t("Booking trust and safety")}>
      <h4>{t("Booking trust and safety")}</h4>
      {trust.loading && <p role="status">{t("Loading booking protections…")}</p>}
      {trust.error && <p role="alert" className="error">{trust.error}</p>}
      {trust.error && <button type="button" className="secondary" onClick={trust.reload}>{t("Retry booking protections")}</button>}
      {trust.data && <>
        <div className="actions">
          {trust.data.has_counterpart && <button type="button" className="secondary" onClick={() =>
            onMessage({ context: { booking_id: bookingId }, title })}>{t("Message booking participant")}</button>}
          <button type="button" className="secondary" onClick={() => setOpen(true)}>{t("Check-in, check-out and reviews")}</button>
        </div>
        {trust.data.contract && <ContractCard contract={trust.data.contract} token={token} id={bookingId}
          canSign={trust.data.can_sign} canRecordWeather={trust.data.can_record_weather}
          onChange={trust.reload} onWeather={onWeather} />}
        {open && <Dialog title={t("Check-in, check-out and reviews")} onDismiss={() => setOpen(false)}>
          <ConditionAndReviews token={token} id={bookingId} trust={trust.data} onChange={trust.reload} />
        </Dialog>}
      </>}
    </section>
  );
}

export function GuestContractPreview({ bookingToken, bookingId }: {
  bookingToken: string;
  bookingId: string;
}) {
  const load = useCallback((signal: AbortSignal) => readCharterContract(bookingId, bookingToken, signal),
    [bookingId, bookingToken]);
  const contract = useWorkspaceData(load);
  const { t } = useI18n();

  return <>
    {contract.loading && <p role="status">{t("contract.loading")}</p>}
    {contract.error && <>
      <p role="alert" className="error">{contract.error}</p>
      <button type="button" className="secondary" onClick={contract.reload}>{t("contract.retry")}</button>
    </>}
    {contract.data && <ContractCard contract={contract.data} id={bookingId} />}
  </>;
}
