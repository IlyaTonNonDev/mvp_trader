#!/bin/bash
# Загрузка проекта на сервер по SSH.
# Можно запускать из любой папки — скрипт сам перейдёт в корень проекта.
# Использование:
#   ./scripts/upload-to-host.sh [user@host]           — только загрузить файлы
#   ./scripts/upload-to-host.sh [user@host] update     — загрузить и обновить бэкенд на сервере
#   ./scripts/upload-to-host.sh [user@host] deploy    — загрузить и полный передеплой
# Пример: ./scripts/upload-to-host.sh root@89.19.212.79 update

set -euo pipefail
HOST="${1:-root@89.19.212.79}"
MODE="${2:-}"
REMOTE_DIR="/opt/trading-bot"

# Перейти в корень проекта (каталог, в котором лежит папка scripts)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "$PROJECT_ROOT"

echo "Project root: ${PROJECT_ROOT}"
echo "Uploading to ${HOST}:${REMOTE_DIR}"
echo "Excluding: .env, venv, node_modules, certbot, pgdata, redisdata, .git"
echo ""

rsync -avz --progress \
  --exclude='.env' \
  --exclude='.git' \
  --exclude='venv/' \
  --exclude='.venv/' \
  --exclude='node_modules/' \
  --exclude='certbot_conf/' \
  --exclude='certbot_www/' \
  --exclude='pgdata/' \
  --exclude='redisdata/' \
  --exclude='__pycache__/' \
  --exclude='.pytest_cache/' \
  --exclude='dist/' \
  --exclude='.DS_Store' \
  ./ "${HOST}:${REMOTE_DIR}/"

echo ""
echo "Upload done."

if [ "$MODE" = "update" ]; then
  echo "Running on server: ./scripts/deploy.sh update"
  ssh "$HOST" "cd ${REMOTE_DIR} && ./scripts/deploy.sh update"
  echo "Update complete."
elif [ "$MODE" = "deploy" ]; then
  echo "Running on server: ./scripts/deploy.sh deploy"
  ssh "$HOST" "cd ${REMOTE_DIR} && ./scripts/deploy.sh deploy"
  echo "Deploy complete."
else
  echo "Next steps on the server:"
  echo "  ssh ${HOST}"
  echo "  cd ${REMOTE_DIR}"
  echo "  ./scripts/deploy.sh update   # обновить только бэкенд"
  echo "  ./scripts/deploy.sh deploy   # полный передеплой (frontend + nginx + backend)"
  echo ""
fi
