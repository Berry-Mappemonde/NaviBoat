import { useCallback, useState, type FormEvent, type ReactNode } from "react";
import type {
  AccountApi, Credential, CredentialType, EvidenceTarget, NauticalCV, Policy, Vessel,
} from "../api";
import { credentialLabels, evidenceLabels } from "../format";
import { messageFor, useWorkspaceData } from "../workspace";

interface SectionProps<T extends { id: string }> {
  heading: string;
  singular: string;
  records: T[];
  label: (record: T) => ReactNode;
  fields: (record?: T) => ReactNode;
  save: (form: FormData, record?: T) => Promise<unknown>;
  archive: (id: string) => Promise<void>;
  reload: () => void;
  canAdd?: boolean;
}

function RecordSection<T extends { id: string }>({
  heading, singular, records, label, fields, save, archive, reload, canAdd = true,
}: SectionProps<T>) {
  const [selection, setSelection] = useState<string | null>(null);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [confirmArchive, setConfirmArchive] = useState<string | null>(null);
  const selected = records.find(record => record.id === selection);

  function edit(id: string | null) {
    setError("");
    setConfirmArchive(null);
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
      <h3>{heading}</h3>
      <ul className="work-list">
        {records.map(record => <li key={record.id}>
          <span>{label(record)}</span>
          <div className="actions">
            <button className="secondary" disabled={working} onClick={() => edit(record.id)}>Edit</button>
            {confirmArchive === record.id ? (
              <>
                <button disabled={working} onClick={() => void run(() => archive(record.id))}>Confirm archive</button>
                <button className="secondary" onClick={() => setConfirmArchive(null)}>Cancel archive</button>
              </>
            ) : <button className="secondary" disabled={working} onClick={() => setConfirmArchive(record.id)}>Archive</button>}
          </div>
        </li>)}
      </ul>
      {records.length === 0 && <p className="meta">No {heading.toLowerCase()} on file.</p>}
      {selection === null ? canAdd && <button className="secondary" onClick={() => edit("new")}>Add {singular}</button> : (
        <form className="work-form" key={selection} onSubmit={event => {
          event.preventDefault();
          const form = new FormData(event.currentTarget);
          void run(() => save(form, selected));
        }}>
          <div className="work-fields">{fields(selected)}</div>
          <div className="actions">
            <button disabled={working}>Save {singular}</button>
            <button type="button" className="secondary" disabled={working} onClick={() => edit(null)}>Cancel</button>
          </div>
        </form>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}

function text(form: FormData, name: string) {
  return String(form.get(name) ?? "").trim();
}

function verified(value: string | null) {
  return value ? "Verified" : "Awaiting verification";
}

function CVForm({ cv, api, reload }: { cv: NauticalCV | null; api: AccountApi; reload: () => void }) {
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmArchive, setConfirmArchive] = useState(false);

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
      setConfirmArchive(false);
      setStatus(form ? "Nautical CV saved." : "Nautical CV archived.");
      reload();
    } catch (error) {
      setError(messageFor(error));
    } finally {
      setBusy(false);
    }
  }

  return <section className="work-panel">
    <h3>Nautical CV</h3>
    <p className="meta">Identity · {verified(cv?.id_verified_at ?? null)}<br />
      Nautical CV · {verified(cv?.cv_verified_at ?? null)}</p>
    <p>{cv?.id_verified_at && cv.cv_verified_at ?
      "You are eligible for Instant Book." : "Instant Book requires approved identity and nautical CV evidence."}</p>
    <form key={cv?.id ?? "new"} className="work-form" onSubmit={event => {
      event.preventDefault();
      void save(new FormData(event.currentTarget));
    }}>
      <label>Seagoing experience<textarea name="summary" defaultValue={cv?.summary} required maxLength={4000} rows={3} /></label>
      <label>Nautical miles logged<input name="miles" type="number" min={0} max={Number.MAX_SAFE_INTEGER}
        step={1} defaultValue={cv?.miles_logged ?? 0} required /></label>
      <div className="actions">
        <button disabled={busy}>Save nautical CV</button>
        {cv && <button type="button" className="secondary" disabled={busy} onClick={() => {
          if (confirmArchive) void save();
          else setConfirmArchive(true);
        }}>{confirmArchive ? "Confirm CV archive" : "Archive CV"}</button>}
        {confirmArchive && <button className="secondary" type="button" onClick={() => setConfirmArchive(false)}>Cancel archive</button>}
      </div>
    </form>
    {status && <p role="status">{status}</p>}
    {error && <p role="alert" className="error">{error}</p>}
  </section>;
}

type Target = EvidenceTarget & { label: string };

