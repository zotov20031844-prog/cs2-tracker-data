import { inventory, json, validId, allowed } from "../../_steam.js";
export async function onRequestGet({ params, request, env, waitUntil }) {
  if (!validId(params.id)) return json({ error: "bad_id" }, 400);
  if (!(await allowed(request, env, params.id))) return json({ error: "auth" }, 401);
  return inventory(params.id, { waitUntil }, env);
}
