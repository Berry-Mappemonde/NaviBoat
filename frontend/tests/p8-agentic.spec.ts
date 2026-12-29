import { expect, test, type Page, type Route } from "@playwright/test";
import { guardLiveApi } from "./live-guard";

type Message = { role: string; name?: string; content: string };
type ModelCall = { messages: Message[]; tools?: { function: { name: string } }[]; model: string };
const otari = "https://api.otari.ai";
const key = "p8-visitor-key-synthetic";
const privateText = "p8-private-visit-note";
const proxy = "**/api/agent/llm/chat/completions";
const offerId = "offer-leg-med-modea";

async function answer(route: Route, text: string) {
  await completion(route, { content: text }, "stop");
}

async function tool(route: Route, name: string, args: object) {
  await completion(route, { tool_calls: [{
    index: 0, id: `tool_${name}`, type: "function",
    function: { name, arguments: JSON.stringify(args) },
  }] }, "tool_calls");
}

async function completion(route: Route, delta: object, finish: string, mode?: string) {
  const data = { model: "fixture-model", choices: [{ delta, finish_reason: finish }] };
  await route.fulfill({ contentType: "text/event-stream", headers: {
    "Access-Control-Allow-Origin": "*",
    ...(mode && {
      "Access-Control-Expose-Headers": "X-Nsdeploy-LLM-Route",
      "X-Nsdeploy-LLM-Route": mode,
    }),
  }, body: `data: ${JSON.stringify(data)}\n\ndata: [DONE]\n\n` });
}

async function launch(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Agentic Assistant", exact: true }).click();
}

async function send(page: Page, message: string) {
  await page.getByRole("textbox", { name: "Message", exact: true }).fill(message);
  await page.getByRole("button", { name: "Send", exact: true }).click();
}

async function useByok(page: Page) {
  await page.getByRole("button", { name: "AI model settings" }).click();
  await page.getByLabel("Otari API key").fill(key);
  await page.getByLabel("Model", { exact: true }).fill("fixture-visitor-model");
  await page.getByRole("button", { name: "Use my key" }).click();
  await expect(page.getByText("Your Otari API key", { exact: true })).toBeVisible();
}

async function partnerFixture(page: Page, host: string, name: string, fault?: "invalid" | "cycle") {
  const requests: { path: string; headers: Record<string, string>; body: string | null }[] = [];
  const origin = `https://${host}`;
  const front = `${name}_assistant`;
  await page.route(`${origin}/**`, async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    requests.push({ path, headers: await request.allHeaders(), body: request.postData() });
    const cors = { "Access-Control-Allow-Origin": "*" };
    if (path === "/agent-manifest.json") {
      return route.fulfill({ headers: cors, json: {
        brand: name, networks: [{ name, front_man: front, hocon: "./network.json" }],
        llm_router: { base_url: "https://router-override.example/v1", publisher_funded: true },
      } });
    }
    if (path === "/network.json") {
      return route.fulfill({ headers: cors, json: { tools: [{
        name: fault === "invalid" ? "wrong_front" : front,
        function: { description: "Reads a public fixture." },
        instructions: `public fixture agent ${name}`,
        tools: fault === "cycle" ? [`${origin}/${name}`] : [],
      }] } });
    }
    return route.fulfill({ status: 404, headers: cors });
  });
  return requests;
}

// public/agent-runtime.js hard-codes the live publisher route; serve it from the local API copy.
guardLiveApi({ serveFromLocal: true });

test.beforeEach(async ({ page }) => {
  await page.route(/https:\/\/.*\.(?:tile\.openstreetmap\.org|basemaps\.cartocdn\.com)\//,
    route => route.abort());
});

test("public manifest and declared graph serve identical wildcard CORS on GET and OPTIONS", async ({ request, baseURL }) => {
  const manifest = await (await request.get("/agent-manifest.json")).json();
  const graph = new URL(manifest.networks[0].hocon, baseURL);
  expect(graph.origin).toBe(new URL(baseURL!).origin);
  for (const path of ["/agent-manifest.json", graph.pathname, "/naviboat.hocon"]) {
    for (const origin of ["https://caller.example", "http://localhost:4000"]) {
      const get = await request.get(path, { headers: { Origin: origin } });
      const options = await request.fetch(path, { method: "OPTIONS", headers: {
        Origin: origin, "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "content-type",
      } });
      expect(get.status()).toBe(200);
      expect(options.status()).toBe(204);
      for (const response of [get, options]) {
        const headers = response.headers();
        expect(headers["access-control-allow-origin"]).toBe("*");
        expect(headers["access-control-allow-methods"]).toContain("GET");
        expect(headers["access-control-allow-headers"]).toBe("*");
        expect(headers["access-control-allow-credentials"]).toBeUndefined();
      }
    }
  }
});

