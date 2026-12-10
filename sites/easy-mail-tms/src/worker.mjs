import { handleMcp } from "./mcp.mjs";
import { handleWorkspaceRequest } from "./workspace.mjs";

const json = (body, status = 200) =>
  Response.json(body, {
    status,
    headers: { "cache-control": "no-store", "x-content-type-options": "nosniff" },
  });

function authenticatedPrincipal(request) {
  const principal = request.headers.get("oai-authenticated-user-id")?.trim();
  return principal && principal.length <= 512 ? principal : null;
}

export default {
  async fetch(request, env = {}) {
    const url = new URL(request.url);
    if (request.method === "GET" && url.pathname === "/health") {
      return json({ status: "ok" });
    }

    if (url.pathname === "/mcp") {
      if (request.method !== "POST") return json({ error: "method_not_allowed" }, 405);
      if (!authenticatedPrincipal(request)) return json({ error: "unauthorized" }, 401);
      return handleMcp(request, env);
    }

    if (url.pathname === "/") {
      if (!authenticatedPrincipal(request)) return json({ error: "unauthorized" }, 401);
      if (request.method !== "GET") return json({ error: "method_not_allowed" }, 405);
      return Response.redirect(new URL("/workspace", url), 302);
    }

    if (url.pathname === "/workspace" || url.pathname.startsWith("/api/")) {
      const principal = authenticatedPrincipal(request);
      if (!principal) return json({ error: "unauthorized" }, 401);
      return handleWorkspaceRequest(request, env, principal);
    }

    return json({ error: "not_found" }, 404);
  },
};
