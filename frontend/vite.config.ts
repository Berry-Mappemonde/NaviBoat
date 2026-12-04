import { defineConfig, type Connect, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

const artifact = /^\/(?:agent-manifest\.json|links\.json|site-actions\.js|agent-runtime\.js|agent-mcp\.json|naviboat\.(?:hocon|network\.json)|\.well-known\/nsdeploy(?:-agent)?\.json)$|^\/(?:runtime|bridge)\//;

function publicAgentArtifacts(): Plugin {
  const allowPublic: Connect.NextHandleFunction = (request, response, next) => {
    if (!artifact.test((request.url || "").split("?")[0])) return next();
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
    name: "public-agent-artifacts",
    configureServer(server) { server.middlewares.use(allowPublic); },
    configurePreviewServer(server) { server.middlewares.use(allowPublic); },
  };
}

export default defineConfig({
  plugins: [react(), publicAgentArtifacts()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: process.env.NAVIBOAT_API_TARGET || "http://127.0.0.1:8000",
        changeOrigin: true,
        configure(proxy) {
          proxy.on("proxyReq", (upstream, request) => {
            if (!request.url?.startsWith("/api/agent/llm")) return;
            // The LLM gateway uses the connected client IP for quotas. Replace any
            // forwarded address supplied by the browser with this connection's IP.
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