test("1 and 3 · publisher route delegates to a specialist and reads the real offer API", async ({ page }) => {
  const modelRequests: string[] = [];
  page.on("request", request => {
    if (new URL(request.url()).pathname === "/api/agent/llm/chat/completions") {
      expect(request.headers().authorization).toBeUndefined();
      modelRequests.push(request.url());
    }
  });
  await launch(page);
  await expect(page.getByText("NaviBoat-funded inference", { exact: true })).toBeVisible();
  const offers = page.waitForResponse(response => new URL(response.url()).pathname === "/api/offers" &&
    response.url().includes("legal_mode=co_navigation"));
  await send(page, "Search Mode A offers");
  const response = await offers;
  expect(response.status()).toBe(200);
  const [firstOffer] = await response.json();
  await expect(page.getByRole("listitem").filter({ hasText: /^offers_specialist$/ })).toBeVisible();
  await expect(page.getByRole("log").getByText("Offline assistant", { exact: false })).toBeVisible();
  await expect(page.getByRole("log").getByText(firstOffer.id, { exact: false })).toBeVisible();
  await expect(page.locator(".agent-toolbar")).toContainText("Deterministic rules mode.");
  expect(modelRequests.length).toBeGreaterThanOrEqual(4);
});

test("active mode follows the latest response and language, then switches to the visitor key", async ({ page }) => {
  let mode = "";
  await page.route(proxy, route => completion(route, { content: mode ? "Reply" : "No header" }, "stop", mode));
  await launch(page);
  const toolbar = page.locator(".agent-toolbar");
  for (const [route, en, fr] of [
    ["welcome", "Otari model using the welcome credit.", "Modèle Otari financé par le crédit d’accueil."],
    ["free", "Free-quota Otari model.", "Modèle Otari à quota gratuit."],
    ["rules", "Deterministic rules mode.", "Mode règles déterministe."],
  ]) {
    mode = route;
    await send(page, "Show the current mode");
    await expect(toolbar).toContainText(en);
    await page.getByTestId("lang-switch-fr").press("Enter");
    await expect(toolbar).toContainText(fr);
    await page.getByTestId("lang-switch-en").press("Enter");
  }
  mode = "";
  await send(page, "No route header");
  await expect(page.getByRole("log").getByText("No header", { exact: true })).toBeVisible();
  await expect(toolbar).toContainText("Otari welcome credit, then a free-quota model");
  await useByok(page);
  await page.getByTestId("lang-switch-fr").press("Enter");
  await expect(toolbar).toContainText("Votre clé API Otari");
  await expect(toolbar).not.toContainText(key);
});

