"""Одноразова перевірка: які маркети віддають ціни без ключа."""
import json, requests

NAME = "AK-47 | Redline (Field-Tested)"
Q = requests.utils.quote(NAME)
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
     "Accept": "application/json", "Accept-Encoding": "gzip, deflate, br"}
URLS = {
 "csgotm_ci": "https://market.csgo.com/api/v2/prices/class_instance/USD.json",
 "waxpeer": "https://api.waxpeer.com/v1/prices?game=csgo&minified=0",
 "lis_csgo": "https://lis-skins.com/market_export_json/csgo.json",
 "lis_full": "https://lis-skins.com/market_export_json/api_csgo_full.json",
 "lootfarm": "https://loot.farm/fullprice.json",
 "white": "https://api.white.market/export/v1/prices/730.json",
 "bitskins": "https://api.bitskins.com/market/insell/730",
 "dm_items": f"https://api.dmarket.com/exchange/v1/market/items?gameId=a8db&limit=3&currency=USD&title={Q}",
 "dm_aggr": f"https://api.dmarket.com/price-aggregator/v1/aggregated-prices?Titles={Q}&Limit=10",
 "dm_lastsales": f"https://api.dmarket.com/trade-aggregator/v1/last-sales?gameId=a8db&title={Q}&limit=5",
 "dm_graph": f"https://api.dmarket.com/trade-aggregator/v1/avg-sales-graph?gameId=a8db&title={Q}&period=1Y",
 "csfloat_list": f"https://csfloat.com/api/v1/listings?market_hash_name={Q}&limit=3",
 "csfloat_graph": f"https://csfloat.com/api/v1/history/{Q}/graph",
 "csfloat_sales": f"https://csfloat.com/api/v1/history/{Q}/sales",
 "buff": "https://buff.163.com/api/market/goods?game=csgo&page_num=1",
 "tradeit": "https://tradeit.gg/api/v2/inventory/data?gameId=730&offset=0&limit=3",
 "ct_v6": "https://prices.csgotrader.app/latest/prices_v6.json",
 "ct_buff": "https://prices.csgotrader.app/latest/buff163.json",
 "ct_csmoney": "https://prices.csgotrader.app/latest/csmoney.json",
 "ct_youpin": "https://prices.csgotrader.app/latest/youpin.json",
 "ct_lootfarm": "https://prices.csgotrader.app/latest/lootfarm.json",
 "ct_csgotm": "https://prices.csgotrader.app/latest/csgotm.json",
 "ct_empire": "https://prices.csgotrader.app/latest/csgoempire.json",
 "ct_old": "https://prices.csgotrader.app/2025-12-01/prices_v6.json",
 "skinport": "https://api.skinport.com/v1/items?app_id=730&currency=USD",
}

def sample(data):
    if isinstance(data, dict):
        if NAME in data:
            return {NAME: data[NAME]}
        for k in ("items", "data", "objects", "list", "Items"):
            if k in data:
                return {"keys": list(data)[:10], k: sample(data[k])}
        return {"keys": list(data)[:10], "first": next(iter(data.items()), None)}
    if isinstance(data, list):
        for x in data:
            if isinstance(x, dict) and NAME in json.dumps(x, ensure_ascii=False):
                return {"len": len(data), "match": x}
        return {"len": len(data), "first": data[0] if data else None}
    return data

for key, url in URLS.items():
    try:
        r = requests.get(url, headers=H, timeout=40)
        info = f"{r.status_code} {len(r.content)//1024} KB {r.headers.get('content-type','')}"
        try:
            s = json.dumps(sample(r.json()), ensure_ascii=False)[:900]
        except Exception:
            s = r.text[:300].replace("\n", " ")
    except Exception as e:
        info, s = "ERR", repr(e)[:300]
    print(f"### {key}: {info}\n{s}\n", flush=True)
