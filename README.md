# cs2-tracker-data

Щогодинний збір цін CS2 для програми **CS2 Skin Tracker**.

- `collector/collect.py` — завантажує ціни Skinport і Market.CSGO (без ключів API).
- `.github/workflows/collect.yml` — запускає збирач щогодини в GitHub Actions.
- Гілка **`data`** — зібрані дані:
  - `daily/<маркет>/<дата>.json.gz` — ціни на кінець кожного дня (назавжди);
  - `hourly/<маркет>/<дата>T<година>.json.gz` — погодинні ціни за останні 3 дні;
  - `index.json` — список файлів.

Ручний запуск: вкладка **Actions** → **Збір цін** → **Run workflow**.