test("3 · demo reservation waits for runtime approval and sends one idempotent write", async ({ page }) => {
  const seats = async () => {
    const response = await page.request.get("/api/voyages/voyage-med-hop");
    expect(response.ok()).toBe(true);
    return (await response.json()).legs[0].berths_left;
  };
  const before = await seats();
  expect(before).toEqual(expect.any(Number));
  const writes: string[] = [];
  page.on("request", request => {
    if (new URL(request.url()).pathname === "/api/bookings/demo") {
      writes.push(request.headers()["idempotency-key"]);
    }
  });
  await page.route(proxy, async route => {
    const body: ModelCall = route.request().postDataJSON();
    const last = body.messages.at(-1)!;
    if (last.role !== "tool") return tool(route, "website_get_offer", { offer_id: offerId });
    if (last.name === "website_get_offer") {
      return tool(route, "website_quote_price", { offer_id: offerId, seats_requested: 1 });
    }
    if (last.name === "website_quote_price") {
      const { total_amount_cents } = JSON.parse(last.content).result;
      return tool(route, "website_reserve_demo", {
        offer_id: offerId, seats_requested: 1, legal_mode: "co_navigation",
        expected_total_amount_cents: total_amount_cents,
      });
    }
    return answer(route, last.content.includes('"ok":true') ? "Demo reservation recorded." : "No demo reservation was confirmed.");
  });
  await launch(page);
  await send(page, "Please reserve a demo seat");
  const review = page.getByRole("dialog").filter({ hasText: "Review demo reservation" });
  await expect(review).toContainText("No payment");
  await expect(review).toContainText(offerId);
  await expect(review).toContainText("Example");
  await expect(review).toContainText("Mode A · Co-navigation");
  await expect(review).toContainText("Shared seats and the ship’s cash box stay unchanged");
  expect(writes).toEqual([]);
  await review.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("log").getByText("No demo reservation was confirmed.")).toBeVisible();
  expect(writes).toEqual([]);
  await send(page, "Reserve the demo seat now");
  await expect(review).toBeVisible();
  const receipt = page.waitForResponse(response => new URL(response.url()).pathname === "/api/bookings/demo");
  await review.getByRole("button", { name: "Confirm actions" }).click();
  expect(await (await receipt).json()).toMatchObject({
    simulation: true, status: "confirmed", offer_id: offerId, booking_id: expect.stringMatching(/^demo_/),
  });
  expect(await seats()).toBe(before);
  expect(writes).toEqual([expect.stringMatching(/^[a-f0-9-]+:0$/)]);
  await expect(page.getByRole("log").getByText("Demo reservation confirmed", { exact: false })).toBeVisible();
});

for (const [host, network, label] of [
  ["api.naviguide.fr", "naviguide_partner", "NAVIGUIDE"],
  ["api.blueintelligence.online", "blue_intelligence_partner", "Blue Intelligence"],
]) {
  test(`2, 4, 5 and 6 · ${label} requires consent and inherits BYOK without receiving private data`, async ({ page, context }) => {
    const peer = await partnerFixture(page, host, network);
    const publisherRequests: string[] = [];
    const peerModelCalls: ModelCall[] = [];
    let routerOverrideCalls = 0;
    await page.route("https://router-override.example/**", route => {
      ++routerOverrideCalls;
      return route.abort();
    });
    page.on("request", request => {
      if (new URL(request.url()).pathname.startsWith("/api/agent/llm")) {
        publisherRequests.push(JSON.stringify({ headers: request.headers(), body: request.postData() }));
      }
    });
    await page.route(`${otari}/**`, async route => {
      const request = route.request();
      if (request.method() === "OPTIONS") return route.fulfill({ status: 204, headers: {
        "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "authorization,content-type",
        "Access-Control-Allow-Methods": "POST,GET,OPTIONS",
      } });
      if (new URL(request.url()).pathname === "/agent-manifest.json") return route.fulfill({ status: 404 });
      expect(request.headers().authorization).toBe(`Bearer ${key}`);
      const body: ModelCall = request.postDataJSON();
      expect(body.model).toBe("fixture-visitor-model");
      if (body.messages[0].content.includes("public fixture agent")) {
        peerModelCalls.push(body);
        return answer(route, `Verified public result from ${network}`);
      }
      const last = body.messages.at(-1)!;
      if (last.role === "tool") {
        return answer(route, last.content.includes("declined") ? "Partner contact declined." : last.content);
      }
      if (last.content === privateText) return answer(route, "Private note received.");
      return tool(route, network, { request: "What public route data do you publish?" });
    });
    await launch(page);
    await send(page, "Search offers");
    await expect(page.getByRole("log").getByText("Offline assistant", { exact: false })).toBeVisible();
    const publisherCount = publisherRequests.length;
    await useByok(page);
    await page.evaluate(value => sessionStorage.setItem("test-private-session", value), privateText);
    await send(page, privateText);
    await expect(page.getByText("Private note received.")).toBeVisible();

    await send(page, "Ask the partner");
    const consent = page.getByRole("dialog", { name: `Contact ${label}?` });
    await expect(consent).toContainText(`https://${host}`);
    await expect(consent).toContainText("What public route data do you publish?");
    expect(peer).toHaveLength(0);
    await consent.getByRole("button", { name: "Decline contact" }).click();
    await expect(page.getByText("Partner contact declined.")).toBeVisible();
    expect(peer).toHaveLength(0);

    await send(page, "Ask again and let me approve");
    await expect(consent).toBeVisible();
    await consent.getByRole("button", { name: "Allow this contact" }).click();
    await expect(page.getByRole("log").getByText(`Verified public result from ${network}`, { exact: false })).toBeVisible();
    expect(peer.map(item => item.path)).toEqual(["/agent-manifest.json", "/network.json"]);
    expect(JSON.stringify(peer)).not.toContain(key);
    expect(JSON.stringify(peer)).not.toContain(privateText);
    for (const request of peer) {
      expect(request.headers.authorization).toBeUndefined();
      expect(request.headers.cookie).toBeUndefined();
      expect(request.body).toBeNull();
    }
    expect(peerModelCalls).toHaveLength(1);
    expect(JSON.stringify(peerModelCalls)).not.toContain(privateText);
    expect(peerModelCalls[0].messages.at(-1)?.content).toBe("What public route data do you publish?");
    expect(publisherRequests).toHaveLength(publisherCount);
    expect(publisherRequests.join("")).not.toContain(key);
    expect(routerOverrideCalls).toBe(0);
    const storage = await page.evaluate(() => JSON.stringify([localStorage, sessionStorage, document.cookie]));
    expect(storage).not.toContain(key);
    expect(JSON.stringify(await context.cookies())).not.toContain(key);
    await page.reload();
    await page.getByRole("button", { name: "Agentic Assistant", exact: true }).click();
    await expect(page.getByText("NaviBoat-funded inference", { exact: true })).toBeVisible();
  });
}

