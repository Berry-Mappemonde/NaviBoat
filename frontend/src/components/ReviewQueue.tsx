import { useCallback, useState, type FormEvent } from "react";
import type { AccountApi, ReviewDecision, ReviewDocument } from "../api";
import { messageFor, useWorkspaceData } from "../workspace";
import { credentialLabels, evidenceLabels } from "../format";

function subjectDetails({ subject }: ReviewDocument): [string, string][] {
  if (!subject) return [];
  if ("registration_number" in subject) return [
    ["Vessel", subject.name], ["Registration", subject.registration_number], ["Flag state", subject.flag_state],
  ];
  if ("credential_type" in subject) return [
    ["Credential", credentialLabels[subject.credential_type]], ["Reference", subject.reference_number],
    ["Issued", subject.issued_at], ["Expires", subject.expires_at],
  ];
  if ("policy_number" in subject) return [
    ["Provider", subject.provider], ["Policy", subject.policy_number], ["Vessel ID", subject.vessel_id],
    ["Coverage", `${subject.valid_from} through ${subject.valid_until}`],
    ["Passenger liability", subject.passenger_liability_covered ? "Covered" : "No coverage declared"],
  ];
  return [["Seagoing experience", subject.summary], ["Nautical miles", subject.miles_logged.toLocaleString()]];
}

function ReviewCard({ doc, api, onReview }: {
  doc: ReviewDocument;
  api: AccountApi;
  onReview: (message: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run(action: () => Promise<void>) {
    setError("");
    setBusy(true);
    try {
      await action();
    } catch (error) {
      setError(messageFor(error));
    } finally {
      setBusy(false);
    }
  }

  function review(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const selected = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null;
    const decision = selected?.value as ReviewDecision | undefined;
    if (!decision) return;
    const reason = String(new FormData(event.currentTarget).get("reason") ?? "").trim();
    if (!reason) {
      setError("Enter a review reason.");
      return;
    }
    void run(async () => {
      await api.review(doc.id, decision, reason);
      onReview(decision === "approved" ? "Evidence approved." : "Evidence rejected.");
    });
  }

  const kind = evidenceLabels[doc.doc_kind];
  return <article className="work-panel" aria-label={kind}>
    <h4>{kind}</h4>
    <dl className="work-details">
      <dt>Submitted by</dt><dd>{doc.owner_user_id}</dd>
      <dt>Evidence checksum</dt><dd className="checksum">{doc.sha256}</dd>
      {subjectDetails(doc).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
    </dl>
    {doc.stale && <p role="status">The linked record changed or was archived. Request fresh evidence in your review reason.</p>}
    <button className="secondary" disabled={busy} onClick={() => void run(() => api.download(doc))}>Download evidence</button>
    <form className="work-form" onSubmit={review}>
      <label>Review reason<textarea name="reason" maxLength={4000} required rows={2} /></label>
      <div className="actions">
        <button value="approved" disabled={busy || doc.stale}>Approve</button>
        <button value="rejected" className="secondary" disabled={busy}>Reject</button>
      </div>
    </form>
    {error && <p className="error" role="alert">{error}</p>}
  </article>;
}

export function ReviewQueue({ api }: { api: AccountApi }) {
  const load = useCallback(async (signal: AbortSignal) => {
    const [queue, audit] = await Promise.all([api.queue(signal), api.audit(signal)]);
    return { queue, audit };
  }, [api]);
  const { data, reload, loading, error } = useWorkspaceData(load);
  const [notice, setNotice] = useState("");

  return <section>
    <div className="workspace-bar">
      <h3>Compliance review queue</h3>
      <button className="secondary" onClick={reload}>Refresh queue</button>
    </div>
    {loading && <p role="status">Loading compliance queue…</p>}
    {error && <p role="alert" className="error">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {data?.queue.length === 0 && <p>No pending evidence to review.</p>}
    <div className="workspace-grid">
      {data?.queue.map(doc => <ReviewCard key={doc.id} doc={doc} api={api} onReview={message => {
        setNotice(message);
        reload();
      }} />)}
    </div>
    <section className="work-panel review-history">
      <h3>Review audit trail</h3>
      {data?.audit.length === 0 && <p>No reviews recorded.</p>}
      <ol className="work-list">
        {data?.audit.map(row => <li key={row.sequence_no}>
          <div>
            <strong>{row.status === "approved" ? "Approved" : "Rejected"}</strong>
            <p>{row.reason}</p>
            <p className="meta">Evidence {row.document_id} · Reviewer {row.actor_id}</p>
            <time className="meta" dateTime={row.created_at}>{new Date(row.created_at).toLocaleString()}</time>
          </div>
        </li>)}
      </ol>
    </section>
  </section>;
}