function DocumentsPanel({ targets, api }: { targets: Target[]; api: AccountApi }) {
  const documents = useWorkspaceData(api.documents);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [withdraw, setWithdraw] = useState<string | null>(null);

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
    }, "Evidence submitted for review.");
  }

  return <section className="work-panel">
    <h3>Evidence documents</h3>
    {targets.length ? <form onSubmit={upload} className="work-form">
      <label>Evidence for<select name="target" required defaultValue="">
        <option value="" disabled>Choose a record</option>
        {targets.map(target => <option key={`${target.doc_kind}:${target.entity_id}`}
          value={`${target.doc_kind}:${target.entity_id}`}>{target.label}</option>)}
      </select></label>
      <label>Evidence file, up to 5 MiB<input type="file" name="evidence" required /></label>
      <div><button disabled={busy}>Upload evidence</button></div>
    </form> : <p>Add a fleet record or save your nautical CV to upload evidence.</p>}
    {documents.loading && <p role="status">Loading documents…</p>}
    {documents.error && <div className="actions">
      <p className="error" role="alert">{documents.error}</p>
      <button className="secondary" onClick={documents.reload}>Retry documents</button>
    </div>}
    <ul className="work-list">
      {documents.data?.map(doc => {
        const target = targets.find(item => item.doc_kind === doc.doc_kind && item.entity_id === doc.entity_id);
        return <li key={doc.id}>
          <div>
            <strong>{target?.label ?? evidenceLabels[doc.doc_kind]}</strong>
            <p className="meta">{doc.uploaded_at ? doc.status : "Waiting for upload"}</p>
            {doc.rejection_reason && <p>{doc.rejection_reason}</p>}
          </div>
          <div className="actions">
            {doc.uploaded_at && <button className="secondary" disabled={busy}
              onClick={() => void run(() => api.download(doc))}>Download</button>}
            {doc.status === "pending" && (withdraw === doc.id ? <>
              <button disabled={busy} onClick={() => void run(async () => {
                await api.withdraw(doc.id);
                setWithdraw(null);
              }, "Evidence withdrawn.")}>Confirm withdrawal</button>
              <button className="secondary" onClick={() => setWithdraw(null)}>Cancel withdrawal</button>
            </> : <button className="secondary" disabled={busy} onClick={() => setWithdraw(doc.id)}>Withdraw</button>)}
          </div>
        </li>;
      })}
    </ul>
    {notice && <p role="status">{notice}</p>}
    {error && <p role="alert" className="error">{error}</p>}
  </section>;
}

function CredentialGrants({ api, credential }: { api: AccountApi; credential: Credential }) {
  const load = useCallback((signal: AbortSignal) => api.credentialGrants(credential.id, signal), [api, credential.id]);
  const { data, loading, error: loadError, reload } = useWorkspaceData(load);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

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
      }, "Credential shared with publisher.");
    }}>
      <label>Publisher email<input name="publisher" type="email" required /></label>
      <div><button disabled={busy}>Share credential</button></div>
    </form>
    {loading && <p role="status">Loading publisher access…</p>}
    {loadError && <div className="actions">
      <p className="error" role="alert">{loadError}</p>
      <button className="secondary" onClick={reload}>Retry publisher access</button>
    </div>}
    <ul className="work-list">
      {data?.map(grant => <li key={grant.publisher_id}>
        <span>{grant.publisher_email}</span>
        <button className="secondary" disabled={busy} onClick={() => void change(
          () => api.revokeCredential(credential.id, grant.publisher_id), "Publisher access revoked.",
        )}>Revoke access</button>
      </li>)}
    </ul>
    {notice && <p role="status">{notice}</p>}
    {error && <p role="alert" className="error">{error}</p>}
  </>;
}

function CredentialSharing({ api, credentials }: { api: AccountApi; credentials: Credential[] }) {
  const [selected, setSelected] = useState("");
  const credential = credentials.find(item => item.id === selected);
  return <section className="work-panel">
    <h3>Share a skipper credential</h3>
    <p>Give a publisher permission to use your credential on their offers.</p>
    <div className="work-form">
      <label>Credential to share<select value={selected} onChange={event => setSelected(event.target.value)}>
        <option value="">Choose a credential</option>
        {credentials.map(item => <option key={item.id} value={item.id}>
          {credentialLabels[item.credential_type]} · {item.reference_number}
        </option>)}
      </select></label>
    </div>
    {credential && <CredentialGrants key={credential.id} api={api} credential={credential} />}
  </section>;
}

