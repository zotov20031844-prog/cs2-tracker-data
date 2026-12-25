// CS2 Tracker — запасна адреса на Cloudflare Workers. Основна — cs2tracker.pages.dev (functions/).
// Логіка спільна: functions/_steam.js.
import { json, steamRedirect, steamCallback, inventoryPush, profile, validId, allowed, clearSession } from "../functions/_steam.js";
import { appLink, appInventory, inventoryFull } from "../functions/_applink.js";

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    try {
      if (url.pathname === "/auth/steam") return steamRedirect(url);
      if (url.pathname === "/auth/steam/callback") return await steamCallback(url, env);
      if (url.pathname === "/auth/logout" && request.method === "POST") {
        const origin = request.headers.get("origin");
        if (origin && origin !== url.origin) return json({ error: "origin" }, 403);
        return json({ ok: true }, 200, { "set-cookie": clearSession() });
      }
      if (url.pathname === "/api/inventory-push" && request.method === "POST") return await inventoryPush(request, env);
      if (url.pathname === "/api/app-link") return await appLink(request, env);
      if (url.pathname === "/api/app-inventory") return await appInventory(request, env);
      let m = url.pathname.match(/^\/api\/(inventory|profile)\/(\d+)$/);
      if (m) {
        if (request.method !== "GET") return json({ error: "method" }, 405);
        if (!validId(m[2])) return json({ error: "bad_id" }, 400);
        if (!(await allowed(request, env, m[2]))) return json({ error: "auth" }, 401);
        return m[1] === "inventory" ? await inventoryFull(m[2], ctx, env) : await profile(m[2], ctx);
      }
      if (url.pathname === "/api/health") return json({ ok: true });
      if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/auth/")) return json({ error: "not_found" }, 404);
    } catch {
      return json({ error: "server" }, 500);
    }
    return env.ASSETS.fetch(request);
  },
};
