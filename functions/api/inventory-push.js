import { inventoryPush } from "../_steam.js";
export const onRequestPost = ({ request, env }) => inventoryPush(request, env);
