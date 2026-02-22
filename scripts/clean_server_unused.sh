#!/bin/bash
# ─────────────────────────────────────────────────────────────────────────────
# Удаление неиспользуемых файлов на сервере после деплоя.
# Запускать из корня проекта на сервере: ./scripts/clean_server_unused.sh
# Билд уже собран — контейнеры не используют эти файлы.
# ─────────────────────────────────────────────────────────────────────────────

set -euo pipefail

cd "$(dirname "$0")/.."
ROOT="$(pwd)"

if [ ! -f "docker-compose.prod.yml" ]; then
    echo "Запустите скрипт из корня проекта (где лежит docker-compose.prod.yml)."
    exit 1
fi

# Список путей для удаления (относительно корня проекта)
BACKEND_API="${ROOT}/backend/app/api"
BACKEND_MARKETPLACE_SVC="${ROOT}/backend/app/core/marketplace_service.py"
BACKEND_FEED_SVC="${ROOT}/backend/app/core/feed_service.py"
BACKEND_MODEL_SOCIAL="${ROOT}/backend/app/models/social.py"
# Frontend Marketplace/Feed не удаляем — без них ломается npm run build при деплое
# Опционально: тесты и кэши (на сервере не нужны для запуска)
BACKEND_TESTS="${ROOT}/backend/tests"
BACKEND_PYCACHE="${ROOT}/backend/app/__pycache__"
DOCS="${ROOT}/docs"

echo "Будут удалены неиспользуемые файлы/папки:"
echo "  Backend (REST API и сервисы не используются в текущем билде):"
[ -d "$BACKEND_API" ]                 && echo "    - app/api/"
[ -f "$BACKEND_MARKETPLACE_SVC" ]     && echo "    - app/core/marketplace_service.py"
[ -f "$BACKEND_FEED_SVC" ]            && echo "    - app/core/feed_service.py"
[ -f "$BACKEND_MODEL_SOCIAL" ]        && echo "    - app/models/social.py"
echo "  Дополнительно (тесты и кэш не нужны на сервере):"
[ -d "$BACKEND_TESTS" ]               && echo "    - backend/tests/"
[ -d "$DOCS" ]                        && echo "    - docs/"
echo ""

if [ "${1:-}" != "--yes" ]; then
    echo "Запустите с флагом --yes для удаления: ./scripts/clean_server_unused.sh --yes"
    exit 0
fi

rm -rf "$BACKEND_API"
rm -f  "$BACKEND_MARKETPLACE_SVC" "$BACKEND_FEED_SVC" "$BACKEND_MODEL_SOCIAL"
rm -rf "$BACKEND_TESTS" "$DOCS"
# Очистить __pycache__ рекурсивно в backend
find "${ROOT}/backend" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true

echo "Готово. Неиспользуемые файлы удалены."