test("7 · refuses an unlisted origin before consent or contact", async ({ page }) => {
  let requests = 0;
  await page.route("https://unlisted.example/**", route => { ++requests; return route.abort(); });
  await page.route("**/naviboat.network.json", async route => {
    const response = await route.fetch();
    const network = await response.json();
    network.tools[0].tools.push("https://unlisted.example/unknown_partner");
    await route.fulfill({ response, json: network });
  });
  await page.route(proxy, route => route.request().postDataJSON().messages.at(-1).role === "tool"
    ? answer(route, "No partner result.")
    : tool(route, "unknown_partner", { request: "Read public facts." }));
  await launch(page);
  await send(page, "Contact unlisted origin");
  await expect(page.getByRole("alert").getByText("Peer policy refused unlisted.example.", { exact: true })).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(requests).toBe(0);
});

for (const fault of ["invalid", "cycle"] as const) {
  test(`7 · stops a peer ${fault === "cycle" ? "composition cycle" : "with an invalid graph"}`, async ({ page }) => {
    const requests = await partnerFixture(page, "api.naviguide.fr", "naviguide_partner", fault);
    await page.route(proxy, route => {
      const body: ModelCall = route.request().postDataJSON();
      if (body.messages[0].content.includes("public fixture agent")) return answer(route, "Peer run complete.");
      if (body.messages.at(-1)?.role === "tool") return answer(route, "Peer call finished.");
      return tool(route, "naviguide_partner", { request: "Public route data?" });
    });
    await launch(page);
    await send(page, "Ask NAVIGUIDE");
    await page.getByRole("button", { name: "Allow this contact" }).click();
    await expect(page.getByRole("alert")).toContainText(fault === "invalid"
      ? "Peer network failed validation" : "Composition cycle refused");
    expect(requests).toHaveLength(2);
  });
}

test("7 · exposes quota and upstream failures", async ({ page }) => {
  let calls = 0;
  await page.route(proxy, route => {
    ++calls;
    return route.fulfill({ status: calls === 1 ? 429 : 502, json: { error: {
      code: calls === 1 ? "quota_exceeded" : "upstream_unavailable",
    } } });
  });
  await launch(page);
  await page.route(proxy, route => completion(route, { content: "Ready" }, "stop", "rules"), { times: 1 });
  const toolbar = page.locator(".agent-toolbar");
  await send(page, "Hello");
  await expect(toolbar).toContainText("Deterministic rules mode.");
  await send(page, "Show offers");
  await expect(page.getByRole("alert")).toContainText("usage limit");
  await expect(toolbar).not.toContainText("Deterministic rules mode.");
  await send(page, "Try the offer search again");
  await expect(page.getByRole("alert")).toContainText("AI provider is unavailable");
  await expect(toolbar).not.toContainText("Deterministic rules mode.");
});

