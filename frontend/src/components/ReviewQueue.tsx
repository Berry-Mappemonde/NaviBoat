import { useI18n, type I18n } from "../i18n/core";
import { useConfirm } from "./useConfirm";
import { useCallback, useState, type FormEvent } from "react";
import type { AccountApi, ReviewDecision, ReviewDocument } from "../api";
import { messageFor, useWorkspaceData } from "../workspace";
import { credentialLabels, evidenceLabels } from "../format";

function subjectDetails({ subject }: ReviewDocument, t: I18n["t"]): [string, string][] {
  if (!subject) return [];
  if ("registration_number" in subject) return [
    [t("Vessel"), subject.name], [t("Registration"), subject.registration_number], [t("Flag state"), subject.flag_state],
  ];
  if ("credential_type" in subject) return [
    [t("Credential"), t(credentialLabels[subject.credential_type])], [t("Reference"), subject.reference_number],
    [t("Issued"), subject.issued_at], [t("Expires"), subject.expires_at],
  ];
  if ("policy_number" in subject) return [
    [t("Provider"), subject.provider], [t("Policy"), subject.policy_number], [t("Vessel ID"), subject.vessel_id],
    [t("Coverage"), t("{from} through {until}", { from: subject.valid_from, until: subject.valid_until })],
    [t("Passenger liability"), subject.passenger_liability_covered ? t("Covered") : t("No coverage declared")],
  ];
  return [[t("Seagoing experience"), subject.summary], [t("Nautical miles"), subject.miles_logged.toLocaleString()]];
}

function ReviewCard({ doc, api, onReview }: {
  doc: ReviewDocument;
  api: AccountApi;
  onReview: (message: string) => void;
}) {
  const { t } = useI18n();
  const { ask, dialog } = useConfirm();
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
      setError(t("Enter a review reason."));
      return;
    }
    setError("");
    ask({ action: decision === "approved" ? "Approve evidence" : "Reject evidence", target: kind, simulation: false,
      details: [["Review reason", () => reason]], onConfirm: () => void run(async () => {
        await api.review(doc.id, decision, reason);
        onReview(decision === "approved" ? t("Evidence approved.") : t("Evidence rejected."));
      }) });
  }

  const kind = t(evidenceLabels[doc.doc_kind]);
  return <article className="work-panel" aria-label={kind}>
    <h4>{kind}</h4>
    <dl className="work-details">
      <dt>{t("Submitted by")}</dt><dd>{doc.owner_user_id}</dd>
      <dt>{t("Evidence checksum")}</dt><dd className="checksum">{doc.sha256}</dd>
      {subjectDetails(doc, t).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
    </dl>
    {doc.stale && <p role="status">{t("The linked record changed or was archived. Request fresh evidence in your review reason.")}</p>}
    <button className="secondary" disabled={busy} onClick={() => void run(() => api.download(doc))}>{t("Download evidence")}</button>
    <form className="work-form" onSubmit={review}>
      <label>{t("Review reason")}<textarea name="reason" maxLength={4000} required rows={2} /></label>
      <div className="actions">
        <button value="approved" disabled={busy || doc.stale}>{t("Approve")}</button>
        <button value="rejected" className="secondary" disabled={busy}>{t("Reject")}</button>
      </div>
    </form>
    {error && <p className="error" role="alert">{error}</p>}
    {dialog}
  </article>;
}

export function ReviewQueue({ api }: { api: AccountApi }) {
  const { t, dateTime } = useI18n();
  const load = useCallback(async (signal: AbortSignal) => {
    const [queue, audit] = await Promise.all([api.queue(signal), api.audit(signal)]);
    return { queue, audit };
  }, [api]);
  const { data, reload, loading, error } = useWorkspaceData(load);
  const [notice, setNotice] = useState("");

  return <section>
    <div className="workspace-bar">
      <h3>{t("Compliance review queue")}</h3>
      <button className="secondary" onClick={reload}>{t("Refresh queue")}</button>
    </div>
    {loading && <p role="status">{t("Loading compliance queue…")}</p>}
    {error && <p role="alert" className="error">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {data?.queue.length === 0 && <p>{t("No pending evidence to review.")}</p>}
    <div className="workspace-grid">
      {data?.queue.map(doc => <ReviewCard key={doc.id} doc={doc} api={api} onReview={message => {
        setNotice(message);
        reload();
      }} />)}
    </div>
    <section className="work-panel review-history">
      <h3>{t("Review audit trail")}</h3>
      {data?.audit.length === 0 && <p>{t("No reviews recorded.")}</p>}
      <ol className="work-list">
        {data?.audit.map(row => <li key={row.sequence_no}>
          <div>
            <strong>{row.status === "approved" ? t("Approved") : t("Rejected")}</strong>
            <p>{row.reason}</p>
            <p className="meta">{t("Evidence {document} · Reviewer {actor}", { document: row.document_id, actor: row.actor_id ?? "—" })}</p>
            <time className="meta" dateTime={row.created_at}>{dateTime(row.created_at)}</time>
          </div>
        </li>)}
      </ol>
    </section>
  </section>;
}
