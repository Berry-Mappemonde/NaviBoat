import { useI18n, type I18n } from "../i18n/core";
import { useRef, useState, type FormEvent } from "react";
import { Dialog } from "./Dialog";

type Consent = { peerLabel: string; peerOrigin: string; requestText: string };
type ConsentPrompt = Consent & { answer: (decision: "allow" | "decline") => void };
type Outcome = {
  ok: boolean;
  reason?: string;
  booking_id?: string;
  request_id?: string;
  total_amount_cents?: number;
};
type StreamEvent = {
  type: string;
  visibility?: string;
  source?: { agent: string };
  tool?: { name: string };
  error?: string;
  delta?: string;
  result?: { text: string };
};
type Assistant = {
  loadTop(): Promise<unknown>;
  streamTurn(input: string): AsyncIterable<StreamEvent>;
  lastRoute?: string;
};

function ceilingLabel(route: string) {
  if (route === "welcome") return "Otari model using the welcome credit. $0 billed beyond the credit." as const;
  if (route === "rules") return "Deterministic rules mode. $0 billed beyond the Otari welcome credit." as const;
  if (route === "free") return "Free-quota Otari model. $0 billed beyond the welcome credit." as const;
  return "Otari welcome credit, then a free-quota model, then deterministic rules. $0 is billed beyond the credit." as const;
}
type Settings = { key: string; model: string };
type AssistantModule = {
  createAssistant(options: Settings & {
    confirmPeer: (info: Consent) => Promise<"allow" | "decline">;
    reportOutcome: (outcome: Outcome) => void;
    reportIssue: (message: string) => void;
  }): Assistant;
};

const defaults = { key: "", model: "alibaba/qwen3.8-flash" };

function routerError(raw: string, t: I18n["t"]) {
  if (raw.includes("quota_exceeded")) return t("NaviBoat’s assistant usage limit has been reached. Try again after the quota resets.");
  if (raw.includes("upstream_unavailable")) return t("NaviBoat’s AI provider is unavailable. Try again later.");
  return raw;
}

