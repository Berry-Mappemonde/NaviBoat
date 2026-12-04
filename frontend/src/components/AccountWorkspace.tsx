import { useEffect, useMemo, useState, type FormEvent } from "react";
import {
  accountApi, ApiError, authenticate, getAccount, mayPublish, mayReview,
  type AccountUser, type Offer, type Port, type Voyage,
} from "../api";
import { FleetPanel } from "./FleetPanel";
import { PublishWizard } from "./PublishWizard";
import { ReviewQueue } from "./ReviewQueue";
import { messageFor } from "../workspace";

const SESSION_KEY = "naviboat.session";
type Section = "profile" | "offers" | "review";

function SignIn({ onSignIn }: { onSignIn: (token: string, user: AccountUser) => void }) {
  const [register, setRegister] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const session = await authenticate(
        String(form.get("email")), String(form.get("password")),
        register ? String(form.get("name")) : undefined,
      );
      onSignIn(session.token, session.user);
    } catch (error) {
      setError(messageFor(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="work-panel signin-panel">
      <h2>{register ? "Create a NaviBoat account" : "Sign in to NaviBoat"}</h2>
      <form onSubmit={submit} className="work-form">
        {register && <label>Full name<input name="name" autoComplete="name" required maxLength={256} /></label>}
        <label>Email<input name="email" type="email" autoComplete="username" required /></label>
        <label>Password<input name="password" type="password" required minLength={register ? 8 : undefined}
          autoComplete={register ? "new-password" : "current-password"} /></label>
        {error && <p role="alert" className="error">{error}</p>}
        <div className="actions">
          <button disabled={busy}>{register ? "Create account" : "Sign in"}</button>
          <button type="button" className="secondary" disabled={busy}
            onClick={() => { setRegister(!register); setError(""); }}>
            {register ? "Use an existing account" : "Register as a guest"}
          </button>
        </div>
      </form>
    </section>
  );
}

export function AccountWorkspace({ ports, voyages, onPublished, onChange }: {
  ports: Port[];
  voyages: Voyage[];
  onPublished: (offer: Offer) => void;
  onChange: () => void;
}) {
  const [token, setToken] = useState(() => sessionStorage.getItem(SESSION_KEY));
  const [user, setUser] = useState<AccountUser | null>(null);
  const [section, setSection] = useState<Section>("profile");
  const [sessionError, setSessionError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const api = useMemo(() => token ? accountApi(token) : null, [token]);

  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    void getAccount(token, controller.signal).then(
      current => { if (!controller.signal.aborted) setUser(current); },
      error => {
        if (controller.signal.aborted) return;
        if (error instanceof ApiError && error.status === 401) {
          sessionStorage.removeItem(SESSION_KEY);
          setToken(null);
        } else {
          setSessionError(messageFor(error));
        }
      },
    );
    return () => controller.abort();
  }, [token, attempt]);

  function signOut() {
    sessionStorage.removeItem(SESSION_KEY);
    setUser(null);
    setToken(null);
    setSection("profile");
    setSessionError("");
  }

  if (!token) return <main className="workspace"><SignIn onSignIn={(value, current) => {
    sessionStorage.setItem(SESSION_KEY, value);
    setToken(value);
    setUser(current);
    setSection(mayReview(current) ? "review" : "profile");
  }} /></main>;

  if (!user || !api) return <main className="workspace">
    {sessionError ? <div className="work-panel">
      <p className="error" role="alert">{sessionError}</p>
      <button onClick={() => { setSessionError(""); setAttempt(attempt + 1); }}>Retry account</button>
    </div> : <p role="status">Loading your account…</p>}
  </main>;

  return (
    <main className="workspace">
      <div className="workspace-bar">
        <div>
          <h2>{user.full_name}</h2>
          <p className="meta">{user.role.replace("_", " ")}</p>
        </div>
        <button className="secondary" onClick={signOut}>Sign out</button>
      </div>
      <nav aria-label="Account navigation" className="actions workspace-nav">
        <button className={section === "profile" ? "" : "secondary"} aria-current={section === "profile" ? "page" : undefined}
          onClick={() => setSection("profile")}>Profile &amp; Fleet</button>
        {mayPublish(user) && <button className={section === "offers" ? "" : "secondary"} aria-current={section === "offers" ? "page" : undefined}
          onClick={() => setSection("offers")}>Publish offers</button>}
        {mayReview(user) && <button className={section === "review" ? "" : "secondary"} aria-current={section === "review" ? "page" : undefined}
          onClick={() => setSection("review")}>Review queue</button>}
      </nav>
      {section === "profile" && <FleetPanel api={api} fleetEnabled={mayPublish(user)} />}
      {section === "offers" && mayPublish(user) && <PublishWizard api={api} ports={ports} voyages={voyages}
        onPublished={onPublished} onChange={onChange} onFleet={() => setSection("profile")} />}
      {section === "review" && mayReview(user) && <ReviewQueue api={api} />}
    </main>
  );
}
