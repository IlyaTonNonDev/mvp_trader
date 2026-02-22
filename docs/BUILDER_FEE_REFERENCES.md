# Builder Fee Hyperliquid — ссылки и реализации

## Официальные источники

| Ресурс | Описание |
|--------|----------|
| [hyperliquid-python-sdk](https://github.com/hyperliquid-dex/hyperliquid-python-sdk) | Официальный Python SDK. Пример: `examples/basic_builder_fee.py`. Подпись: `hyperliquid/utils/signing.py` → `sign_approve_builder_fee()` → EIP-712 с `HyperliquidTransaction:ApproveBuilderFee`, domain chainId `0x66eee` (421614). |
| [approveBuilderFee API](https://nktkas.gitbook.io/hyperliquid/api-reference/exchange-methods/approvebuilderfee) | Описание POST `/exchange`: тип `approveBuilderFee`, `signatureChainId`, `hyperliquidChain`, `maxFeeRate`, `builder`, `nonce`, подпись `r,s,v`. |
| [Builder codes (документация)](https://hyperliquid.gitbook.io/hyperliquid-docs/trading/builder-codes) | Правила: подпись только с main wallet, не API wallet; **на аккаунте билдера должно быть ≥ 100 USDC (perps)**, иначе builder codes не работают; до 10 одобрений на пользователя; лимиты комиссий 0.1% perps / 1% spot. |

## Как сделано в SDK (копировать логику)

- **Подпись (Python):** `sign_approve_builder_fee(wallet, action, is_mainnet)` в [signing.py](https://github.com/hyperliquid-dex/hyperliquid-python-sdk/blob/master/hyperliquid/utils/signing.py):
  - `signatureChainId = "0x66eee"`, `hyperliquidChain = "Mainnet" | "Testnet"`.
  - Типы EIP-712: `hyperliquidChain` (string), `maxFeeRate` (string), `builder` (address), `nonce` (uint64).
  - `primaryType`: `"HyperliquidTransaction:ApproveBuilderFee"`.
  - Domain: `name: "HyperliquidSignTransaction", version: "1", chainId: 421614, verifyingContract: 0x0`.
- **Отправка:** в [exchange.py](https://github.com/hyperliquid-dex/hyperliquid-python-sdk/blob/master/hyperliquid/exchange.py) `approve_builder_fee()` формирует `action` и вызывает `_post_action(action, signature, timestamp)` — т.е. в теле запроса: `action` (с полями type, signatureChainId, hyperliquidChain, maxFeeRate, builder, nonce), `nonce`, `signature` (r, s, v).

Наша реализация в `backend/app/core/hyperliquid.py` (`submit_builder_fee_signature`) и в `backend/wc_sign/sign.js` (EIP-712) совпадает с этой схемой.

## Другие сервисы (онбординг, без открытого кода)

- **Hyperdash Builder Fee:** [legacy.hyperdash.com/builder-fee](https://legacy.hyperdash.com/builder-fee) — подключают кошелёк и управляют одобрениями. Отдельного репозитория или публичной ссылки с параметром builder не найдено.
- **Gainium / GoodCrypto:** подключают к Hyperliquid через Web3 Wallet (WalletConnect и др.), режим «Free with builder fees». Реализацию в открытом доступе не искали.

## Требование к аккаунту билдера

**На аккаунте билдера (адрес из `HL_BUILDER_ADDRESS`) в Hyperliquid должно быть не менее 100 USDC на perps.** Иначе Hyperliquid не будет применять builder codes к сделкам, даже если пользователи выдали разрешение. Перед включением builder fee убедитесь, что на этом аккаунте есть нужный баланс ([Builder codes](https://hyperliquid.gitbook.io/hyperliquid-docs/trading/builder-codes)).

## Упрощение онбординга у нас

- **Флоу по ссылке (рекомендуется):** В `.env` задаётся `APP_PUBLIC_URL` (например `https://your-app.com`). Бот по кнопке «Выдать разрешение» отправляет одну ссылку на `APP_PUBLIC_URL/hl-approve?p=...&s=...`. Пользователь открывает её в браузере (на устройстве с MetaMask/Rabby) → «Подключить кошелёк» → при необходимости страница запрашивает сеть Arbitrum Sepolia → «Подписать разрешение». Подпись отправляется на бэкенд, тот шлёт в HL. Без QR и без WalletConnect.
- **Флоу WalletConnect (fallback):** Если `APP_PUBLIC_URL` не задан, используется прежний сценарий с QR/URI и скриптом `wc_sign/sign.js`.

Реализация: `app/routers/hl_approve.py` (GET страница, POST приём подписи), `app/static/hl_approve.html` (ethers.js, EIP-712 как в SDK), `app/utils/builder_fee_token.py` (подпись/проверка одноразовой ссылки).

Итог: готовой «скопировать с GitHub» страницы под builder fee нет; логику подписи мы взяли из официального SDK. Упрощение — за счёт своего веб-флоу по одной ссылке.
