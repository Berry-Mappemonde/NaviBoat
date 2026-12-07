import { phrase, type Phrase } from "../i18n/phrases";
import { useConfirm } from "./useConfirm";
import { useI18n } from "../i18n/core";
import { useCallback, useState, type FormEvent, type ReactNode } from "react";
import type {
  AccountApi, Credential, CredentialType, EvidenceTarget, NauticalCV, Policy, Vessel,
} from "../api";
import { credentialLabels, evidenceLabels } from "../format";
import { messageFor, useWorkspaceData } from "../workspace";

interface SectionProps<T extends { id: string }> {
  heading: Phrase;
  empty: Phrase;
  add: Phrase;
  saveLabel: Phrase;
  archiveAction: Phrase;
  name: (record: T) => string;
  records: T[];
  label: (record: T) => ReactNode;
  fields: (record?: T) => ReactNode;
  save: (form: FormData, record?: T) => Promise<unknown>;
  archive: (id: string) => Promise<void>;
  reload: () => void;
  canAdd?: boolean;
}

function RecordSection<T extends { id: string }>({
  heading, empty, add, saveLabel, archiveAction, name, records, label, fields, save, archive, reload, canAdd = true,
}: SectionProps<T>) {
  const { t } = useI18n();
  const [selection, setSelection] = useState<string | null>(null);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const { ask, dialog } = useConfirm();
  const selected = records.find(record => record.id === selection);

  function edit(id: string | null) {
    setError("");
    setSelection(id);
  }

  async function run(action: () => Promise<unknown>) {
    setWorking(true);
    setError("");
    try {
      await action();
      edit(null);
      reload();
    } catch (error) {
      setError(messageFor(error));
    } finally {
      setWorking(false);
    }
  }

  return (
    <section className="work-panel">
      <h3>{t(heading)}</h3>
      <ul className="work-list">
        {records.map(record => <li key={record.id}>
          <span>{label(record)}</span>
          <div className="actions">
            <button className="secondary" disabled={working} onClick={() => edit(record.id)}>{t("Edit")}</button>
            <button className="secondary" disabled={working} onClick={() => ask({
              action: archiveAction, target: name(record), simulation: false,
              onConfirm: () => void run(() => archive(record.id)),
            })}>{t("Archive")}</button>
          </div>
        </li>)}
      </ul>
      {records.length === 0 && <p className="meta">{t(empty)}</p>}
      {selection === null ? canAdd && <button className="secondary" onClick={() => edit("new")}>{t(add)}</button> : (
        <form className="work-form" key={selection} onSubmit={event => {
          event.preventDefault();
          const form = new FormData(event.currentTarget);
          void run(() => save(form, selected));
        }}>
          <div className="work-fields">{fields(selected)}</div>
          <div className="actions">
            <button disabled={working}>{t(saveLabel)}</button>
            <button type="button" className="secondary" disabled={working} onClick={() => edit(null)}>{t("Cancel")}</button>
          </div>
        </form>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      {dialog}
    </section>
  );
}

function text(form: FormData, name: string) {
  return String(form.get(name) ?? "").trim();
}

function verified(value: string | null) {
  return value ? phrase("Verified") : phrase("Awaiting verification");
}

function CVForm({ cv, api, reload }: { cv: NauticalCV | null; api: AccountApi; reload: () => void }) {
  const { t } = useI18n();
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const { ask, dialog } = useConfirm();

  async function save(form?: FormData) {
    setError("");
    setStatus("");
    setBusy(true);
    try {
      if (form) {
        await api.saveCV({ summary: text(form, "summary"), miles_logged: Number(form.get("miles")) });
      } else {
        await api.archiveCV();
      }
      setStatus(t(form ? "Nautical CV saved." : "Nautical CV archived."));
      reload();
    } catch (error) {
      setError(messageFor(error));
    } finally {
      setBusy(false);
    }
  }

  return <section className="work-panel">
    <h3>{t("Nautical CV")}</h3>
    <p className="meta">{t("Identity · {status}", { status: t(verified(cv?.id_verified_at ?? null)) })}<br />
      {t("Nautical CV · {status}", { status: t(verified(cv?.cv_verified_at ?? null)) })}</p>
    <p>{cv?.id_verified_at && cv.cv_verified_at ?
      t("You are eligible for Instant Book.") : t("Instant Book requires approved identity and nautical CV evidence.")}</p>
    <form key={cv?.id ?? "new"} className="work-form" onSubmit={event => {
      event.preventDefault();
      void save(new FormData(event.currentTarget));
    }}>
      <label>{t("Seagoing experience")}<textarea name="summary" defaultValue={cv?.summary} required maxLength={4000} rows={3} /></label>
      <label>{t("Nautical miles logged")}<input name="miles" type="number" min={0} max={Number.MAX_SAFE_INTEGER}
        step={1} defaultValue={cv?.miles_logged ?? 0} required /></label>
      <div className="actions">
        <button disabled={busy}>{t("Save nautical CV")}</button>
        {cv && <button type="button" className="secondary" disabled={busy} onClick={() => ask({
          action: "Archive nautical CV", target: t("Nautical CV"), simulation: false, onConfirm: () => void save(),
        })}>{t("Archive CV")}</button>}
      </div>
    </form>
    {status && <p role="status">{status}</p>}
    {error && <p role="alert" className="error">{error}</p>}
    {dialog}
  </section>;
}

type Target = EvidenceTarget & { label: string };

function DocumentsPanel({ targets, api }: { targets: Target[]; api: AccountApi }) {
  const { t } = useI18n();
  const documents = useWorkspaceData(api.documents);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const { ask, dialog } = useConfirm();

  async function run(action: () => Promise<unknown>, success?: string) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
      setNotice(success ?? "");
    } catch (error) {
      setError(messageFor(error));
    } finally {
      if (success) documents.reload();
      setBusy(false);
    }
  }

  function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const target = targets.find(item => `${item.doc_kind}:${item.entity_id}` === data.get("target"));
    const file = data.get("evidence");
    if (!target || !(file instanceof File)) return;
    const { doc_kind, entity_id, entity_type } = target;
    void run(async () => {
      await api.upload({ doc_kind, entity_id, entity_type }, file);
      form.reset();
    }, t("Evidence submitted for review."));
  }

  return <section className="work-panel">
    <h3>{t("Evidence documents")}</h3>
    {targets.length ? <form onSubmit={upload} className="work-form">
      <label>{t("Evidence for")}<select name="target" required defaultValue="">
        <option value="" disabled>{t("Choose a record")}</option>
        {targets.map(target => <option key={`${target.doc_kind}:${target.entity_id}`}
          value={`${target.doc_kind}:${target.entity_id}`}>{target.label}</option>)}
      </select></label>
      <label>{t("Evidence file, up to 5 MiB")}<input type="file" name="evidence" required /></label>
      <div><button disabled={busy}>{t("Upload evidence")}</button></div>
    </form> : <p>{t("Add a fleet record or save your nautical CV to upload evidence.")}</p>}
    {documents.loading && <p role="status">{t("Loading documents…")}</p>}
    {documents.error && <div className="actions">
      <p className="error" role="alert">{documents.error}</p>
      <button className="secondary" onClick={documents.reload}>{t("Retry documents")}</button>
    </div>}
    <ul className="work-list">
      {documents.data?.map(doc => {
        const target = targets.find(item => item.doc_kind === doc.doc_kind && item.entity_id === doc.entity_id);
        return <li key={doc.id}>
          <div>
            <strong>{target?.label ?? t(evidenceLabels[doc.doc_kind])}</strong>
            <p className="meta">{doc.uploaded_at ? t(`doc.${doc.status}`) : t("Waiting for upload")}</p>
            {doc.rejection_reason && <p>{doc.rejection_reason}</p>}
          </div>
          <div className="actions">
            {doc.uploaded_at && <button className="secondary" disabled={busy}
              onClick={() => void run(() => api.download(doc))}>{t("Download")}</button>}
            {doc.status === "pending" && <button className="secondary" disabled={busy} onClick={() => ask({
              action: "Withdraw document", target: target?.label ?? t(evidenceLabels[doc.doc_kind]), simulation: false,
              onConfirm: () => void run(() => api.withdraw(doc.id), t("Evidence withdrawn.")),
            })}>{t("Withdraw")}</button>}
          </div>
        </li>;
      })}
    </ul>
    {notice && <p role="status">{notice}</p>}
    {error && <p role="alert" className="error">{error}</p>}
    {dialog}
  </section>;
}

