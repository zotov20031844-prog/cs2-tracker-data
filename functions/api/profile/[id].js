import { profile, json } from "../../_steam.js";
export const onRequestGet = ({ params, waitUntil }) =>
  /^\d{17}$/.test(params.id) ? profile(params.id, { waitUntil }) : json({ error: "bad_id" }, 400);
