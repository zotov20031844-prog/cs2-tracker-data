import { appInventory } from "../_applink.js";
export const onRequest = ({ request, env }) => appInventory(request, env);
