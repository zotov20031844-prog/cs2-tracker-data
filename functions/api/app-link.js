import { appLink } from "../_applink.js";
export const onRequest = ({ request, env }) => appLink(request, env);
