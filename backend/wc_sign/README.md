# WalletConnect: подпись approveBuilderFee

Скрипт для запроса подписи EIP-712 (approveBuilderFee) через WalletConnect. Запускается из бота; пользователь открывает MetaMask, подключается по ссылке и подписывает запрос.

**Переменные окружения:**
- `BUILDER` — адрес builder (обязательно)
- `WALLETCONNECT_PROJECT_ID` — Project ID из [cloud.walletconnect.com](https://cloud.walletconnect.com) (обязательно)
- `TESTNET` — `1` для testnet

**Установка:** `npm install` в этой папке. В системе должен быть установлен Node.js.

**Вывод:** первая строка stdout — URI для подключения; вторая — JSON с подписью и nonce после успешной подписи.