export function AgenticAssistant() {
  const { t, money } = useI18n();
  const [open, setOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [consent, setConsent] = useState<ConsentPrompt>();
  const [mode, setMode] = useState(false);
  const [route, setRoute] = useState("");
  const [busy, setBusy] = useState(false);
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<{ role: string; text: string }[]>([]);
  const [live, setLive] = useState("");
  const [events, setEvents] = useState<string[]>([]);
  const [errors, setErrors] = useState<string[]>([]);
  const [outcome, setOutcome] = useState<Outcome>();
  const engine = useRef<Assistant>();
  const settings = useRef<Settings>(defaults);
  const launcher = useRef<HTMLButtonElement>(null);

  function confirmPeer(info: Consent): Promise<"allow" | "decline"> {
    return new Promise(resolve => {
      const timer = window.setTimeout(() => answer("decline"), 45_000);
      function answer(value: "allow" | "decline") {
        window.clearTimeout(timer);
        setConsent(undefined);
        resolve(value);
      }
      setConsent({ ...info, answer });
    });
  }

  function save(next: Settings) {
    settings.current = next;
    engine.current = undefined;
    setMode(Boolean(next.key));
    setRoute("");
    setMessages([]);
    setLive("");
    setErrors([]);
    setEvents([]);
    setSettingsOpen(false);
  }

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const prompt = input.trim();
    if (busy || !prompt) return;
    setBusy(true);
    setRoute("");
    if (engine.current) engine.current.lastRoute = "";
    setInput("");
    setLive("");
    setEvents([]);
    setErrors([]);
    setMessages(previous => [...previous.slice(-23), { role: "You", text: prompt }]);
    const redact = (value: string) => settings.current.key ?
      value.replaceAll(settings.current.key, "[credential redacted]") : value;
    const addError = (value: string) => {
      const message = routerError(redact(value), t).slice(0, 380);
      setErrors(previous => previous.includes(message) ? previous : [...previous, message]);
    };
    try {
      if (!engine.current) {
        const url = new URL("/agent-runtime.js", window.location.origin).href;
        const runtime: AssistantModule = await import(/* @vite-ignore */ url);
        const candidate = runtime.createAssistant({
          ...settings.current, confirmPeer, reportOutcome: setOutcome, reportIssue: addError,
        });
        await candidate.loadTop();
        engine.current = candidate;
      }
      let streamed = "";
      for await (const entry of engine.current.streamTurn(prompt)) {
        if (entry.type === "agent.started" || entry.type === "tool.started") {
          const name = entry.source?.agent || "";
          const label = entry.tool ? `${name} → ${entry.tool.name}` : name;
          setEvents(previous => previous.includes(label) ? previous : [...previous, label]);
        }
        if (entry.type === "agent.output.delta" && entry.visibility === "user" && entry.delta) {
          streamed += entry.delta;
          setLive(redact(streamed));
        }
        if (entry.error) addError(entry.error);
        if (entry.type === "turn.completed") {
          const answer = entry.result?.text.trim();
          if (answer) {
            setRoute(engine.current?.lastRoute || "");
            setMessages(previous => [...previous.slice(-23), { role: "NaviBoat", text: redact(answer) }]);
          } else {
            addError(t("The assistant reached its step limit or returned no answer."));
          }
        }
      }
    } catch (error) {
      addError(error instanceof Error ? error.message : t("The assistant could not load."));
    } finally {
      setLive("");
      setBusy(false);
    }
  }

  function saveByok(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const key = String(data.get("key") || "").trim();
    const model = String(data.get("model") || "").trim();
    if (key && model) save({ key, model });
  }

  return <>
    <button ref={launcher} className="secondary" type="button" aria-expanded={open}
      aria-controls="naviboat-assistant" onClick={() => setOpen(value => !value)}>{t("Agentic Assistant")}</button>
    <section hidden={!open} id="naviboat-assistant" className="agent-panel" aria-label={t("Agentic Assistant")}>
      <div className="agent-toolbar">
        <div>
          <h2>{t("Agentic Assistant")}</h2>
          <p>{mode ? t("Your Otari API key") : t("NaviBoat-funded inference")}</p>
          {!mode && <p>{t(ceilingLabel(route))}</p>}
        </div>
        <button type="button" className="secondary" aria-haspopup="dialog" disabled={busy}
          onClick={() => setSettingsOpen(true)}>{t("AI model settings")}</button>
        <button type="button" className="secondary" aria-label={t("Close assistant")}
          onClick={() => { setOpen(false); launcher.current?.focus(); }}>{t("common.close")}</button>
      </div>
      <div className="agent-messages" role="log" aria-label={t("Assistant messages")}>
        {messages.length === 0 && <p>{t("Ask about offers, voyage legs, compliance or a simulated reservation.")}</p>}
        {messages.map((message, index) => <div key={index} className="agent-message">
          <strong>{message.role === "You" ? t("You") : message.role}</strong><p>{message.text}</p>
        </div>)}
        {busy && <p role="status">{live || t("Working…")}</p>}
        {errors.map(message => <p key={message} role="alert">{message}</p>)}
        {outcome && <p role={outcome.ok ? "status" : "alert"}>
          {outcome.ok
            ? t("Demo reservation confirmed · {id} · {amount}. No payment.", { id: outcome.booking_id ?? "", amount: money(outcome.total_amount_cents ?? null, "EUR") })
            : [outcome.reason, outcome.request_id && `Request ${outcome.request_id}`].filter(Boolean).join(" ")}
        </p>}
      </div>
      {events.length > 0 && <details className="agent-events" open>
        <summary>{t("Agent activity")}</summary>
        <ul>{events.map(name => <li key={name}>{name}</li>)}</ul>
      </details>}
      <form className="agent-compose" onSubmit={send}>
        <label className="agent-input">{t("Message")}
          <input value={input} onChange={event => setInput(event.target.value)} maxLength={1500} />
        </label>
        <button disabled={busy || !input.trim()}>{t("Send")}</button>
      </form>
    </section>
    {settingsOpen && <Dialog title={t("AI model settings")} onDismiss={() => setSettingsOpen(false)}>
      <p>{t("With BYOK, your browser sends your key only to the Otari router. Closing or reloading this page clears it.")}</p>
      <form className="agent-settings" onSubmit={saveByok} autoComplete="off">
        <label>{t("Router")} <input value="https://api.otari.ai/api/v1" readOnly /></label>
        <label>{t("Model")} <input name="model" defaultValue={settings.current.model} required maxLength={120} /></label>
        <label>{t("Otari API key")} <input name="key" type="password" autoComplete="off"
          required minLength={4} maxLength={2048} /></label>
        <div className="actions">
          <button>{t("Use my key")}</button>
          <button className="secondary" type="button" onClick={() => save(defaults)}>{t("Use NaviBoat-funded inference")}</button>
        </div>
      </form>
    </Dialog>}
    {consent && <Dialog title={t("Contact {peer}?", { peer: consent.peerLabel })} onDismiss={() => consent.answer("decline")}>
      <p>{t("NaviBoat will load this partner’s public network from https://{origin} and run it in this browser using your current inference settings.", { origin: consent.peerOrigin })}</p>
      <blockquote>{consent.requestText}</blockquote>
      <div className="actions">
        <button type="button" onClick={() => consent.answer("allow")}>{t("Allow this contact")}</button>
        <button className="secondary" type="button" onClick={() => consent.answer("decline")}>{t("Decline contact")}</button>
      </div>
    </Dialog>}
  </>;
}
