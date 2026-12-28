import { Engine, AgentNetwork, parseHocon, validateNetwork } from "./runtime/index.js";
import { registerRemoteActions, reviewActions } from "./runtime/action-transport.js";
import { runAgent } from "./runtime/runner.js";
import { ProviderError } from "./runtime/provider-error.js";
import { planningSummary, reviewDemo } from "./site-actions.js";
import { visibleRouterError } from "./router-error.js";

const PUBLISHER = "https://naviboat-api.onrender.com/api/agent/llm";
const BYOK = "https://api.otari.ai/api/v1";
const siteBase = new URL(".", import.meta.url).origin;
let demoOutcomeUnknown = false;

async function peerText(url) {
  const response = await fetch(url, {
    credentials: "omit", redirect: "error", referrerPolicy: "no-referrer",
    signal: AbortSignal.timeout(8000),
  });
  if (!response.ok || !response.body) throw new Error(`Peer artifact unavailable (HTTP ${response.status}).`);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let text = "";
  let bytes = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return text + decoder.decode();
      bytes += value.length;
      if (bytes > 256 * 1024) throw new Error("Peer artifact exceeds the size limit.");
      text += decoder.decode(value, { stream: true });
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
}

function peerAsset(base, path) {
  if (typeof path !== "string" || !path) throw new Error("Peer artifact URL is missing.");
  const url = new URL(path, `${base}/`);
  if (url.origin !== base || url.username || url.password || url.search || url.hash) {
    throw new Error("Peer artifact must be on the approved origin.");
  }
  return url.href;
}

function peerConfig(text, entry) {
  const network = new AgentNetwork(parseHocon(text), entry.name);
  const failure = validateNetwork(network).errors;
  if (failure.length || network.findFrontMan() !== entry.front_man) {
    throw new Error(`Peer network failed validation: ${failure.join("; ") || "front agent mismatch"}`);
  }
  // A peer publishes agents and may expose its own read actions through a bridge.
  // Reject capabilities that could execute code or issue unreviewed network requests.
  for (const agent of network.config.tools) {
    if (agent.class || (agent.tools || []).some(ref => typeof ref !== "string" ||
        !["agent", "internal", "remote"].includes(network.classifyTool(ref).kind))) {
      throw new Error("Peer network declares an unsupported capability.");
    }
  }
  return network;
}

// Keep the reference runtime's SSE decoder and tracing while pinning fetch to one
// router, with no cookies or redirect that could forward a visitor prompt.
async function chat(llm, trace, request, signal) {
  const endpoint = new URL(`${llm.baseUrl}/chat/completions`, siteBase);
  const span = trace.start("model_call", {
    parent: request.parentSpan, origin: request.origin, model: request.model,
    routerHost: endpoint.host, endpoint: endpoint.href,
  });
  try {
    const headers = { "Content-Type": "application/json" };
    if (llm.apiKey) {
      if (endpoint.href !== `${BYOK}/chat/completions`) throw new Error("Visitor router refused.");
      headers.Authorization = `Bearer ${llm.apiKey}`;
    }
    const response = await fetch(endpoint, {
      method: "POST", credentials: "omit", redirect: "error", referrerPolicy: "no-referrer",
      headers, signal, body: JSON.stringify({
        model: request.model, messages: request.messages, stream: true,
        ...(request.tools?.length ? { tools: request.tools, tool_choice: "auto" } : {}),
      }),
    });
    if (!response.ok) {
      const body = await response.text().catch(() => "");
      throw new Error(visibleRouterError(
        llm.publisherFunded,
        response.headers.get("content-type") || "",
        body,
        response.status,
      ));
    }
    if (!response.body) throw new Error("The AI router returned no response body.");
    const routeKind = response.headers.get("X-Nsdeploy-LLM-Route") || "";
    const result = await llm._readSse(response, request.onContentDelta, span, signal);
    if (!result.finishReason || result.finishReason === "length") {
      throw new Error("The AI router returned an incomplete response.");
    }
    trace.end(span, {
      finishReason: result.finishReason,
      routeKind,
      rulesMode: routeKind === "rules",
      respModel: result.model,
    });
    return result;
  } catch (error) {
    const visible = ProviderError.friendly(error, llm.baseUrl);
    trace.fail(span, visible);
    throw visible;
  }
}

class NaviBoatEngine extends Engine {
  async loadTop() {
    const result = await super.loadTop();
    const router = result.manifest.llm_router;
    if (router.base_url !== PUBLISHER || router.byok_router !== BYOK ||
        router.base_url === router.byok_router ||
        router.publisher_funded !== true || router.mock === true) {
      throw new Error("NaviBoat’s assistant router configuration is invalid.");
    }
    // Keep the approval and receipt tied to the action actually executed by the runtime.
    for (const action of this.actions.entries.values()) {
      if (action.name !== "reserve_demo") continue;
      const execute = action.execute;
      action.execute = async (args, context) => {
        try {
          const result = await execute(args, context);
          this.reportOutcome(result);
          return result;
        } catch (error) {
          demoOutcomeUnknown = true;
          this.reportOutcome({ ok: false, reason: error.message,
            request_id: context.requestId });
          throw error;
        }
      };
    }
    return result;
  }