function CredentialGrants({ api, credential }: { api: AccountApi; credential: Credential }) {
  const { t } = useI18n();
  const load = useCallback((signal: AbortSignal) => api.credentialGrants(credential.id, signal), [api, credential.id]);
  const { data, loading, error: loadError, reload } = useWorkspaceData(load);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const { ask, dialog } = useConfirm();

  async function change(action: () => Promise<unknown>, message: string) {
    setError("");
    setNotice("");
    setBusy(true);
    try {
      await action();
      setNotice(message);
      reload();
    } catch (error) {
      setError(messageFor(error));
    } finally {
      setBusy(false);
    }
  }

  return <>
    <form className="work-form" onSubmit={event => {
      event.preventDefault();
      const form = event.currentTarget;
      const email = text(new FormData(form), "publisher");
      void change(async () => {
        await api.shareCredential(credential.id, email);
        form.reset();
      }, t("Credential shared with publisher."));
    }}>
      <label>{t("Publisher email")}<input name="publisher" type="email" required /></label>
      <div><button disabled={busy}>{t("Share credential")}</button></div>
    </form>
    {loading && <p role="status">{t("Loading publisher access…")}</p>}
    {loadError && <div className="actions">
      <p className="error" role="alert">{loadError}</p>
      <button className="secondary" onClick={reload}>{t("Retry publisher access")}</button>
    </div>}
    <ul className="work-list">
      {data?.map(grant => <li key={grant.publisher_id}>
        <span>{grant.publisher_email}</span>
        <button className="secondary" disabled={busy} onClick={() => ask({
          action: "Remove publisher access", target: grant.publisher_email, simulation: false,
          onConfirm: () => void change(() => api.revokeCredential(credential.id, grant.publisher_id), t("Publisher access revoked.")),
        })}>{t("Revoke access")}</button>
      </li>)}
    </ul>
    {notice && <p role="status">{notice}</p>}
    {error && <p role="alert" className="error">{error}</p>}
    {dialog}
  </>;
}

