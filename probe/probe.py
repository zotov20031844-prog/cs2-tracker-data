import json, requests
NAME = "AK-47 | Redline (Field-Tested)"; Q = requests.utils.quote(NAME)
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131 Safari/537.36", "Accept-Encoding": "gzip, deflate, br"}
def get(u):
    r = requests.get(u, headers=H, timeout=60); return r.status_code, r
s, r = get(f"https://csfloat.com/api/v1/history/{Q}/graph"); d = r.json()
print("### csfloat graph", s, str(d)[:300] if isinstance(d, dict) else (len(d), d[:3], d[-3:]), dict(r.headers).get("x-ratelimit-limit"), dict(r.headers).get("x-ratelimit-remaining"))
s, r = get("https://csfloat.com/api/v1/history/" + requests.utils.quote("★ Karambit | Doppler (Factory New)") + "/graph"); d = r.json()
print("### csfloat knife", s, str(d)[:300] if isinstance(d, dict) else (len(d), d[:2], d[-2:]))
for m in ("dmarket", "waxpeer", "skinport", "bitskins", "csfloat", "cstrade", "swapgg", "steam", "skinbid", "tradeit", "shadowpay", "skinwallet", "lisskins", "haloskins", "c5game", "marketcsgo"):
    s, r = get(f"https://prices.csgotrader.app/latest/{m}.json")
    try:
        d = r.json(); print(f"### ct {m}", s, len(d), json.dumps(d.get(NAME), ensure_ascii=False)[:250])
    except Exception: print(f"### ct {m}", s, "not json")
s, r = get("https://tradeit.gg/api/v2/inventory/data?gameId=730&offset=0&limit=500&searchValue=" + Q)
try:
    d = r.json(); print("### tradeit", s, d.get("counts"), json.dumps([x for x in d["items"] if x["name"] == NAME][:1], ensure_ascii=False)[:600])
except Exception: print("### tradeit", s, r.text[:200])
