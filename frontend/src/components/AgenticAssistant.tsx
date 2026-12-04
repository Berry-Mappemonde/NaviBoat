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
};
type Settings = { key: string; model: string };
type AssistantModule = {
  createAssistant(options: Settings & {
    confirmPeer: (info: Consent) => Promise<"allow" | "decline">;
    reportOutcome: (outcome: Outcome) => void;
    reportIssue: (message: string) => void;
  }): Assistant;
};

const defaults = { key: "", model: "alibaba/qwen3.8-flash" };

function routerError(raw: string) {
  if (raw.includes("quota_exceeded")) return "NaviBoat’s assistant usage limit has been reached. Try again after the quota resets.";
  if (raw.includes("upstream_unavailable")) return "NaviBoat’s AI provider is unavailable. Try again later.";
  return raw;
}

export function AgenticAssistant() {
  const [open, setOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [consent, setConsent] = useState<ConsentPrompt>();
  const [mode, setMode] = useState(false);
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
    setInput("");
    setLive("");
    setEvents([]);
    setErrors([]);
    setMessages(previous => [...previous.slice(-23), { role: "You", text: prompt }]);
    const redact = (value: string) => settings.current.key ?
      value.replaceAll(settings.current.key, "[credential redacted]") : value;
    const addError = (value: string) => {
      const message = routerError(redact(value)).slice(0, 380);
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
            setMessages(previous => [...previous.slice(-23), { role: "NaviBoat", text: redact(answer) }]);
          } else {
            addError("The assistant reached its step limit or returned no answer.");
          }
        }
      }
    } catch (error) {
      addError(error instanceof Error ? error.message : "The assistant could not load.");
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
      aria-controls="naviboat-assistant" onClick={() => setOpen(value => !value)}>Agentic Assistant</button>
    <section hidden={!open} id="naviboat-assistant" className="agent-panel" aria-label="Agentic Assistant">
      <div className="agent-toolbar">
        <div><h2>Agentic Assistant</h2><p>{mode ? "Your Otari API key" : "NaviBoat-funded inference"}</p></div>
        <button type="button" className="secondary" aria-haspopup="dialog" disabled={busy}
          onClick={() => setSettingsOpen(true)}>AI model settings</button>
        <button type="button" className="secondary" aria-label="Close assistant"
          onClick={() => { setOpen(false); launcher.current?.focus(); }}>Close</button>
      </div>
      <div className="agent-messages" role="log" aria-label="Assistant messages">
        {messages.length === 0 && <p>Ask about offers, voyage legs, compliance or a simulated reservation.</p>}
        {messages.map((message, index) => <div key={index} className="agent-message">
          <strong>{message.role}</strong><p>{message.text}</p>
        </div>)}
        {busy && <p role="status">{live || "Working…"}</p>}
        {errors.map(message => <p key={message} role="alert">{message}</p>)}
        {outcome && <p role={outcome.ok ? "status" : "alert"}>
          {outcome.ok
            ? `Demo reservation confirmed · ${outcome.booking_id} · ${outcome.total_amount_cents} EUR cents. No payment.`
            : [outcome.reason, outcome.request_id && `Request ${outcome.request_id}`].filter(Boolean).join(" ")}
        </p>}
      </div>
      {events.length > 0 && <details className="agent-events" open>
        <summary>Agent activity</summary>
        <ul>{events.map(name => <li key={name}>{name}</li>)}</ul>
      </details>}
      <form className="agent-compose" onSubmit={send}>
        <label className="agent-input">Message
          <input value={input} onChange={event => setInput(event.target.value)} maxLength={1500} />
        </label>
        <button disabled={busy || !input.trim()}>Send</button>
      </form>
    </section>
    {settingsOpen && <Dialog title="AI model settings" onDismiss={() => setSettingsOpen(false)}>
      <p>With BYOK, your browser sends your key only to the Otari router. Closing or reloading this page clears it.</p>
      <form className="agent-settings" onSubmit={saveByok} autoComplete="off">
        <label>Router <input value="https://api.otari.ai/api/v1" readOnly /></label>
        <label>Model <input name="model" defaultValue={settings.current.model} required maxLength={120} /></label>
        <label>Otari API key <input name="key" type="password" autoComplete="off"
          required minLength={4} maxLength={2048} /></label>
        <div className="actions">
          <button>Use my key</button>
          <button className="secondary" type="button" onClick={() => save(defaults)}>Use NaviBoat-funded inference</button>
        </div>
      </form>
    </Dialog>}
    {consent && <Dialog title={`Contact ${consent.peerLabel}?`} onDismiss={() => consent.answer("decline")}>
      <p>NaviBoat will load this partner’s public network from https://{consent.peerOrigin} and run it in this browser using your current inference settings.</p>
      <blockquote>{consent.requestText}</blockquote>
      <div className="actions">
        <button type="button" onClick={() => consent.answer("allow")}>Allow this contact</button>
        <button className="secondary" type="button" onClick={() => consent.answer("decline")}>Decline contact</button>
      </div>
    </Dialog>}
  </>;
}
