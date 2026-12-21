import { inventory, json } from "../../_steam.js";
export const onRequestGet = ({ params, waitUntil }) =>
  /^\d{17}$/.test(params.id) ? inventory(params.id, { waitUntil }) : json({ error: "bad_id" }, 400);
