import { steamCallback } from "../../_steam.js";
export const onRequestGet = ({ request }) => steamCallback(new URL(request.url));
