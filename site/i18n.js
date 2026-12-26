// Мова сайту: українська (основна) або англійська.
// Сайт написаний українською; для англійської тексти перекладаються словником
// прямо на сторінці (текст, підказки, placeholder). Без сторонніх бібліотек.

const KEY = "cs2t_lang";
export const lang = () => (localStorage.getItem(KEY) === "en" ? "en" : "uk");
export function setLang(l) { localStorage.setItem(KEY, l === "en" ? "en" : "uk"); location.reload(); }

const W = {
  // навігація й заголовки
  "Ринок": "Market", "Топ рухів": "Top movers", "Мої скіни": "My skins", "Бажане": "Wishlist", "Угоди": "Trades",
  "Кейси": "Cases", "Кейси й наліпки": "Cases & stickers", "Наліпки": "Stickers", "Порівняння": "Compare",
  "Порівняння скінів": "Compare skins", "Калькулятори": "Calculators", "Інструменти": "Tools", "Мій портфель": "My portfolio",
  "Ціни на всіх маркетах": "Prices on all markets", "Історія ціни": "Price history", "Графік ціни кейса": "Case price chart",
  "Трейд-ап (контракт)": "Trade-up contract", "Контракт": "Trade-up", "Комісії маркетів": "Market fees",
  "Скільки отримаю на руки": "How much will I get", "Прибуток по місяцях": "Profit by month",
  "Чи вигідно купувати зараз?": "Is it a good time to buy?", "Де продати дорожче": "Where to sell higher",
  "Вартість портфеля": "Portfolio value", "Відкриті позиції": "Open positions",
  // фільтри / сортування
  "Усі типи": "All types", "Тип": "Type", "Рідкість": "Rarity", "Будь-яка рідкість": "Any rarity", "Якість": "Quality",
  "Будь-яка якість": "Any quality", "лише ліквідні": "liquid only", "Ціна від, $": "Price from, $", "до, $": "to, $",
  "Сортувати": "Sort", "Очистити": "Clear", "Усе": "All", "Маркет": "Market", "Рахувати за": "Value by",
  "Ціна: від дорогих до дешевих": "Price: high to low", "Ціна: від дешевих до дорогих": "Price: low to high",
  "Вартість: від дорогих до дешевих": "Value: high to low", "Вартість: від дешевих до дорогих": "Value: low to high",
  "За назвою (А–Я)": "By name (A–Z)", "Найновіші": "Newest", "Найдовше у вас": "Held longest",
  "Найбільше виросли за період": "Top gainers in period", "Найбільше впали за період": "Top losers in period",
  "+ Додати прихований": "+ Add hidden", "Предмет з інвентаря Steam: кількість оновлюється сама. Якщо Steam ховає ще такі самі, впишіть загальну кількість.": "Item from your Steam inventory: quantity updates by itself. If Steam hides more of the same, enter the total.",
  "Програма на ПК надішле їх, щойно оновить інвентар.": "The PC app will send them once it refreshes the inventory.",
  "Програма для Windows бачить їх сама: у ній відкрийте «Мої скіни» → «Передавати на сайт».": "The Windows app can see them: in it open “Мої скіни” → “Передавати на сайт”.",
  "Завантажити програму ↗": "Download the app ↗", "Підключення програми": "Connect the app", "Підключити програму CS2 Skin Tracker?": "Connect the CS2 Skin Tracker app?", "Підключити": "Connect",
  "Спершу увійдіть на сайті через Steam, тим самим акаунтом, що й у програмі.": "First sign in here with Steam, using the same account as in the app.",
  "Програма на вашому ПК надсилатиме сюди список скінів разом із тими, які Steam ховає від сайтів. Надсилаються лише назви, кількість і наліпки.": "The app on your PC will send your skin list here, including the ones Steam hides from websites. Only names, quantities and stickers are sent.",
  "Код має бути такий самий, як у програмі:": "The code must match the one in the app:", "Якщо ви не натискали «Передавати на сайт» у програмі, скасуйте.": "If you did not press “Передавати на сайт” in the app, cancel.",
  "Програму підключено": "App connected", "Програму відключено": "App disconnected", "Неправильне посилання програми": "Invalid app link",
  "Не вдалося підключити, спробуйте ще раз": "Could not connect, try again", "Не вдалося відключити, спробуйте ще раз": "Could not disconnect, try again", "Увійдіть через Steam ще раз, і підключення продовжиться": "Sign in with Steam again and the connection will continue",
  "Додати вибрані": "Add selected", "Ці скіни вже є у вашому списку": "These skins are already in your list", "У посиланні немає відомих скінів": "No known skins in this link",
  "Зміна за": "Change over", "Вчора": "Yesterday", "10 днів": "10d", "Свої дати": "Custom dates", "з": "from", "до": "to",
  "Завантажую історію цін…": "Loading price history…", "Для цих дат немає ціни": "No price for these dates", "немає цін для цих дат": "no prices for these dates",
  "Для цього варіанта ціни історії немає, тому зміну рахую за ринковою ціною.": "There is no history for this price option, so changes use the market price.",
  "Скіни під захистом обміну (7 днів) Steam показує лише власнику. Коли захист закінчиться, скін з’явиться тут сам, але Steam інколи відкриває його із запізненням. Щоб не чекати, підключіть програму для Windows або додайте скін кнопкою «+ Додати вручну».":
    "Steam shows trade-protected skins (7 days) only to their owner. Once protection ends the skin appears here by itself, though Steam sometimes reveals it late. To avoid waiting, connect the Windows app or add it with “+ Add manually”.",
  "Зміна за 24 год": "24h change", "Зміна за 7 днів": "7d change", "Зміна за 30 днів": "30d change",
  "Найбільше виросли": "Top gainers", "Найбільше впали": "Top losers",
  "Найбільше виросли за 24 год": "Top gainers 24h", "Найбільше впали за 24 год": "Top losers 24h",
  "Найбільше виросли за 7 днів": "Top gainers 7d", "Найбільше впали за 7 днів": "Top losers 7d",
  "Найбільше виросли, відколи у вас": "Gained most since you got it", "Найбільше впали, відколи у вас": "Lost most since you got it",
  // колонки
  "Скін": "Skin", "К-сть": "Qty", "Ціна": "Price", "Зміна": "Change", "Тренд": "Trend", "Вартість": "Value",
  "Вартість ↓": "Value ↓", "Прибуток": "Profit", "У вас": "Held", "Відколи у вас": "Since you got it",
  "Купити": "Buy", "Продати": "Sell", "Купити від": "Buy from", "Купити від ↓": "Buy from ↓", "Купити ↑": "Buy ↑",
  "Продати одразу": "Instant sell", "Виставити на продаж": "List for sale", "Комісія": "Fee", "Ціль": "Target",
  "Зараз": "Now", "Залишилось ↑": "Left ↑", "Дата ↓": "Date ↓", "Купівля": "Buy", "Продаж": "Sell",
  "За день": "Per day", "24 год": "24h", "7 днів": "7d", "30 днів": "30d", "90 днів": "90d", "1 рік": "1y", "3 дні": "3d",
  "Маркетів із пропозиціями": "Markets with offers", "Різниця купівлі й продажу": "Buy/sell spread",
  // джерела ціни
  "Ринкова ціна": "Market price", "медіана 6 маркетів": "median of 6 markets", "Найдешевше купити": "Cheapest to buy",
  "Найвигідніше продати": "Best instant sell", "найвищий ордер на купівлю": "highest buy order",
  "Продати: маркет не публікує ціни викупу": "Sell: market doesn't publish buyback prices",
  "за ринковою ціною": "at market price", "на руки, в ордер на купівлю": "net, into a buy order", "на руки, в ордер": "net, into a buy order",
  "немає ордерів": "no buy orders", "після комісії маркету": "after market fee", "серед усіх маркетів": "across all markets",
  "найвищі ордери на купівлю, до комісії": "highest buy orders, before fee",
  // типи предметів
  "Ніж": "Knife", "Рукавички": "Gloves", "Гвинтівка": "Rifle", "Пістолет": "Pistol", "Пістолет-кулемет": "SMG",
  "Важка зброя": "Heavy", "Наліпка": "Sticker", "Брелок": "Charm", "Нашивка": "Patch", "Графіті": "Graffiti",
  "Агент": "Agent", "Ключ": "Key", "Набір музики": "Music kit", "Кейс / капсула": "Case / capsule", "Спорядження": "Equipment",
  "Рідкісні (★)": "Rare (★)", "★ Рідкісні предмети": "★ Rare special items", "Звичайний": "Normal",
  // зношеність / рідкість
  "Прямо з заводу": "Factory New", "Після мін. використання": "Minimal Wear", "Після польових": "Field-Tested",
  "Поношене": "Well-Worn", "Закалене в боях": "Battle-Scarred",
  "Ширвжиток": "Consumer Grade", "Промислова": "Industrial Grade", "Армійська": "Mil-Spec", "Заборонена": "Restricted",
  "Засекречена": "Classified", "Таємна": "Covert", "Контрабанда": "Contraband", "Надзвичайна": "Extraordinary",
  "Базова": "Base Grade", "Висока": "High Grade", "Чудова": "Remarkable", "Екзотична": "Exotic",
  "Відзначена": "Distinguished", "Виняткова": "Exceptional", "Майстерна": "Superior", "Хайлайт": "Highlight",
  "Колекційний": "Collectible", "Звичайна": "Common",
  // кнопки / дії
  "☆ У бажане": "☆ Add to wishlist", "★ У бажаному": "★ In wishlist", "Ще ▾": "More ▾",
  "＋ Додати до моїх скінів": "＋ Add to my skins", "✓ У моїх скінах — змінити": "✓ In my skins — edit",
  "⇄ Порівняти з іншим": "⇄ Compare with another", "✎ Записати угоду": "✎ Record a trade", "⧉ Копіювати назву": "⧉ Copy name",
  "+ Додати вручну": "+ Add manually", "+ Нова угода": "+ New trade", "Прибрати": "Remove", "✕ Прибрати": "✕ Remove",
  "↗ Профіль у Steam": "↗ Steam profile", "⎋ Вийти": "⎋ Log out", "🔔 Увімкнути сповіщення": "🔔 Enable notifications",
  "Скинути до стандартних": "Reset to defaults", "← Усі кейси": "← All cases", "Зберегти": "Save", "Скасувати": "Cancel",
  "Увійти через Steam": "Sign in with Steam", "Ви ввійшли через Steam": "You're signed in with Steam",
  "Додати скін (з якістю)…": "Add a skin (with wear)…", "Додати скін до порівняння…": "Add a skin to compare…",
  "Додати скін у бажане…": "Add a skin to wishlist…", "Виберіть скін…": "Choose a skin…", "Виберіть скін": "Choose a skin",
  "Пошук: AK-47 Redline, Butterfly, Kilowatt…": "Search: AK-47 Redline, Butterfly, Kilowatt…",
  "Пошук кейса: Kilowatt, Recoil, Revolution…": "Search cases: Kilowatt, Recoil, Revolution…",
  "Пошук наліпки: Katowice 2014, Holo, Crown…": "Search stickers: Katowice 2014, Holo, Crown…",
  // KPI та підписи
  "Продати все одразу": "Sell everything now", "Зароблено (продано)": "Realized (sold)", "реалізований прибуток": "realized profit",
  "Усього витрачено": "Total spent", "Середній прибуток": "Average profit", "Шанс на прибуток": "Chance of profit",
  "Вартість входу": "Input cost", "Очікуваний результат": "Expected outcome", "Результат": "Outcome",
  "результат мінус вхід": "outcome minus input", "середнє з урахуванням шансів": "probability-weighted average",
  "випаде дорожче за вхід": "outcome worth more than input", "Скінів у кейсі": "Skins in case", "Що краще": "Which is better",
  "зеленим — краще значення": "green = better value", "Скін 1": "Skin 1", "Скін 2": "Skin 2", "найдорожчий у вас": "your most valuable",
  "Продаж після комісій": "Sale after fees", "Виставити → на руки": "List → net", "Одразу в ордер → на руки": "Instant to order → net",
  "— отримаєте": "— you get", "Дорожче за звичайне": "Pricier than normal", "Інвентар оновлено": "Inventory updated",
  "Ціни оновлено": "Prices updated", "Виберіть спосіб": "Choose a method", "або": "or", "від": "from",
  "магазин": "store", "обмінник": "trade site", "для продавця, можна змінити": "for the seller, editable",
  "своя ціна, $": "own price, $", "Завантажую ціни з маркетів…": "Loading market prices…", "ціни з 14 маркетів": "prices from 14 markets", "Вкажіть float": "Enter float",
  "Порівняйте маркети": "Compare markets", "Дивіться результат": "See the result", "Додайте 10 скінів": "Add 10 skins",
  "🏆 Найвигідніше:": "🏆 Best:",
  // довгі пояснення
  "Лише ліквідні скіни від $1, які є на 5+ маркетах і регулярно продаються": "Only liquid skins from $1 listed on 5+ markets and selling regularly",
  "Скіни, які хочете купити, і цільові ціни": "Skins you want to buy and your target prices",
  "Сайт перевіряє цілі щоразу, коли ви його відкриваєте. Для сповіщень 24/7 — програма для Windows/Mac.": "The site checks targets each time you open it. For 24/7 alerts use the Windows/Mac app.",
  "Покупки й продажі та прибуток по місяцях (метод FIFO)": "Buys, sells and monthly profit (FIFO)",
  "Що випадає з кейсів і скільки це коштує": "What drops from cases and what it's worth",
  "Поставте до 3 скінів поруч: ціни, зміни й графік в одному місці": "Put up to 3 skins side by side: prices, changes and chart",
  "Де продати вигідніше і скільки реально отримаєте після комісії": "Where to sell and what you really get after fees",
  "Що може випасти з контракту обміну і чи вийде в плюс": "What a trade-up can give and whether it pays off",
  "Що може випасти, з яким шансом, і чи окупиться контракт.": "What can drop, with what chance, and whether it pays off.",
  "Сайт віднімає комісію кожного маркету й сортує від найвигіднішого.": "The site subtracts each market's fee and sorts from best.",
  "Як змінювалась ціна, %": "Price change, %",
  "Усі лінії починаються з 0%, щоб було видно, який скін росте швидше, навіть якщо ціни дуже різні.": "All lines start at 0% so you can see which skin grows faster, even with very different prices.",
  "«Виставити» — дорожче, але треба чекати. «Одразу» — гроші зараз.": "“List” pays more but you wait. “Instant” is money now.",
  "«Виставити» — ставите трохи дешевше за найдешевшу пропозицію й чекаєте покупця. «Одразу» — продаєте в ордер на купівлю. Комісії можна змінити в «Калькуляторах».": "“List”: price slightly below the cheapest offer and wait for a buyer. “Instant”: sell into a buy order. Fees can be changed in Calculators.",
  "Предмети з трейд-баном Steam показує лише власнику, тому сайт їх не бачить. Їх можна додати кнопкою «+ Додати вручну» (вони позначаться ✎).": "Steam shows trade-locked items only to their owner, so the site can't see them. Add them with “+ Add manually” (marked ✎).",
  "Число зношеності кожного скіна (є в інспекті гри). Ми підставили середнє.": "Each skin's wear value (shown when inspecting in game). We filled in the average.",
  "Однієї рідкості, без ножів. Можна один скін і кнопку «×10».": "Same rarity, no knives. You can pick one skin and press “×10”.",
  "Таємні (Covert) скіни в контракт не кладуться.": "Covert skins can't go into a trade-up.",
  "або введіть свою ціну, якщо хочете порахувати будь-яку суму.": "or enter your own price to calculate any amount.",
  "Правило з жовтня 2023: float результату залежить від середнього «відносного» float входів. Ціни — найдешевша пропозиція на маркетах.": "Rule since Oct 2023: the result's float depends on the average “relative” float of inputs. Prices are the cheapest offers.",
  "Ціна купівлі, дата, кількість": "Buy price, date, quantity",
  "Список порожній": "The list is empty", "Знайдіть скін вище або натисніть «☆ У бажане» на сторінці скіна.": "Find a skin above or press “☆ Add to wishlist” on a skin page.",
  "Угод ще немає": "No trades yet", "Записуйте покупки й продажі — сайт порахує реальний прибуток.": "Record buys and sells and the site will calculate your real profit.",
  "По місяцях": "By month", "Порожньо.": "Empty.",
  "Steam зараз не відповідає. Спробуємо ще раз автоматично.": "Steam isn't responding. We'll retry automatically.",
};

