import { defineConfig, type Connect, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import policy from "./http-policy.json";

const artifact = /^\/(?:agent-manifest\.json|links\.json|site-actions\.js|agent-runtime\.js|agent-mcp\.json|naviboat\.(?:hocon|network\.json)|\.well-known\/nsdeploy(?:-agent)?\.json)$|^\/(?:runtime|bridge)\//;

function securityPolicy(): Plugin {
  const setPolicy = (development: boolean): Connect.NextHandleFunction => (request, response, next) => {
    const path = (request.url || "").split("?")[0];
    if (path === "/api" || path.startsWith("/api/")) return next();
    let csp = policy.page;
    if (path === "/bridge/action-bridge.html") csp = policy.bridge;
    else if (path === "/runtime/sandbox-worker.js") csp = policy.worker;
    else if (development) {
      csp = csp.replace("script-src 'self'", "script-src 'self' 'unsafe-inline'")
        .replace("connect-src 'self'", "connect-src 'self' ws: wss:");
    }
    for (const [name, value] of Object.entries(policy.headers)) response.setHeader(name, value);
    response.setHeader("Content-Security-Policy", csp);

    if (!artifact.test(path)) return next();
    response.setHeader("Access-Control-Allow-Origin", "*");
    response.setHeader("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS");
    response.setHeader("Access-Control-Allow-Headers", "*");
    if (request.method === "OPTIONS") {
      response.statusCode = 204;
      return response.end();
    }
    next();
  };
  return {
    name: "security-policy",
    configureServer(server) { server.middlewares.use(setPolicy(true)); },
    configurePreviewServer(server) { server.middlewares.use(setPolicy(false)); },
  };
}

export default defineConfig({
  plugins: [react(), securityPolicy()],
  server: {
    // Vite's default CORS middleware can replace "*" with the requesting localhost origin
    // on GET after our artifact middleware has already answered OPTIONS. Preview inherits this.
    cors: false,
    port: 5173,
    proxy: {
      "/api": {
        target: process.env.NAVIBOAT_API_TARGET || "http://127.0.0.1:8000",
        changeOrigin: true,
        configure(proxy) {
          proxy.on("proxyReq", (upstream, request) => {
            // Both API rate limits use the peer address supplied by the trusted proxy.
            upstream.removeHeader("X-Forwarded-For");
            if (request.socket.remoteAddress) {
              upstream.setHeader("X-Forwarded-For", request.socket.remoteAddress);
            }
          });
        },
      },
    },
  },
});