  _makeCtx(options) {
    const ctx = super._makeCtx(options);
    const llm = ctx.llm;
    ctx.llm = {
      baseUrl: llm.baseUrl,
      chat: async request => {
        const remaining = options.composition.deadline - Date.now();
        if (remaining <= 0) throw new Error("The assistant query deadline was reached.");
        const deadline = AbortSignal.timeout(Math.min(remaining, 35000));
        const signal = request.signal ? AbortSignal.any([deadline, request.signal]) : deadline;
        return chat(llm, this.trace, request, signal);
      },
    };
    return ctx;
  }

  async requestConsent(info) {
    const origins = this.top.manifest.allowed_peers || [];
    if (info.kind !== "network" || !origins.includes(`https://${info.peerOrigin}`)) {
      throw new Error(`Peer policy refused ${info.peerOrigin}.`);
    }
    if (info.requestText.length > 140 || (this.byokKey && info.requestText.includes(this.byokKey))) {
      throw new Error("Peer requests must contain only a short public question.");
    }
    return super.requestConsent(info);
  }

  async resolveLink() {
    throw new Error("Peer policy refuses unlisted links.");
  }

  async resolveMcp() {
    throw new Error("Peer policy refuses external tool services.");
  }

  async resolveRemote(ref, chain, parentSpan, sourceManifest) {
    const target = new URL(ref, siteBase);
    const base = target.origin;
    const name = target.pathname.slice(1);
    this.registry.checkCycle(chain, base, name);
    const approved = this.top.manifest.peer_policy?.allowed_peers || {};
    if (sourceManifest !== this.top.manifest || approved[name] !== target.href ||
        !this.top.manifest.allowed_peers.includes(base)) {
      throw new Error(`Peer policy refused ${target.href}.`);
    }

    const cached = this.registry.get(base, name);
    if (cached) return cached;
    const span = this.trace.start("remote_fetch", { parent: parentSpan, peerOrigin: base, network: name });
    try {
      const manifest = JSON.parse(await peerText(`${base}/agent-manifest.json`));
      const matches = manifest.networks?.filter(entry => entry.name === name);
      if (matches?.length !== 1) throw new Error(`Expected one published peer network named ${name}.`);
      const entry = matches[0];
      const network = peerConfig(await peerText(peerAsset(base, entry.hocon)), entry);
      if (manifest.actions?.bridge) {
        const url = peerAsset(base, manifest.actions.bridge);
        if (new URL(url).pathname !== "/bridge/action-bridge.html") {
          throw new Error("Peer action bridge is outside the approved path.");
        }
        await peerText(url);
        await registerRemoteActions(this.actions, { base, network: name }, manifest);
        for (const [key, action] of this.actions.entries) {
          if (action.base !== base) continue;
          // The partner's dated legs are obsolete. Keep NaviBoat's local planning route available.
          const datedLegs = name === "naviguide_partner" &&
            (action.name === "list_voyage_legs" || action.name === "get_voyage_leg");
          if (action.effect !== "read" || datedLegs) this.actions.entries.delete(key);
          else if (name === "naviguide_partner" && action.name === "get_voyage_summary") {
            const execute = action.execute;
            action.execute = async (args, context) =>
              planningSummary(await execute(args, context), context.signal);
          }
        }
      }
      const session = {
        invoke: async ({ user_message }, { parentSpan, chain, composition }) => {
          const hop = [...chain, `${base}::${name}`];
          const ctx = this._makeCtx({
            network, base, manifest, llm: this.top.llm,
            slyData: {}, history: [], chain: hop, composition, isTop: false,
          });
          const result = await runAgent(ctx, entry.front_man, user_message.text, parentSpan, hop);
          return { text: result.text };
        },
      };
      this.registry.set(base, name, session);
      this.trace.end(span);
      return session;
    } catch (error) {
      this.trace.fail(span, error);
      throw error;
    }
  }
}

export function createAssistant({ key, model, confirmPeer, reportOutcome, reportIssue = () => {} }) {
  // Use an in-memory setup, never boot() or the runtime's persistent BYOK profile UI.
  const engine = new NaviBoatEngine({ originUrl: siteBase, byokKey: key,
    modelOverride: key ? model : "" });
  engine.onConsent = async info => await confirmPeer?.(info) === "allow" ? "allow" : "decline";
  engine.reportOutcome = reportOutcome;
  engine.lastRoute = "";
  engine.trace.addEventListener("event", ({ detail }) => {
    if (detail.kind === "model_call" && detail.routeKind) engine.lastRoute = detail.routeKind;
    if (detail.kind === "composition_skip" || detail.error?.startsWith("composition cycle")) {
      reportIssue("Composition cycle refused. That network was already visited in this request.");
    } else if (detail.kind === "composition_limit") {
      reportIssue(`Composition budget reached: ${detail.reason}.`);
    }
  });
  engine.onActionConfirm = async items => {
    const [item] = items;
    if (items.length !== 1 || item.origin !== siteBase || item.action !== "reserve_demo") {
      throw new Error("Only one NaviBoat demo reservation can be reviewed at a time.");
    }
    if (demoOutcomeUnknown) throw new Error("A demo reservation has an unknown outcome. Check NaviBoat first.");
    const review = await reviewDemo(item.arguments);
    if (!review.ok) throw new Error(review.reason);
    return reviewActions([{
      ...item,
      description: `${review.title} · ${review.price.total_amount_cents} EUR cents. Simulated reservation. No payment.`,
    }], "Review demo reservation");
  };
  return engine;
}
