import { json, clearSession } from "../_steam.js";
// Вихід: стираємо cookie сесії. Лише POST, щоб чужий сайт не міг «вийти» за вас посиланням.
export const onRequestPost = ({ request }) => {
  const origin = request.headers.get("origin");
  if (origin && origin !== new URL(request.url).origin) return json({ error: "origin" }, 403);
  return json({ ok: true }, 200, { "set-cookie": clearSession() });
};