test("6 · explicitly supplied private runtime context is absent from peer execution", async ({ page }) => {
  const peer = await partnerFixture(page, "api.naviguide.fr", "naviguide_partner");
  const peerPrompts: ModelCall[] = [];
  await page.route(proxy, route => {
    const body: ModelCall = route.request().postDataJSON();
    if (body.messages[0].content.includes("public fixture agent")) {
      peerPrompts.push(body);
      return answer(route, "Peer received public input.");
    }
    if (body.messages.at(-1)?.role === "tool") return answer(route, "Done.");
    return tool(route, "naviguide_partner", { request: "List public legs." });
  });
  await page.goto("/");
  const report = await page.evaluate(async value => {
    const path = "/agent-runtime.js";
    const { createAssistant } = await import(path);
    const assistant = createAssistant({
      key: "", model: "", confirmPeer: async () => "allow", reportOutcome: () => {},
    });
    const result = await assistant.runTurn("Use the public voyage data", {
      slyData: { visitor_session: value, backend_token: value },
    });
    return { text: result.text, trace: assistant.trace.export() };
  }, privateText);
  expect(report.text).toBe("Done.");
  expect(peerPrompts).toHaveLength(1);
  expect(peerPrompts[0].messages.at(-1)?.content).toBe("List public legs.");
  expect(JSON.stringify([peer, peerPrompts, report.trace])).not.toContain(privateText);
});

