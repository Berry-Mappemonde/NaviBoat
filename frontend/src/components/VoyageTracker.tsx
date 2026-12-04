import { useState } from "react";
import { recordDemoEmergency, type VoyageTracking } from "../api";
import { messageFor } from "../workspace";

const statusLabels = {
  planned: "Planned", underway: "Underway in simulation", arrived: "Arrived in simulation", unavailable: "Unavailable",
};

export function VoyageTracker({ tracking, token, onAccount }: {
  tracking: VoyageTracking;
  token: string | null;
  onAccount: () => void;
}) {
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
      setResult(`Demo emergency logged (reference ${alert.id}).`);
    } catch (reason) {
      setError(messageFor(reason));
    } finally {
      setBusy(false);
    }
  }

  const time = (value: string | null) => value ? new Date(value).toLocaleString() : "Unavailable";
  return (
    <section className="p7-card p7-tracker" aria-label="Live leg tracker">
      <h3>Live leg tracker{leg === null ? "" : ` · Leg ${leg + 1}`}</h3>
      <p className="simulation-banner"><strong>Demo mode — no real maritime distress alert transmitted</strong></p>
      {position && tracking.progress_percent !== null ? <>
        <p>{statusLabels[tracking.status]} · NAVIGUIDE simulated route position</p>
        <label className="p7-progress">Estimated route progress · {tracking.progress_percent}%
          <progress value={tracking.progress_percent} max={100} /></label>
        <dl className="facts">
          <dt>Latitude / longitude</dt><dd>{position.lat.toFixed(4)}, {position.lon.toFixed(4)}</dd>
          <dt>Last simulated update</dt><dd>{time(position.last_known_at)}</dd>
          <dt>Scheduled departure</dt><dd>{time(tracking.departure_at)}</dd>
          <dt>Estimated arrival</dt><dd>{time(tracking.arrival_eta)}</dd>
        </dl>
        {token ? <button type="button" className="secondary" disabled={busy}
          onClick={() => void trigger()}>Record demo emergency</button> :
          <button type="button" className="secondary" onClick={onAccount}>Sign in to try the demo beacon</button>}
      </> : <p>No NAVIGUIDE route position is available for this leg.</p>}
      {result && <p role="status">{result}</p>}
      {error && <p role="alert" className="error">{error}</p>}
    </section>
  );
}
