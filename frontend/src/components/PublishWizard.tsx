import { useI18n } from "../i18n/core";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { fetchPortsByIds, searchPorts } from "../api";
import type {
  AccountApi, Credential, LegalMode, Offer, OfferDraft, OfferType, Policy, Port, Vessel, Voyage,
} from "../api";
import { credentialLabels } from "../format";
import type { Phrase } from "../i18n/phrases";
import { useConfirm } from "./useConfirm";
import { messageFor, useWorkspaceData } from "../workspace";

function currentCredential(credential: Credential | undefined, today: string) {
  return credential?.verified_at && credential.issued_at <= today && credential.expires_at >= today;
}

function currentPolicy(policy: Policy | undefined, today: string) {
  return policy?.verified_at && policy.passenger_liability_covered &&
    policy.valid_from <= today && policy.valid_until >= today;
}

function PortPicker({ label, name, initial, ports, required }: {
  label: Phrase; name: string; initial: string; ports: Port[]; required?: boolean;
}) {
  const { t } = useI18n();
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState(initial);
  const [results, setResults] = useState<{ query: string; ports: Port[] }>();
  const [chosenPort, setChosenPort] = useState<Port>();
  const [error, setError] = useState("");
  const term = query.trim();
  const known = ports.some(port => port.id === selected) || chosenPort?.id === selected;

  useEffect(() => {
    if (!selected || known) return;
    const controller = new AbortController();
    void fetchPortsByIds([selected], controller.signal).then(
      ([port]) => { if (!controller.signal.aborted) setChosenPort(port); },
      () => { /* The existing ID remains selectable if the lookup fails. */ },
    );
    return () => controller.abort();
  }, [known, selected]);

  useEffect(() => {
    if (!term) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void searchPorts(term, controller.signal).then(
        matches => {
          if (!controller.signal.aborted) {
            setResults({ query: term, ports: matches });
            setError("");
          }
        },
        error => { if (!controller.signal.aborted) setError(messageFor(error)); },
      );
    }, 250);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [term]);

  const matches = results?.query === term ? results.ports : [];
  const options = new Map((term ? matches : ports).map(port => [port.id, port.name]));
  if (selected) options.set(selected, chosenPort?.id === selected ? chosenPort.name :
    ports.find(port => port.id === selected)?.name ?? options.get(selected) ?? selected);

  return <div>
    <label>{t("Search {label} by name", { label: t(label).toLowerCase() })}
      <input type="search" value={query} onChange={event => { setQuery(event.target.value); setError(""); }} />
    </label>
    <label>{t(label)}<select name={name} required={required} value={selected} onChange={event => {
      setSelected(event.target.value);
      setChosenPort(matches.find(port => port.id === event.target.value));
    }}>
      <option value="">{t("Choose a port")}</option>
      {[...options].map(([id, portName]) => <option key={id} value={id}>{portName}</option>)}
    </select></label>
    {term && error && <p role="alert">{error}</p>}
    {term && results?.query === term && !matches.length && <p role="status">{t("No ports found.")}</p>}
  </div>;
}

interface EditorProps {
  api: AccountApi;
  offer: Offer | null;
  ports: Port[];
  voyages: Voyage[];
  vessels: Vessel[];
  credentials: Credential[];
  policies: Policy[];
  onSaved: (offer: Offer) => void;
  onPublished: (offer: Offer) => void;
  onFleet: () => void;
}