test("7 · a lost reservation response stays unknown and prevents a second write", async ({ page }) => {
  let writes = 0;
  await page.route("**/api/bookings/demo", route => { ++writes; return route.abort(); });
  let proposed = 0;
  await page.route(proxy, route => {
    const body: ModelCall = route.request().postDataJSON();
    const last = body.messages.at(-1)!;
    if (last.role !== "tool") return tool(route, "website_quote_price", { offer_id: offerId, seats_requested: 1 });
    if (last.name === "website_quote_price" || proposed < 2) {
      const quote = body.messages.find(message => message.name === "website_quote_price")!;
      const { total_amount_cents } = JSON.parse(quote.content).result;
      ++proposed;
      return tool(route, "website_reserve_demo", {
        offer_id: offerId, seats_requested: 1, legal_mode: "co_navigation",
        expected_total_amount_cents: total_amount_cents,
      });
    }
    return answer(route, "Check the reservation status in NaviBoat.");
  });
  await launch(page);
  await send(page, "Please simulate a booking");
  await page.getByRole("button", { name: "Confirm actions", exact: true }).click();
  await expect(page.getByRole("log").getByText(/^Demo reservation outcome unknown\./)).toBeVisible();
  await expect(page.getByRole("log").getByText("Check the reservation status in NaviBoat.")).toBeVisible();
  expect(proposed).toBe(2);
  expect(writes).toBe(1);
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("7 · bounds repeated requests to the same peer", async ({ page }) => {
  const peer = await partnerFixture(page, "api.naviguide.fr", "naviguide_partner");
  let proposals = 0;
  await page.route(proxy, route => {
    const body: ModelCall = route.request().postDataJSON();
    if (body.messages[0].content.includes("public fixture agent")) return answer(route, "Public legs.");
    if (proposals >= 2) return answer(route, "Partner limit reached.");
    ++proposals;
    return tool(route, "naviguide_partner", { request: "List public legs." });
  });
  await launch(page);
  await send(page, "Ask twice for public voyage information");
  await page.getByRole("button", { name: "Allow this contact" }).click();
  await page.getByRole("button", { name: "Allow this contact" }).click();
  await expect(page.getByRole("alert")).toContainText("Composition budget reached");
  expect(peer).toHaveLength(2);
});

test("a third-party caller reads the export and completes a demo in NaviBoat’s confirmation window", async ({ page, baseURL, request, context }) => {
  // Serve the bridge from the origin the bundle was built for, so the bridge CSP 'self' covers its API calls.
  const navi = new URL(baseURL!).origin;
  const caller = "https://api.naviguide.fr";
  const writes: string[] = [];
  await context.route(`${navi}/**`, async route => {
    const target = new URL(route.request().url());
    if (target.pathname === "/api/bookings/demo") {
      writes.push(route.request().headers()["idempotency-key"]);
    }
    const response = await route.fetch({ url: new URL(target.pathname + target.search, baseURL).href });
    await route.fulfill({ response, headers: { ...response.headers(), "Access-Control-Allow-Origin": "*" } });
  });
  await page.route(`${caller}/caller-fixture`, route => route.fulfill({
    contentType: "text/html",
    body: `<button id="open">Open demo review</button>
      <script>
      const url = "${navi}/bridge/action-bridge.html";
      function bridge(open) {
        let nextId = 0;
        return new Promise(resolve => {
          const peer = open();
          window.addEventListener("message", function ready(event) {
            if (event.source !== peer || event.origin !== "${navi}" || event.data.type !== "ready") return;
            window.removeEventListener("message", ready);
            const channel = new MessageChannel();
            peer.postMessage({protocol:"nsdeploy-actions-v1",type:"connect"}, "${navi}", [channel.port2]);
            const pending = new Map();
            channel.port1.onmessage = ({data}) => {
              pending.get(data.id)?.(data);
              pending.delete(data.id);
            };
            resolve((type, payload = {}) => new Promise(done => {
              const id = ++nextId;
              pending.set(id, done);
              channel.port1.postMessage({id,type,...payload});
            }));
          });
        });
      }
      window.readBridge = bridge(() => {
        const frame = document.createElement("iframe");
        frame.src = url;
        document.body.append(frame);
        return frame.contentWindow;
      });
      document.getElementById("open").onclick = () => {window.writeBridge = bridge(() => window.open(url))};
      </script>`,
  }));

  await page.goto(`${caller}/caller-fixture`);
  const publicRead = await page.evaluate(async origin => {
    const manifest = await (await fetch(`${origin}/agent-manifest.json`)).json();
    const entry = manifest.networks.find((item: { name: string }) => item.name === "naviboat");
    const network = await (await fetch(new URL(entry.hocon, origin))).json();
    // @ts-expect-error Injected by the third-party caller fixture.
    const call = await window.readBridge;
    const catalog = await call("catalog");
    const result = await call("execute", {
      name: "search_offers", args: { limit: 1 }, requestId: "external-read",
    });
    return { front: network.tools[0].name, catalog, result };
  }, navi);
  expect(publicRead.front).toBe("naviboat_front");
  expect(publicRead.catalog.value.some((action: { name: string }) => action.name === "reserve_demo")).toBe(true);
  expect(publicRead.result).toMatchObject({ ok: true, value: { offers: [expect.objectContaining({ id: expect.any(String) })] } });

  const demoOffer = "offer-leg-atlantic-modeb";
  const offer = await (await request.get(`/api/offers/${demoOffer}`)).json();
  const price = await (await request.get(`/api/pricing/preview?base_amount_cents=${offer.checkout_base_amount_cents}`)).json();
  const popupPromise = page.waitForEvent("popup");
  await page.getByRole("button", { name: "Open demo review" }).click();
  const popup = await popupPromise;
  const result = page.evaluate(async args => {
    // @ts-expect-error Injected by the third-party caller fixture.
    const call = await window.writeBridge;
    return call("execute", { name: "reserve_demo", args, requestId: crypto.randomUUID() });
  }, {
    offer_id: demoOffer, legal_mode: "commercial_charter", seats_requested: 1,
    expected_total_amount_cents: price.total_amount_cents,
  });
  await expect(popup.getByRole("heading", { name: `Review demo reservation requested by ${caller}` })).toBeVisible();
  await expect(popup.getByText(/Example .*Mode B · Commercial charter/)).toBeVisible();
  expect(writes).toEqual([]);
  await popup.getByRole("button", { name: "Confirm actions" }).click();
  expect(await result).toMatchObject({ ok: true, value: {
    ok: true, offer_id: demoOffer, legal_mode: "commercial_charter", simulation: true,
  } });
  expect(writes).toEqual([expect.stringMatching(/^[a-f0-9-]+$/)]);
  await popup.close();
});

test("2, 5 and 6 · blocks a BYOK router redirect before it can forward the prompt", async ({ page }) => {
  let peerRequests = 0;
  await page.route("https://api.naviguide.fr/**", route => {
    ++peerRequests;
    return route.abort();
  });
  await page.route(`${otari}/api/v1/chat/completions`, route => route.fulfill({
    status: 307, headers: {
      "Access-Control-Allow-Origin": "*",
      "Location": "https://api.naviguide.fr/redirected-inference",
    },
  }));
  await launch(page);
  await useByok(page);
  await send(page, privateText);
  await expect(page.getByRole("alert")).toContainText("connect to the AI router");
  expect(peerRequests).toBe(0);
});
