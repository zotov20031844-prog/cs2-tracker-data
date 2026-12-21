import { steamCallback } from "../../_steam.js";
export const onRequestGet = ({ request, env }) => steamCallback(new URL(request.url), env);
