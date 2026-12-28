import { phrase } from "../i18n/phrases";
import { useConfirm } from "./useConfirm";
import { useI18n } from "../i18n/core";
import { useState } from "react";
import { recordDemoEmergency, type VoyageTracking } from "../api";
import { messageFor } from "../workspace";

const statusLabels = {
  planned: phrase("Planned"), underway: phrase("Underway in simulation"), arrived: phrase("Arrived in simulation"), unavailable: phrase("Unavailable"),
};

export function VoyageTracker({ tracking, token, onAccount }: {
  tracking: VoyageTracking;
  token: string | null;
  onAccount: () => void;
}) {
  const { t, dateTime } = useI18n();
  const { ask, dialog } = useConfirm();
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState("");
  const [error, setError] = useState("");
  const { position, leg_index: leg } = tracking;

  async function trigger() {
    if (!token || leg === null || busy) return;
    setBusy(true);
    setError("");
    setResult("");
    try {
      const alert = await recordDemoEmergency(token, tracking.voyage_id, leg);
      setResult(t("Demo emergency logged (reference {id}).", { id: alert.id }));
    } catch (reason) {
      setError(messageFor(reason));
    } finally {
      setBusy(false);
    }
  }

  const time = (value: string | null) => value ? dateTime(value) : t("Unavailable");
  return (
    <section className="p7-card p7-tracker" aria-label={t("Live leg tracker")}>
      <h3>{leg === null ? t("Live leg tracker") : t("Live leg tracker · {name}", { name: t("Leg {number}", { number: leg + 1 }) })}</h3>
      <p className="simulation-banner"><strong>{t("Demo mode — no real maritime distress alert transmitted")}</strong></p>
      {position && tracking.progress_percent !== null ? <>
        <p>{t(statusLabels[tracking.status])} · {t("map.track")}</p>
        <label className="p7-progress">{t("Estimated route progress · {percent}%", { percent: tracking.progress_percent })}
          <progress value={tracking.progress_percent} max={100} /></label>
        <dl className="facts">
          <dt>{t("Latitude / longitude")}</dt><dd>{position.lat.toFixed(4)}, {position.lon.toFixed(4)}</dd>
          <dt>{t("Last simulated update")}</dt><dd>{time(position.last_known_at)}</dd>
          {tracking.departure_at && <><dt>{t("Scheduled departure")}</dt><dd>{time(tracking.departure_at)}</dd></>}
          {tracking.arrival_eta && <><dt>{t("Estimated arrival")}</dt><dd>{time(tracking.arrival_eta)}</dd></>}
        </dl>
        {token ? <button type="button" className="secondary" disabled={busy}
          onClick={() => ask({ action: "Record emergency alert", target: tracking.voyage_id, simulation: false,
            details: [["Status", () => t("Demo only — no real distress alert is transmitted.")]], onConfirm: () => void trigger() })}>{t("Record demo emergency")}</button> :
          <button type="button" className="secondary" onClick={onAccount}>{t("Sign in to try the demo beacon")}</button>}
      </> : <p>{t("No NAVIGUIDE route position is available for this leg.")}</p>}
      {result && <p role="status">{result}</p>}
      {error && <p role="alert" className="error">{error}</p>}
      {dialog}
    </section>
  );
}
