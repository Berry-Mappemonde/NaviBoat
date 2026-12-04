import { useEffect, useState, type FormEvent } from "react";
import { fetchMessages, messagePageSize, sendMessage, type InboxEntry, type MessageContext } from "../api";
import { messageFor } from "../workspace";
import { Dialog } from "./Dialog";

export interface MessagingTarget {
  context: MessageContext;
  title: string;
}

function ConversationList({ token, target }: { token: string; target?: MessagingTarget }) {
  const [threadId, setThreadId] = useState<string>();
  const [showInbox, setShowInbox] = useState(!target);
  const [rows, setRows] = useState<InboxEntry[]>([]);
  const [older, setOlder] = useState<InboxEntry[]>([]);
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [paging, setPaging] = useState(false);
  const [more, setMore] = useState(false);
  const [body, setBody] = useState("");
  const [sending, setSending] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    void fetchMessages(token, showInbox ? undefined : threadId, undefined, controller.signal).then(
      entries => {
        if (controller.signal.aborted) return;
        if (!showInbox && !threadId && target) {
          const { context } = target;
          const existing = entries.find(entry => "booking_id" in context
            ? entry.booking_id === context.booking_id
            : entry.booking_id === null && entry.offer_id === context.offer_id);
          if (existing) {
            setThreadId(existing.thread_id);
            return;
          }
        }
        setRows(entries);
        setMore(entries.length === messagePageSize);
        setLoading(false);
      },
      reason => {
        if (controller.signal.aborted) return;
        setError(messageFor(reason));
        setLoading(false);
      },
    );
    return () => controller.abort();
  }, [token, threadId, showInbox, target, revision]);

  function showThread(id?: string) {
    setError("");
    setLoading(true);
    setRows([]);
    setOlder([]);
    setBody("");
    setThreadId(id);
    setShowInbox(!id);
  }

  async function loadOlder() {
    const lastRow = older.at(-1) ?? rows.at(-1);
    if (!lastRow) return;
    setPaging(true);
    setError("");
    try {
      const page = await fetchMessages(token, showInbox ? undefined : threadId, lastRow.id);
      setOlder(prev => [...prev, ...page]);
      setMore(page.length === messagePageSize);
    } catch (reason) {
      setError(messageFor(reason));
    } finally {
      setPaging(false);
    }
  }

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const context = threadId ? { thread_id: threadId } : target?.context;
    if (!context || !body.trim() || sending) return;
    setSending(true);
    setError("");
    try {
      const result = await sendMessage(token, context, body);
      setBody("");
      if (threadId !== result.thread_id) showThread(result.thread_id);
      else {
        setOlder([]);
        setRevision(value => value + 1);
      }
    } catch (reason) {
      setError(messageFor(reason));
    } finally {
      setSending(false);
    }
  }

  const entries = [...rows, ...older];
  const canCompose = !showInbox && Boolean(threadId || target);
  const showHistory = !showInbox && Boolean(threadId);
  return (
    <>
      <div className="actions">
        {!showInbox && <button className="secondary" type="button" disabled={paging || sending}
          onClick={() => showThread()}>All conversations</button>}
        <button className="secondary" type="button" disabled={loading || paging || sending}
          onClick={() => { setError(""); setOlder([]); setLoading(true); setRevision(value => value + 1); }}>Refresh messages</button>
      </div>
      {loading && <p role="status">Loading messages…</p>}
      {error && <p role="alert" className="error">{error}</p>}
      {showInbox && (
        entries.length ? <ul className="p7-inbox">{entries.map(entry =>
          <li key={entry.thread_id}>
            <button type="button" className="secondary" disabled={paging}
              onClick={() => showThread(entry.thread_id)}>
              <strong>{entry.counterpart_name}</strong> · {entry.offer_title}
              <span>{entry.booking_id ? "Booking" : "Offer enquiry"} · {entry.body}</span>
            </button>
          </li>
        )}</ul> : !loading && <p>No conversations yet. Open an offer or booking to start one.</p>
      )}
      {!showInbox && <h3>{rows[0] ? `${rows[0].counterpart_name} · ${rows[0].offer_title}` : target?.title}</h3>}
      {(showInbox || showHistory) && more && <button type="button" className="secondary" disabled={paging || loading || sending}
        onClick={() => void loadOlder()}>{showInbox ? "More conversations" : "Older messages"}</button>}
      {showHistory && <ol className="p7-messages" aria-label="Conversation messages">
        {[...entries].reverse().map(message => <li key={message.id} data-mine={message.sent_by_you}>
          <p className="meta"><strong>{message.sent_by_you ? "You" : message.counterpart_name}</strong>
            {" · "}<time dateTime={message.created_at}>{new Date(message.created_at).toLocaleString()}</time>
          </p>
          <p>{message.body}</p>
        </li>)}
      </ol>}
      {canCompose && <form className="work-form" onSubmit={send}>
        <label>Message<textarea required maxLength={4000} value={body}
          onChange={event => setBody(event.target.value)} /></label>
        <button type="submit" disabled={sending || loading || paging || !body.trim()}>Send message</button>
      </form>}
    </>
  );
}

export function MessagingDrawer({ token, target, onDismiss, onAccount }: {
  token: string | null;
  target?: MessagingTarget;
  onDismiss: () => void;
  onAccount: () => void;
}) {
  return (
    <Dialog title="Messages" onDismiss={onDismiss} drawer>
      <p className="simulation-banner p7-message-notice">
        Keep messages, agreements, and payments on NaviBoat to retain Mode A cost-sharing and Mode B charter protections.
      </p>
      {token ? <ConversationList token={token} target={target} /> :
        <div><p>Sign in to message the other participant.</p>
          <button type="button" onClick={onAccount}>Open account</button></div>}
    </Dialog>
  );
}