const P = [
  [/^(\d[\d\s]*) скінів( \+ ножі \/ рукавиці)?$/, (m, n, k) => `${n} skins${k ? " + knives / gloves" : ""}`],
  [/^(\d[\d\s]*) скінів за найнижчою ціною$/, (m, n) => `${n} skins at the lowest price`],
  [/^(\d+) з (\d+)$/, (m, a, b) => `${a} of ${b}`],
  [/^(\d+) угод$/, (m, n) => `${n} trades`],
  [/^(\d+) (днів|дні|день)$/, (m, n) => `${n} day${n === "1" ? "" : "s"}`],
  [/^(\d+) шт\. · (\d+) (днів|дні|день)$/, (m, q, n) => `${q} pcs · ${n} days`],
  [/^від (\$[\d.,\s]+|₴[\d.,\s]+)$/, (m, v) => `from ${v}`],
  [/^від ([\d.,\s]+ ₴)$/, (m, v) => `from ${v}`],
  [/^Показати ще \((\d+)\)$/, (m, n) => `Show more (${n})`],
  [/^([\d\s]+) предметів · (\d+) маркетів$/, (m, n, k) => `${n} items · ${k} markets`],
  [/^Ціни з (\d+) маркетів оновлюються щогодини\. Це не фінансова порада\.$/, (m, k) => `Prices from ${k} markets update hourly. Not financial advice.`],
  [/^([\d\s]+) предметів · найдешевше купити й найдорожче продати на (\d+) маркетах$/, (m, n, k) => `${n} items · cheapest buy and best sell on ${k} markets`],
  [/^Нові предмети в інвентарі: (\d+)$/, (m, n) => `New items in inventory: ${n}`],
  [/^комісія (\d+)%$/, (m, n) => `fee ${n}%`],
  [/^з (\d{2}\.\d{2}\.\d{4})$/, (m, d) => `since ${d}`],
  [/^(За період|Зміна): (.+)$/, (m, a, b) => `${a === "Зміна" ? "Change" : "Period"}: ${b.replace("24 год", "24h").replace("зараз", "now")}`],
  [/^(\d\d\.\d\d) – зараз$/, (m, a) => `${a} – now`],
  [/^Історія цін збирається з (.+), тому рахую з цього дня\.$/, (m, d) => `Price history starts on ${d}, so that day is used.`],
  [/^Ціна на кінець дня (.+?) → (?:ціна зараз|на кінець дня (.+?))\. Рахую скіни, які у вас є зараз\.$/, (m, a, b) => `End-of-day price ${a} → ${b ? `end-of-day ${b}` : "price now"}. Counts the skins you have now.`],
  [/^Steam ховає від сайтів ще (\d+) шт\. з вашого інвентаря\.$/, (m, n) => `Steam hides ${n} more of your items from websites.`],
  [/^Показую інвентар з (.+) · оновлюю у фоні…$/, (m, t) => `Showing inventory from ${t} · updating…`],
  [/^⇄ Відключити програму \(список о (.+)\)$/, (m, t) => `⇄ Disconnect app (list from ${t})`],
  [/^Додати скіни: (\d+) шт\.$/, (m, n) => `Add skins: ${n}`], [/^Додано: (\d+)$/, (m, n) => `Added: ${n}`],
  [/^було (.+) → зараз (.+)$/, (m, a, b) => `was ${a} → now ${b}`],
  [/^([-+]?[\d.]+%) від дня отримання$/, (m, p) => `${p} since you got it`],
  [/^Float цього скіна: (.+)$/, (m, v) => `Float range: ${v}`],
  [/^макс\. (.+)$/, (m, v) => `max ${v}`], [/^мін\. (.+)$/, (m, v) => `min ${v}`],
  [/^середня 30 дн\. (.+)$/, (m, v) => `30d average ${v}`],
  [/^купити від (.+) · ринкова (.+)$/, (m, a, b) => `buy from ${a} · market ${b}`],
  [/^куплено за (.+) · (.+)$/, (m, a, b) => `bought for ${a} · ${b}`],

  [/^(\d+) шт\. з наліпками · наліпки (.+)$/, (m, n, v) => `${n} with stickers · stickers ${v}`],
  [/^(\d+) предметів · (.+)$/, (m, n, r) => `${n} items · ${tr(r) ?? r}`],
  [/^наліпки окремо (.+)$/, (m, v) => `stickers extra ${v}`],
  [/^наліпки (.+)$/, (m, v) => `stickers ${v}`],
  [/^Інвентар оновлено о (.+)$/, (m, t) => `Inventory updated at ${t}`],
  [/^Інвентар Steam підтягується сам · інвентар оновлено о (.+)$/, (m, t) => `Steam inventory loads automatically · updated at ${t}`],
  [/^(\S.*) — (.+)$/, (m, a, b) => (W[a] ? `${W[a]} — ${tr(b) ?? b}` : null)],
  [/^(\d+\.\d+)% вище середньої за 30 днів, (\d+\.\d+)% вище середньої за 90 днів\. Дані: медіани продажів Skinport\.$/,
    (m, a, b) => `${a}% above the 30-day average, ${b}% above the 90-day average. Data: Skinport sale medians.`],
  [/^У колекції «(.+)» немає скінів рідкістю вище\.$/, (m, c) => `“${c}” has no skins of a higher rarity.`],
];
const MONTHS = { "січень": "January", "лютий": "February", "березень": "March", "квітень": "April", "травень": "May", "червень": "June",
  "липень": "July", "серпень": "August", "вересень": "September", "жовтень": "October", "листопад": "November", "грудень": "December" };