function CredentialSharing({ api, credentials }: { api: AccountApi; credentials: Credential[] }) {
  const { t } = useI18n();
  const [selected, setSelected] = useState("");
  const credential = credentials.find(item => item.id === selected);
  return <section className="work-panel">
    <h3>{t("Share a skipper credential")}</h3>
    <p>{t("Give a publisher permission to use your credential on their offers.")}</p>
    <div className="work-form">
      <label>{t("Credential to share")}<select value={selected} onChange={event => setSelected(event.target.value)}>
        <option value="">{t("Choose a credential")}</option>
        {credentials.map(item => <option key={item.id} value={item.id}>
          {t(credentialLabels[item.credential_type])} · {item.reference_number}
        </option>)}
      </select></label>
    </div>
    {credential && <CredentialGrants key={credential.id} api={api} credential={credential} />}
  </section>;
}

export function FleetPanel({ api, fleetEnabled }: { api: AccountApi; fleetEnabled: boolean }) {
  const { t } = useI18n();
  const load = useCallback(async (signal: AbortSignal) => {
    const [cv, vessels, credentials, policies] = await Promise.all([
      api.cv(signal),
      fleetEnabled ? api.vessels.list(signal) : [],
      fleetEnabled ? api.credentials.list(signal) : [],
      fleetEnabled ? api.policies.list(signal) : [],
    ]);
    return { cv, vessels, credentials, policies };
  }, [api, fleetEnabled]);
  const { data, error, loading, reload } = useWorkspaceData(load);

  if (loading) return <p role="status">{t("Loading your profile and fleet…")}</p>;
  if (!data) return <div className="work-panel">
    <p role="alert" className="error">{error}</p>
    <button onClick={reload}>{t("Retry profile and fleet")}</button>
  </div>;

  const { cv, vessels, credentials, policies } = data;
  const targets: Target[] = [
    ...vessels.map((v): Target => ({ entity_type: "vessel", entity_id: v.id, doc_kind: "vessel_nuc", label: t("Vessel NUC · {name}", { name: v.name }) })),
    ...credentials.map((c): Target => ({ entity_type: "skipper_credential", entity_id: c.id, doc_kind: "skipper_license",
      label: t("Skipper licence · {ref}", { ref: c.reference_number }) })),
    ...policies.map((p): Target => ({ entity_type: "insurance_policy", entity_id: p.id, doc_kind: "passenger_liability",
      label: t("Passenger liability · {ref}", { ref: p.policy_number }) })),
    ...(cv ? (["identity", "nautical_cv"] as const).map((kind): Target => ({
      entity_type: "nautical_cv", entity_id: cv.id, doc_kind: kind, label: t(evidenceLabels[kind]),
    })) : []),
  ];

  return <div className="workspace-grid">
    {error && <div className="actions"><p className="error" role="alert">{error}</p>
      <button className="secondary" onClick={reload}>{t("Reload profile and fleet")}</button></div>}
    {fleetEnabled && <>
      <RecordSection<Vessel> heading="Vessels" empty="No vessels on file." add="Add vessel" saveLabel="Save vessel"
        archiveAction="Archive vessel" name={v => v.name} records={vessels} reload={reload}
        label={v => <><strong>{v.name}</strong><br /><span className="meta">{v.registration_number} · {v.flag_state} · {t(verified(v.nuc_verified_at))}</span></>}
        fields={v => <>
          <label>{t("Vessel name")}<input name="name" required maxLength={200} defaultValue={v?.name} /></label>
          <label>{t("Registration number")}<input name="registration" required maxLength={128} defaultValue={v?.registration_number} /></label>
          <label>{t("Flag state (two letters)")}<input name="flag" required pattern="[A-Za-z]{2}" maxLength={2} defaultValue={v?.flag_state} /></label>
          <label>{t("Length in metres")}<input name="length_m" type="number" min="0.1" max="200" step="0.1"
            defaultValue={typeof v?.metadata?.length_m === "number" ? v.metadata.length_m : undefined} /></label>
          <label>{t("Cabins")}<input name="cabins" type="number" min="0" max="100"
            defaultValue={typeof v?.metadata?.cabins === "number" ? v.metadata.cabins : undefined} /></label>
          <label>{t("Capacity (people)")}<input name="capacity" type="number" min="1" max="1000"
            defaultValue={typeof v?.metadata?.capacity === "number" ? v.metadata.capacity : undefined} /></label>
        </>}
        save={(form, v) => {
          const metadata = { ...v?.metadata };
          for (const field of ["length_m", "cabins", "capacity"]) {
            const value = text(form, field);
            if (value) metadata[field] = Number(value);
            else delete metadata[field];
          }
          const body = { name: text(form, "name"), registration_number: text(form, "registration"),
            flag_state: text(form, "flag").toUpperCase(), metadata };
          return v ? api.vessels.replace(v.id, body) : api.vessels.create(body);
        }} archive={api.vessels.archive} />
      <RecordSection<Credential> heading="Skipper credentials" empty="No skipper credentials on file." add="Add credential"
        saveLabel="Save credential" archiveAction="Archive skipper credential"
        name={c => `${t(credentialLabels[c.credential_type])} · ${c.reference_number}`} records={credentials} reload={reload}
        label={c => <><strong>{t(credentialLabels[c.credential_type])}</strong><br />
          <span className="meta">{c.reference_number} · {t(verified(c.verified_at))} · {t("Expires {date}", { date: c.expires_at })}</span></>}
        fields={c => <>
          <label>{t("Credential type")}<select name="type" defaultValue={c?.credential_type ?? "capitaine_200"}>
            {Object.entries(credentialLabels).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
          </select></label>
          <label>{t("Credential reference")}<input name="reference" required maxLength={128} defaultValue={c?.reference_number} /></label>
          <label>{t("Issue date")}<input name="issued" type="date" required defaultValue={c?.issued_at} /></label>
          <label>{t("Expiry date")}<input name="expires" type="date" required defaultValue={c?.expires_at} /></label>
        </>}
        save={(form, c) => {
          const body = { credential_type: text(form, "type") as CredentialType, reference_number: text(form, "reference"),
            issued_at: text(form, "issued"), expires_at: text(form, "expires") };
          return c ? api.credentials.replace(c.id, body) : api.credentials.create(body);
        }} archive={api.credentials.archive} />
      <RecordSection<Policy> heading="Insurance policies" empty="No insurance policies on file." add="Add policy" saveLabel="Save policy"
        archiveAction="Archive insurance policy" name={p => `${p.provider} · ${p.policy_number}`} records={policies} reload={reload}
        canAdd={vessels.length > 0}
        label={p => <><strong>{p.provider} · {p.policy_number}</strong><br />
          <span className="meta">{vessels.find(v => v.id === p.vessel_id)?.name} · {t(verified(p.verified_at))} · {t("Through {date}", { date: p.valid_until })}</span></>}
        fields={p => <>
          {!p && <label>{t("Insured vessel")}<select name="vessel" required defaultValue="">
            <option value="" disabled>{t("Choose a vessel")}</option>
            {vessels.map(v => <option key={v.id} value={v.id}>{v.name}</option>)}
          </select></label>}
          <label>{t("Insurer")}<input name="provider" required maxLength={200} defaultValue={p?.provider} /></label>
          <label>{t("Policy number")}<input name="policy" required maxLength={256} defaultValue={p?.policy_number} /></label>
          <label>{t("Coverage starts")}<input name="from" type="date" required defaultValue={p?.valid_from} /></label>
          <label>{t("Coverage ends")}<input name="until" type="date" required defaultValue={p?.valid_until} /></label>
          <label className="work-check"><input name="passengers" type="checkbox" defaultChecked={p?.passenger_liability_covered} /> {t("Passenger liability covered")}</label>
        </>}
        save={(form, p) => {
          const body = { provider: text(form, "provider"), policy_number: text(form, "policy"),
            valid_from: text(form, "from"), valid_until: text(form, "until"), passenger_liability_covered: form.has("passengers") };
          return p ? api.policies.replace(p.id, body) : api.policies.create({ ...body, vessel_id: text(form, "vessel") });
        }} archive={api.policies.archive} />
      {credentials.length > 0 && <CredentialSharing api={api} credentials={credentials} />}
    </>}
    <CVForm cv={cv} api={api} reload={reload} />
    <DocumentsPanel targets={targets} api={api} />
  </div>;
}