function OfferEditor({
  api, offer, ports, voyages, vessels, credentials, policies, onSaved, onPublished, onFleet,
}: EditorProps) {
  const { t } = useI18n();
  const { ask, dialog } = useConfirm();
  const [type, setType] = useState<OfferType>(offer?.offer_type ?? "voyage_leg");
  const [mode, setMode] = useState<LegalMode>(offer?.legal_mode ?? "co_navigation");
  const [voyageId, setVoyage] = useState(offer?.voyage_id ?? "");
  const [legId, setLeg] = useState(offer?.voyage_leg_id ?? "");
  const [selectedVessel, setVessel] = useState(offer?.vessel_id ?? "");
  const [selectedCredential, setCredential] = useState(offer?.skipper_credential_id ?? "");
  const [selectedPolicy, setPolicy] = useState(offer?.insurance_policy_id ?? "");
  const [busy, setBusy] = useState(false);
  const [alert, setAlert] = useState("");
  const [saved, setSaved] = useState(false);
  const [published, setPublished] = useState<Offer | null>(null);
  const isLeg = type === "voyage_leg";
  const hasItinerary = isLeg || type === "cabin";
  const modeA = mode === "co_navigation";
  const today = new Date().toISOString().slice(0, 10);
  const vessel = vessels.find(item => item.id === selectedVessel);
  const credential = credentials.find(item => item.id === selectedCredential);
  const vesselPolicies = policies.filter(item => item.vessel_id === selectedVessel);
  const policy = vesselPolicies.find(item => item.id === selectedPolicy);
  const blockers: string[] = [];
  if (!modeA) {
    if (!vessel?.nuc_verified || !vessel.nuc_verified_at) blockers.push(t("Select a vessel with approved NUC evidence."));
    if ((type !== "bareboat" || selectedCredential) && !currentCredential(credential, today)) {
      blockers.push(t("Select an approved, current professional skipper credential."));
    }
    if (!currentPolicy(policy, today)) blockers.push(t("Select approved, active passenger liability insurance for this vessel."));
  }

  const voyage = voyages.find(item => item.id === voyageId);
  const leg = hasItinerary ? voyage?.legs.find(item => item.id === legId) : undefined;
  const availableLegs = voyage?.legs.filter(item => !item.offer_id || item.offer_id === offer?.id) ?? [];
  const portName = (id: string) => ports.find(port => port.id === id)?.name ?? id;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const action = ((event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null)?.value;
    const text = (key: string) => String(form.get(key) ?? "").trim();
    const patch: Omit<OfferDraft, "offer_type"> = {
      legal_mode: mode,
      title: text("title"),
      description: text("description") || null,
      origin_port_id: leg?.origin_port_id ?? (text("origin") || null),
      dest_port_id: leg?.dest_port_id ?? (isLeg ? text("destination") || null : null),
      voyage_id: isLeg || leg ? voyageId || null : null,
      voyage_leg_id: leg?.id ?? null,
      base_amount_cents: Number(text("amount")),
      daily_cost_cap_per_person_cents: modeA ? Number(text("cap")) : null,
      skipper_equal_share: modeA && form.has("share"),
      zero_profit_acknowledged: modeA && form.has("zeroProfit"),
      deposit_amount_cents: modeA || !text("deposit") ? null : Number(text("deposit")),
      vessel_id: modeA ? null : selectedVessel || null,
      skipper_credential_id: modeA ? null : selectedCredential || null,
      insurance_policy_id: modeA ? null : selectedPolicy || null,
    };
    const run = async () => {
    setBusy(true);
    setAlert("");
    setSaved(false);
    try {
      const draft = offer ? await api.updateDraft(offer.id, patch) :
        await api.createDraft({ ...patch, offer_type: type });
      onSaved(draft);
      setSaved(true);
      if (action === "publish") {
        const active = await api.publish(draft.id);
        onSaved(active);
        setPublished(active);
      }
    } catch (error) {
      setAlert(messageFor(error));
    } finally {
      setBusy(false);
    }
    };
    if (action === "publish") {
      ask({ action: "Publish offer", offerTitle: patch.title, mode, simulation: false, onConfirm: () => void run() });
    } else {
      void run();
    }
  }

  if (published || offer?.is_active) {
    const active = published ?? offer!;
    return <section className="work-panel">
      <h3>{active.title}</h3>
      <p role="status">{t("Offer published.")}</p>
      <div className="actions">
        <button onClick={() => onPublished(active)}>{t("View published offer")}</button>
        <button className="secondary" disabled={busy} onClick={async () => {
          setBusy(true);
          setAlert("");
          try {
            const inactive = await api.unpublish(active.id);
            setPublished(null);
            setSaved(false);
            onSaved(inactive);
          } catch (error) {
            setAlert(messageFor(error));
          } finally {
            setBusy(false);
          }
        }}>{t("Unpublish")}</button>
      </div>
      {alert && <p role="alert" className="error">{alert}</p>}
    </section>;
  }

  return <section className="work-panel">
    <h3>{offer ? t("Edit offer draft") : t("New offer")}</h3>
    <form className="work-form" onSubmit={submit}>
      <fieldset>
        <legend>{t("Listing")}</legend>
        <div className="work-fields">
          <label>{t("filters.type")}<select value={type} disabled={Boolean(offer)} onChange={event => {
            const next = event.target.value as OfferType;
            setType(next);
            if (next !== "voyage_leg") setMode("commercial_charter");
            if (next === "bareboat") setCredential("");
          }}>
            {(["bareboat", "skippered_charter", "cabin", "voyage_leg"] as const).map(value =>
              <option key={value} value={value}>{t(`offerType.${value}`)}</option>)}
          </select></label>
          <label>{t("filters.mode")}<select value={mode} disabled={!isLeg || Boolean(offer?.published_at)}
            onChange={event => setMode(event.target.value as LegalMode)}>
            {isLeg && <option value="co_navigation">{t("legalMode.co_navigation")}</option>}
            <option value="commercial_charter">{t("legalMode.commercial_charter")}</option>
          </select></label>
          <label>{t("Offer title")}<input name="title" required maxLength={512} defaultValue={offer?.title} /></label>
          <label>{t("Description")}<textarea name="description" defaultValue={offer?.description ?? ""} rows={2} /></label>
        </div>
      </fieldset>
      <fieldset>
        <legend>{isLeg ? t("Itinerary") : t("Location")}</legend>
        <div className="work-fields">
          {hasItinerary && <>
            <label>{t("Voyage")}<select required={isLeg} value={voyageId} onChange={event => { setVoyage(event.target.value); setLeg(""); }}>
              <option value="">{t("Choose a voyage")}</option>
              {voyages.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
            </select></label>
            {availableLegs.length > 0 && <label>{t("Scheduled leg")}<select value={legId} onChange={event => setLeg(event.target.value)}>
              <option value="">{isLeg ? t("Enter ports manually") : t("Choose a leg for bookable berths")}</option>
              {availableLegs.map(item => <option key={item.id} value={item.id}>
                {portName(item.origin_port_id)} → {portName(item.dest_port_id)}
              </option>)}
            </select></label>}
          </>}
          {leg ? <p>{portName(leg.origin_port_id)} → {portName(leg.dest_port_id)}</p> : <>
            <PortPicker label={isLeg ? "Departure port" : "Home port"} name="origin"
              required={isLeg} initial={offer?.origin_port_id ?? ""} ports={ports} />
            {isLeg && <PortPicker label="Arrival port" name="destination"
              required initial={offer?.dest_port_id ?? ""} ports={ports} />}
          </>}
        </div>
      </fieldset>
      <fieldset>
        <legend>{modeA ? t("Cost sharing") : t("Commercial price")}</legend>
        <div className="work-fields">
          <label>{modeA ? t("Participation amount (EUR cents)") : t("Base price (EUR cents)")}
            <input name="amount" type="number" min={0} max={Number.MAX_SAFE_INTEGER} step={1} required
              defaultValue={offer?.base_amount_cents} />
          </label>
          {modeA ? <>
            <label>{t("Daily cap per person (EUR cents)")}<input name="cap" required type="number" min={1}
              max={Number.MAX_SAFE_INTEGER} step={1} defaultValue={offer?.daily_cost_cap_per_person_cents ?? undefined} /></label>
            <label className="work-check"><input name="share" required type="checkbox" defaultChecked={offer?.skipper_equal_share} />
              {t("The skipper pays an equal share")}</label>
            <label className="work-check"><input name="zeroProfit" required type="checkbox" defaultChecked={offer?.zero_profit_acknowledged} />
              {t("Participation covers shared costs with zero profit")}</label>
            <p className="meta">{t("Mode A is strict cost sharing with zero profit. For an unscheduled leg, the participation amount is limited to one daily cap.")}</p>
          </> : <label>{t("Deposit (EUR cents, optional)")}<input name="deposit" type="number" min={0}
            max={Number.MAX_SAFE_INTEGER} step={1} defaultValue={offer?.deposit_amount_cents ?? undefined} /></label>}
        </div>
      </fieldset>
      {!modeA && <fieldset>
        <legend>{t("Commercial compliance")}</legend>
        <div className="work-fields">
          <label>{t("Vessel")}<select value={selectedVessel} onChange={event => { setVessel(event.target.value); setPolicy(""); }}>
            <option value="">{t("Choose a vessel")}</option>
            {vessels.map(item => <option key={item.id} value={item.id}>
              {item.name} · {item.nuc_verified ? t("NUC verified") : t("NUC pending")}
            </option>)}
          </select></label>
          {type !== "bareboat" && <label>{t("Professional skipper credential")}<select value={selectedCredential}
            onChange={event => setCredential(event.target.value)}>
            <option value="">{t("Choose a credential")}</option>
            {credentials.map(item => <option key={item.id} value={item.id}>
              {t(credentialLabels[item.credential_type])} · {item.reference_number} · {currentCredential(item, today) ? t("Current") : t("Unverified or outside validity")}
            </option>)}
          </select></label>}
          <label>{t("Passenger liability insurance")}<select value={selectedPolicy} onChange={event => setPolicy(event.target.value)}>
            <option value="">{t("Choose a policy")}</option>
            {vesselPolicies.map(item => <option key={item.id} value={item.id}>
              {item.provider} · {item.policy_number} · {currentPolicy(item, today) ? t("Active") : t("Unverified or outside validity")}
            </option>)}
          </select></label>
        </div>
        {blockers.length > 0 && <div className="compliance-blockers" aria-live="polite">
          <strong>{t("Before you can publish")}</strong>
          <ul>{blockers.map(blocker => <li key={blocker}>{blocker}</li>)}</ul>
          <button type="button" className="secondary" onClick={onFleet}>{t("Manage compliance evidence")}</button>
        </div>}
      </fieldset>}
      <div className="actions">
        <button type="submit" value="draft" className="secondary" disabled={busy}>{t("Save draft")}</button>
        <button type="submit" value="publish" disabled={busy}>{t("Publish offer")}</button>
      </div>
      {saved && <p role="status">{t("Draft saved privately.")}</p>}
      {dialog}
      {alert && <p role="alert" className="error">{alert}</p>}
    </form>
  </section>;
}

export function PublishWizard({ api, ports, voyages, onPublished, onChange, onFleet }: {
  api: AccountApi;
  ports: Port[];
  voyages: Voyage[];
  onPublished: (offer: Offer) => void;
  onChange: () => void;
  onFleet: () => void;
}) {
  const { t } = useI18n();
  const load = useCallback(async (signal: AbortSignal) => {
    const [offers, vessels, credentials, policies] = await Promise.all([
      api.offers(signal), api.vessels.list(signal), api.availableCredentials(signal), api.policies.list(signal),
    ]);
    return { offers, vessels, credentials, policies };
  }, [api]);
  const { data, reload, loading, error } = useWorkspaceData(load);
  const [selection, setSelection] = useState<Offer | null>(null);
  const [editorVersion, setEditorVersion] = useState(0);

  function open(offer: Offer | null) {
    setSelection(offer);
    setEditorVersion(version => version + 1);
  }

  return <div className="publish-layout">
    <aside className="work-panel" aria-label={t("Your offers")}>
      <h3>{t("Your offers")}</h3>
      <button className="secondary" onClick={() => open(null)}>{t("New offer")}</button>
      {loading && <p role="status">{t("Loading your offers and fleet…")}</p>}
      {error && <p role="alert" className="error">{error}</p>}
      {error && <button className="secondary" onClick={reload}>{t("Retry offers")}</button>}
      <ul className="work-list offer-drafts">
        {data?.offers.map(offer => <li key={offer.id}>
          <button className="secondary" onClick={() => open(offer)} aria-pressed={offer.id === selection?.id}>
            {offer.title} <span className="meta">{offer.is_active ? t("Published") : offer.published_at ? t("Unpublished") : t("Draft")}</span>
          </button>
        </li>)}
      </ul>
    </aside>
    {data && <OfferEditor key={editorVersion} api={api} offer={selection} ports={ports} voyages={voyages}
      vessels={data.vessels} credentials={data.credentials} policies={data.policies} onFleet={onFleet}
      onSaved={offer => { setSelection(offer); reload(); onChange(); }} onPublished={onPublished} />}
  </div>;
}