function tr(s) {
  if (W[s] !== undefined) return W[s];
  const up = s.charAt(0).toUpperCase() + s.slice(1);
  if (up !== s && W[up] !== undefined) return W[up].charAt(0).toLowerCase() + W[up].slice(1);
  let m = s.match(/^(\S+) (\d{4}) р\.$/);
  if (m && MONTHS[m[1]]) return `${MONTHS[m[1]]} ${m[2]}`;
  for (const [re, fn] of P) { m = s.match(re); if (m) { const r = fn(...m); if (r != null) return r; } }
  if (s.includes(" · ")) {
    const parts = s.split(" · "); const out = parts.map(p => tr(p));
    if (out.some(x => x != null)) return out.map((x, i) => x ?? parts[i]).join(" · ");
  }
  return null;
}

const CYR = /[а-яіїєґ]/i;
function fixText(node) {
  const v = node.nodeValue; if (!v || !CYR.test(v)) return;
  const t = v.trim(); const r = tr(t);
  if (r != null) node.nodeValue = v.replace(t, r);
}
function fixAttrs(el) {
  for (const a of ["placeholder", "title", "aria-label", "label"]) {
    const v = el.getAttribute && el.getAttribute(a);
    if (v && CYR.test(v)) { const r = tr(v.trim()); if (r != null) el.setAttribute(a, r); }
  }
}
function walk(root) {
  if (root.nodeType === 3) return fixText(root);
  if (root.nodeType !== 1) return;
  fixAttrs(root);
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  while (w.nextNode()) { const n = w.currentNode; if (n.nodeType === 3) fixText(n); else fixAttrs(n); }
}

// для повідомлень у JS (alert, toast тощо)
export const t = s => (lang() === "en" ? tr(s) ?? s : s);

export function startI18n() {
  document.documentElement.lang = lang();
  if (lang() !== "en") return;
  walk(document.body);
  new MutationObserver(list => {
    for (const r of list) {
      if (r.type === "characterData") fixText(r.target);
      else if (r.type === "attributes") fixAttrs(r.target);
      else r.addedNodes.forEach(walk);
    }
  }).observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["placeholder", "title", "label"] });
  const tt = document.title; if (/Ціни на скіни/.test(tt)) document.title = "CS2 Tracker — CS2 skin prices from 14 markets";
}