export function FleetPanel({ api, fleetEnabled }: { api: AccountApi; fleetEnabled: boolean }) {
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

  if (loading) return <p role="status">Loading your profile and fleet…</p>;
  if (!data) return <div className="work-panel">
    <p role="alert" className="error">{error}</p>
    <button onClick={reload}>Retry profile and fleet</button>
  </div>;

  const { cv, vessels, credentials, policies } = data;
  const targets: Target[] = [
    ...vessels.map((v): Target => ({ entity_type: "vessel", entity_id: v.id, doc_kind: "vessel_nuc", label: `Vessel NUC · ${v.name}` })),
    ...credentials.map((c): Target => ({ entity_type: "skipper_credential", entity_id: c.id, doc_kind: "skipper_license",
      label: `Skipper licence · ${c.reference_number}` })),
    ...policies.map((p): Target => ({ entity_type: "insurance_policy", entity_id: p.id, doc_kind: "passenger_liability",
      label: `Passenger liability · ${p.policy_number}` })),
    ...(cv ? (["identity", "nautical_cv"] as const).map((kind): Target => ({
      entity_type: "nautical_cv", entity_id: cv.id, doc_kind: kind, label: evidenceLabels[kind],
    })) : []),
  ];

  return <div className="workspace-grid">
    {error && <div className="actions"><p className="error" role="alert">{error}</p>
      <button className="secondary" onClick={reload}>Reload profile and fleet</button></div>}
    {fleetEnabled && <>
      <RecordSection<Vessel> heading="Vessels" singular="vessel" records={vessels} reload={reload}
        label={v => <><strong>{v.name}</strong><br /><span className="meta">{v.registration_number} · {v.flag_state} · {verified(v.nuc_verified_at)}</span></>}
        fields={v => <>
          <label>Vessel name<input name="name" required maxLength={200} defaultValue={v?.name} /></label>
          <label>Registration number<input name="registration" required maxLength={128} defaultValue={v?.registration_number} /></label>
          <label>Flag state (two letters)<input name="flag" required pattern="[A-Za-z]{2}" maxLength={2} defaultValue={v?.flag_state} /></label>
          <label>Length in metres<input name="length_m" type="number" min="0.1" max="200" step="0.1"
            defaultValue={typeof v?.metadata?.length_m === "number" ? v.metadata.length_m : undefined} /></label>
          <label>Cabins<input name="cabins" type="number" min="0" max="100"
            defaultValue={typeof v?.metadata?.cabins === "number" ? v.metadata.cabins : undefined} /></label>
          <label>Capacity (people)<input name="capacity" type="number" min="1" max="1000"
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
      <RecordSection<Credential> heading="Skipper credentials" singular="credential" records={credentials} reload={reload}
        label={c => <><strong>{credentialLabels[c.credential_type]}</strong><br />
          <span className="meta">{c.reference_number} · {verified(c.verified_at)} · Expires {c.expires_at}</span></>}
        fields={c => <>
          <label>Credential type<select name="type" defaultValue={c?.credential_type ?? "capitaine_200"}>
            {Object.entries(credentialLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select></label>
          <label>Credential reference<input name="reference" required maxLength={128} defaultValue={c?.reference_number} /></label>
          <label>Issue date<input name="issued" type="date" required defaultValue={c?.issued_at} /></label>
          <label>Expiry date<input name="expires" type="date" required defaultValue={c?.expires_at} /></label>
        </>}
        save={(form, c) => {
          const body = { credential_type: text(form, "type") as CredentialType, reference_number: text(form, "reference"),
            issued_at: text(form, "issued"), expires_at: text(form, "expires") };
          return c ? api.credentials.replace(c.id, body) : api.credentials.create(body);
        }} archive={api.credentials.archive} />
      <RecordSection<Policy> heading="Insurance policies" singular="policy" records={policies} reload={reload}
        canAdd={vessels.length > 0}
        label={p => <><strong>{p.provider} · {p.policy_number}</strong><br />
          <span className="meta">{vessels.find(v => v.id === p.vessel_id)?.name} · {verified(p.verified_at)} · Through {p.valid_until}</span></>}
        fields={p => <>
          {!p && <label>Insured vessel<select name="vessel" required defaultValue="">
            <option value="" disabled>Choose a vessel</option>
            {vessels.map(v => <option key={v.id} value={v.id}>{v.name}</option>)}
          </select></label>}
          <label>Insurer<input name="provider" required maxLength={200} defaultValue={p?.provider} /></label>
          <label>Policy number<input name="policy" required maxLength={256} defaultValue={p?.policy_number} /></label>
          <label>Coverage starts<input name="from" type="date" required defaultValue={p?.valid_from} /></label>
          <label>Coverage ends<input name="until" type="date" required defaultValue={p?.valid_until} /></label>
          <label className="work-check"><input name="passengers" type="checkbox" defaultChecked={p?.passenger_liability_covered} /> Passenger liability covered</label>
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
