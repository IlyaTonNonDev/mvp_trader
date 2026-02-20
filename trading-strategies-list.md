 # Список торговых стратегий по репозиториям Tinkoff Invest Robot Contest

Источник: [таблица конкурсных работ](https://github.com/Tinkoff/invest-robot-contest/blob/main/table-result.md).  
Собрано по README и описаниям репозиториев.  
У каждого репозитория указаны: ссылка на GitHub, количество звёзд (⭐) и форков (🔀).

---

## Репозитории с описанными стратегиями

*(по убыванию количества форков)*

### qwertyo1/tinkoff-trading-bot (Python) — победитель номинации Python · [GitHub](https://github.com/qwertyo1/tinkoff-trading-bot) · ⭐ 102 · 🔀 64
- **Interval strategy:** покупка в нижней части и продажа в верхней части рассчитанного интервала. Интервал — перцентили цен за последние N дней (по умолчанию 80% — от 10-го до 90-го перцентиля). Параметры: interval_size, days_back_to_consider, stop_loss_percent, quantity_limit.

### karpp/investRobot (Python) · [GitHub](https://github.com/karpp/investRobot) · ⭐ 37 · 🔀 37
- **Две скользящие средние (MA):** короткая и длинная. Покупка при пересечении снизу вверх (короткая выше длинной), продажа при пересечении сверху вниз.

### tromario/tinkoff-invest-volume-analysis-robot (Python) · [GitHub](https://github.com/tromario/tinkoff-invest-volume-analysis-robot) · ⭐ 40 · 🔀 36
- **Объёмный анализ** (из описания таблицы). README по основной ветке не загружен.

### vitalets/tinkoff-robot (JS) — победитель номинации JS · [GitHub](https://github.com/vitalets/tinkoff-robot) · ⭐ 24 · 🔀 15
- **Комбинация трёх сигналов:** (1) отклонение цены — takeProfit/stopLoss; (2) пересечение скользящих средних (SMA); (3) RSI. Применяется любой из сигналов. Лимит-заявки, учёт комиссии, без докупки уже купленного инструмента.

### nazmiev/Tinkoff-stream-grid-bot (Python) · [GitHub](https://github.com/nazmiev/Tinkoff-stream-grid-bot) · ⭐ 15 · 🔀 9
- **Сеточная торговля:** фиксированное число ордеров на покупку и продажу с шагом по цене (например 3%), от текущей цены. После покупки выставляется ордер на продажу по цене покупки + шаг. Настройки по бумагам: number, price_step, quantity, start_price.

### VladimirTalyzin/NeuroInvest (Python, Kotlin) · [GitHub](https://github.com/VladimirTalyzin/NeuroInvest) · ⭐ 5 · 🔀 8
- **Прогноз на нейросети:** фильтр Калмана по свечам, модель на scikit-learn. Прогноз цены на интервалы (1ч, 2ч, 4ч, 8ч). Решение о покупке/продаже оставлено человеку, бот даёт подсказку по тренду.

### AndreVasilev/Kwatoko (Swift) · [GitHub](https://github.com/AndreVasilev/Kwatoko) · ⭐ 22 · 🔀 8
- **Торговля по стакану:** поиск заявок с аномально большим объёмом в стакане, гипотеза отскока цены от такой заявки. Параметры настраиваются в приложении.
- **Демо: торговля по стакану** — для теста на своих JSON-данных стакана.

### elkopass/BITA (Go) · [GitHub](https://github.com/elkopass/BITA) · ⭐ 15 · 🔀 7
- **Стратегия:** в README не расписана. Торговый бот на Tinkoff Invest API, метрики, Grafana, свой SDK. Детали — в коде/документации на GitHub Pages.

### liderman/traderstack (Go, JS) · [GitHub](https://github.com/liderman/traderstack) · ⭐ 11 · 🔀 7
- **Визуальный редактор стратегий.** Пример: «Стратегия RSI» — RSI(figi, 14), порог покупки (например ≤30), Take Profit %, Stop Loss %, рыночные покупка/продажа. Блоки: индикаторы (RSI), условия (<=, >=), действия (ActionBuyMarket, ActionTakeProfit, ActionStopLoss).

### borjomeeee/tinkoff-robot-contest-js (JS) · [GitHub](https://github.com/borjomeeee/tinkoff-robot-contest-js) · ⭐ 1 · 🔀 5
- **Bollinger Bands:** закрытие свечи выше верхней границы — сигнал на покупку, ниже нижней — на продажу. Параметры: `periods`, `deviation`. Архитектура позволяет добавлять стратегии на индикаторах технического анализа.

### Antonboom/tinkoff-invest-robot-contest-2022 (Go) · [GitHub](https://github.com/Antonboom/tinkoff-invest-robot-contest-2022) · ⭐ 32 · 🔀 5
- **Стратегии:** 2 стратегии (из описания таблицы). Визуализация в Grafana, симулятор. Детали в репозитории.

### 7BARS/algotrade_service (Go) · [GitHub](https://github.com/7BARS/algotrade_service) · ⭐ 5 · 🔀 5
- **Стратегии:** описание на псевдоязыке (условия на индикаторах). Пример: RSI(14, close, 1440) > 70 и RSI(4, close, 5) < 30 и изменение цены акции > 2%. Поиск символов по комбинации RSI на разных таймфреймах и фильтрам по тикеру.

### ako2345/SimpleGridBot (Java) · [GitHub](https://github.com/ako2345/SimpleGridBot) · ⭐ 2 · 🔀 4
- **Стратегия:** сеточный бот (grid). Описание в таблице; README по основной ветке не загружен.

### abelogur/tin-invest-robot (Java) · [GitHub](https://github.com/abelogur/tin-invest-robot) · ⭐ 1 · 🔀 4
- **Одноминутный скальпинг (ONE_MINUTE_SCALPING):** 50 EMA, 100 EMA, стохастик. Long: 50 EMA > 100 EMA, откат к 100 EMA, стохастик < 20. Short: 50 EMA < 100 EMA, откат к 100 EMA, стохастик > 80. TP 8–12 pips, SL 2–3 pips.

### Perevalov/tinvest_robot (Python) · [GitHub](https://github.com/Perevalov/tinvest_robot) · ⭐ 10 · 🔀 4
- **Анализ тональности новостей:** торговая стратегия на основе тональности новостей (из описания таблицы). README по основной ветке не загружен.

### i-wonderful/tinkoff-robot-spread (Java) · [GitHub](https://github.com/i-wonderful/tinkoff-robot-spread) · ⭐ 5 · 🔀 4
- **Торговля на спредах** (из описания таблицы). README по основной ветке не загружен.

### alex2304/tinkoff-contest-python (Python) · [GitHub](https://github.com/alex2304/tinkoff-contest-python) · ⭐ 5 · 🔀 3
- **Подключаемые стратегии.** Примеры: RSI (`rsi.py`), EMA (`ema`). Запуск: `run_trader.py rsi -c config/rsi_trader_moex.yaml` или `ema -c config/ema_trader_moex.yaml`. Система универсальная, стратегии в `traders/`, решение о сделке принимает стратегия.

### DRublev/tinkoff-contest-js-example (JS) · [GitHub](https://github.com/DRublev/tinkoff-contest-js-example) · ⭐ 4 · 🔀 3
- **Example-стратегия** (логика в `src/strategies/example.ts`). Упрощённое добавление новых стратегий через интерфейс `IStrategy`. Конфиг: TP/SL, priceStep, комиссия, отмена заявок при движении цены.

### Loginov-Mikhail/TinkoffInvestBot (Python) · [GitHub](https://github.com/Loginov-Mikhail/TinkoffInvestBot) · ⭐ 1 · 🔀 3
- **Стохастический осциллятор** на 5-минутном таймфрейме. Параметры: окно (WINDOW), сглаживание (SMOOTH_WINDOW), тикер, начальное направление.

### UncleSema/ttb (Java) · [GitHub](https://github.com/UncleSema/ttb) · ⭐ 1 · 🔀 3
- **Стратегии на стакане:** например «Стакан» (AsksBidsStrategy) — параметры takeProfit и др.
- **Стратегии на свечах:** например RSI (RsiStrategy). Интерфейсы OrderBookStrategy и CandleStrategy, выбор стратегии и бумаг через UI, режим анализа на исторических свечах.

### zaretkim/InvestDividendsRobot (Java) · [GitHub](https://github.com/zaretkim/InvestDividendsRobot) · ⭐ 2 · 🔀 3
- **Пре-дивидендная стратегия:** торговля перед выплатой дивидендов (из описания таблицы). README по основной ветке не загружен.

---

## Остальные репозитории (стратегии в таблице/README не детализированы)

*(по убыванию количества форков)*

| Репозиторий | Язык | ⭐ | 🔀 | Что указано |
|-------------|------|---:|---:|-------------|
| [EIDiamond/invest-bot](https://github.com/EIDiamond/invest-bot) | Python | 46 | 33 | Интрадей, Telegram; стратегии не указаны |
| [roman-struchev/tinkoff-invest](https://github.com/roman-struchev/tinkoff-invest) | Java | 57 | 26 | Победитель Java, Telegram, Docker, CI/CD; стратегии не указаны |
| [linksplatform/Bot](https://github.com/linksplatform/Bot) (TraderBot) | C# | 30 | 25 | Торговый бот; стратегии не указаны |
| [MitjaSh/tinkoff_trader](https://github.com/MitjaSh/tinkoff_trader) | Python | 8 | 10 | Торговый робот; стратегии не указаны |
| [pskucherov/OpexBot](https://github.com/pskucherov/OpexBot) | JS | 17 | 9 | Вся работа через UI; стратегии не указаны |
| [Pruanik/tinkoff-trading-bot](https://github.com/Pruanik/tinkoff-trading-bot) | Go, JS | 12 | 7 | UI, описание; стратегии не указаны |
| [khutdi/TI_API_2](https://github.com/khutdi/TI_API_2) | Python | 5 | 7 | Проработка стратегий через API; стратегии не перечислены |
| [pskucherov/OpexViewer](https://github.com/pskucherov/OpexViewer) | JS | 3 | 7 | UI для OpexBot; стратегии не указаны |
| [aiooq/Tinkoff-SQL-SDK](https://github.com/aiooq/Tinkoff-SQL-SDK) | SQL | 8 | 6 | Коннекторы к языкам, видеоинструкция; стратегии не описаны |
| [ivan-bezyazychnyy/tinkoff-invest-robot](https://github.com/ivan-bezyazychnyy/tinkoff-invest-robot) | Java | 4 | 5 | Несколько аккаунтов и стратегий; детали в репозитории |
| [m8u/tinkoff-invest-contest](https://github.com/m8u/tinkoff-invest-contest) | Go, JS | 4 | 5 | Торговый робот; стратегии не указаны |
| [alexzaikov/sirius](https://github.com/alexzaikov/sirius) | Python | 6 | 5 | Торговый робот; стратегии не указаны |
| [go-trading/alex](https://github.com/go-trading/alex) | Go | 4 | 4 | SDK: тест на истории, песочница, боевой счёт; стратегии на Go |
| [alexey-plotnikoff/tinkoff-invest-api-example](https://github.com/alexey-plotnikoff/tinkoff-invest-api-example) | Java | 1 | 4 | «Быстрый и структурированный робот»; стратегии не указаны |
| [beilak/MathToMoney](https://github.com/beilak/MathToMoney) | Python | 3 | 4 | Платформа для мат. моделей алготрейдинга; стратегии подключаемые |
| [betslus1/bestbot](https://github.com/betslus1/bestbot) | JS | 21 | 4 | Игра с визуализацией; не классический торговый робот |
| [DenisKamensky/tinkoff-invest-robot-contest-](https://github.com/DenisKamensky/tinkoff-invest-robot-contest-) | JS | 9 | 4 | Несколько бирж; стратегии не указаны |
| [ldmi3i/tinkoff-invest-bot](https://github.com/ldmi3i/tinkoff-invest-bot) | Go | 2 | 4 | Полная автоматизация; стратегии не указаны |
| [Mordvintsevmv/trading_bot](https://github.com/Mordvintsevmv/trading_bot) | Python | 21 | 4 | Telegram-бот, простота использования; стратегии не указаны |
| [AndreiSoiko/tinkoffSDK](https://github.com/AndreiSoiko/tinkoffSDK) | Python | 4 | 3 | Управление через Telegram; стратегии не указаны |
| [Darkenlord1/S-TinkoffInvestRobot](https://github.com/Darkenlord1/S-TinkoffInvestRobot) | Python | 3 | 3 | Робот на Python; стратегии не указаны |
| [demidovsky/robot](https://github.com/demidovsky/robot) | JS | 3 | 3 | Веб-интерфейс, демо; стратегии не указаны |
| [egogoger/Tinkoff-Invest-Robot-Contest-JS](https://github.com/egogoger/Tinkoff-Invest-Robot-Contest-JS) | JS | 5 | 3 | SDK, отчёты; стратегии не указаны |
| [ElisDN/tinkoff-robot](https://github.com/ElisDN/tinkoff-robot) | JS/TS | 6 | 3 | Визуальный редактор стратегий на истории; стратегии настраиваемые |
| [EvgeniKasatkin/tinkoff_invest_competition](https://github.com/EvgeniKasatkin/tinkoff_invest_competition) | Python | 1 | 3 | Пример робота; стратегии не указаны |
| [extra-virgin/robot-platform](https://github.com/extra-virgin/robot-platform) | Java, JS | 0 | 3 | Торговая платформа; стратегии не указаны |
| [kaluginDS/TradeBot](https://github.com/kaluginDS/TradeBot) | Swift | 1 | 3 | Тест стратегии на истории; стратегия не названа |
| [kstlv/android-tinkoff-invest-bot](https://github.com/kstlv/android-tinkoff-invest-bot) | Java | 1 | 3 | Android, песочница; стратегии не указаны |
| [metaseller/tinkoff-robot-buyer](https://github.com/metaseller/tinkoff-robot-buyer) | PHP | 5 | 3 | Робот на PHP, Yii2; стратегии не указаны |
| [naketu/tinkoff_robot](https://github.com/naketu/tinkoff_robot) | Python | 4 | 3 | Робот на Python; стратегии не указаны |
| [samoilovv/TinkoffInvestBot](https://github.com/samoilovv/TinkoffInvestBot) | C++ | 5 | 3 | Управление из Telegram; стратегии не указаны |
| [vitalets/tinkoff-local-broker](https://github.com/vitalets/tinkoff-local-broker) | JS | 10 | 3 | Локальный брокер для тестов; не стратегия |
| [ruisdaeless/tinkoff_invest_knime](https://github.com/ruisdaeless/tinkoff_invest_knime) | KNIME | 1 | 2 | Workspace KNIME для API; стратегии не указаны |
| [s41ty/IamRICH](https://github.com/s41ty/IamRICH) | Swift | 4 | 2 | iOS/macOS/tvOS; стратегии не указаны |
| [ChnrVn/TinkTest](https://github.com/ChnrVn/TinkTest) | Java | 0 | 2 | Робот на Java; стратегии не указаны |
| [lkSnatch/investmentFarm](https://github.com/lkSnatch/investmentFarm) | Java | 1 | 2 | Инвестиционная игра; не классический робот |
| [sasaovch/tinkoffinvest](https://github.com/sasaovch/tinkoffinvest) | Java | 2 | 2 | Торговый робот; стратегии не указаны |
| [s41ty/TinkoffInvestSDK](https://github.com/s41ty/TinkoffInvestSDK) | Swift | 2 | 1 | SDK для Swift; не робот |
| [danielleeco/flappy-tcoin](https://github.com/danielleeco/flappy-tcoin) | Python | 2 | 1 | Игра (аналог Flappy Bird); не торговый робот |
| [Desead/TinkoffBot](https://github.com/Desead/TinkoffBot) | Python | — | — | Робот на Python; стратегии не указаны |
| [ildvild/TinkoffInvest](https://github.com/ildvild/TinkoffInvest) | Java | — | — | Платформа для роботов, демо UI; стратегии не указаны |
| [JayZMonster/tinkoff_trading_contest](https://github.com/JayZMonster/tinkoff_trading_contest) | Python | — | — | Торговая система; стратегии не указаны |
| [suenot/tinkoff-invest-contest](https://github.com/suenot/tinkoff-invest-contest) | JS | — | — | Бот-балансировщик; стратегии не указаны |
| [TikhanenkovD/tinkoff-contest-js](https://github.com/TikhanenkovD/tinkoff-contest-js) | JS | — | — | Торговый робот; стратегии не указаны |
| [valerii-chirkov/tinkoff-contest](https://github.com/valerii-chirkov/tinkoff-contest) | Python | — | — | Стримеры + Twitch, сделки зрителей; не классический робот |
| [xeritt/TinkoffBot](https://github.com/xeritt/TinkoffBot) | Java | — | — | Торговый робот; стратегии не указаны |
| [ykvlv/invest-robot-contest](https://github.com/ykvlv/invest-robot-contest) | Go | — | — | Автоматизация, визуализация; стратегии не указаны |
| [Yurgers/tinkoff_invest_robot](https://github.com/Yurgers/tinkoff_invest_robot) | Python | — | — | Flask; стратегии не указаны |

---

## Краткая сводка по типам стратегий

| Тип стратегии | Репозитории |
|--------------|-------------|
| RSI | abelogur (скальпинг), liderman (TraderStack), UncleSema (ttb), alex2304 (пример rsi) |
| EMA / MA / скользящие средние | abelogur (50/100 EMA), vitalets (SMA), karpp (две MA), alex2304 (пример ema) |
| Сетка (grid) | ako2345 (SimpleGridBot), nazmiev (stream grid), qwertyo1 (interval как «сетка по перцентилям») |
| Стохастик | abelogur (скальпинг), Loginov-Mikhail (5-мин осциллятор) |
| Bollinger Bands | borjomeeee |
| Стакан (order book) | AndreVasilev (Kwatoko), UncleSema (AsksBidsStrategy) |
| Тональность новостей | Perevalov (tinvest_robot) |
| Нейросеть / прогноз | VladimirTalyzin (NeuroInvest) |
| Объёмный анализ | tromario |
| Спреды | i-wonderful |
| Пре-дивидендная | zaretkim (InvestDividendsRobot) |
| Визуальные / настраиваемые | liderman (TraderStack), ElisDN, AndreVasilev (Kwatoko), go-trading/alex, UncleSema (ttb) |

---

*Документ собран по открытым README и таблице конкурса. Для части репозиториев ветка или структура могли измениться — уточняйте стратегии в актуальном коде на GitHub.*
