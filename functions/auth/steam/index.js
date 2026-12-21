import { steamRedirect } from "../../_steam.js";
export const onRequestGet = ({ request }) => steamRedirect(new URL(request.url));
