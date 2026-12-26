# cs2-tracker-data

Щогодинний збір цін CS2 для програми **CS2 Skin Tracker**.

- `collector/collect.py` — завантажує ціни з багатьох маркетів (лише відкриті джерела, без ключів API):
  Skinport, Market.CSGO, BUFF163, CSFloat, C5Game, YouPin, CSGOEmpire, CS.MONEY, Waxpeer, LIS-SKINS, Loot.farm,
  DMarket, White.Market, CS.TRADE.
  BUFF163, CSFloat, C5Game, DMarket і Market.CSGO мають ще й `buy_order` — найвищий ордер на купівлю
  (скільки дадуть, якщо продати миттєво). Ціни BUFF163/CSFloat/C5Game/YouPin/CSGOEmpire/CS.MONEY
  беруться з відкритих файлів розширення CSGO Trader (prices.csgotrader.app).
- `.github/workflows/collect.yml` — запускає збирач щогодини в GitHub Actions.
- Гілка **`data`** — зібрані дані:
  - `daily/<маркет>/<дата>.json.gz` — ціни на кінець кожного дня (назавжди);
  - `hourly/<маркет>/<дата>T<година>.json.gz` — погодинні ціни за останні 3 дні;
  - `index.json` — список файлів.

Ручний запуск: вкладка **Actions** → **Збір цін** → **Run workflow**.
