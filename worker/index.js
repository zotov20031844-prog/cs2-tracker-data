// CS2 Tracker — запасна адреса на Cloudflare Workers. Основна — cs2tracker.pages.dev (functions/).
// Логіка спільна: functions/_steam.js.
import { json, steamRedirect, steamCallback, inventory, profile } from "../functions/_steam.js";

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    try {
      if (url.pathname === "/auth/steam") return steamRedirect(url);
      if (url.pathname === "/auth/steam/callback") return await steamCallback(url);
      let m = url.pathname.match(/^\/api\/inventory\/(\d{17})$/);
      if (m) return await inventory(m[1], ctx);
      m = url.pathname.match(/^\/api\/profile\/(\d{17})$/);
      if (m) return await profile(m[1], ctx);
      if (url.pathname === "/api/health") return json({ ok: true });
    } catch (e) {
      return json({ error: "server", message: String(e && e.message || e) }, 500);
    }
    return env.ASSETS.fetch(request);
  },
};
