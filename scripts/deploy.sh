#!/bin/bash
set -euo pipefail

# ══════════════════════════════════════════════════════════════
# HL AI Trading Bot — Deployment Script
# ══════════════════════════════════════════════════════════════
# Usage:
#   ./scripts/deploy.sh          — full deploy (build + up)
#   ./scripts/deploy.sh update   — rebuild & restart backend only
#   ./scripts/deploy.sh ssl      — obtain SSL certificate
#   ./scripts/deploy.sh logs     — show logs
# ══════════════════════════════════════════════════════════════

COMPOSE="docker compose -f docker-compose.prod.yml"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

log() { echo -e "${GREEN}[DEPLOY]${NC} $1"; }
warn() { echo -e "${YELLOW}[WARN]${NC} $1"; }
err() { echo -e "${RED}[ERROR]${NC} $1"; exit 1; }

# Check .env exists
if [ ! -f .env ]; then
    err ".env file not found! Copy .env.example to .env and fill in values."
fi

# Load .env
set -a; source .env; set +a

# Validate required vars
[ -z "${APP_SECRET_KEY:-}" ] && err "APP_SECRET_KEY is not set in .env"
[ -z "${POSTGRES_PASSWORD:-}" ] && err "POSTGRES_PASSWORD is not set in .env"
[ -z "${TELEGRAM_BOT_TOKEN:-}" ] && err "TELEGRAM_BOT_TOKEN is not set in .env"
[ -z "${DOMAIN:-}" ] && err "DOMAIN is not set in .env"
[ -z "${OPENAI_API_KEY:-}" ] && warn "OPENAI_API_KEY is not set — strategy parsing won't work"

case "${1:-deploy}" in

    # ── Obtain SSL certificate (run once before first deploy) ──
    ssl)
        log "Obtaining SSL certificate for ${DOMAIN}..."

        # Start nginx temporarily for ACME challenge (HTTP only)
        # Create a temporary nginx config without SSL
        docker run --rm -it \
            -v "$(pwd)/certbot_conf:/etc/letsencrypt" \
            -v "$(pwd)/certbot_www:/var/www/certbot" \
            -p 80:80 \
            certbot/certbot certonly \
            --standalone \
            --preferred-challenges http \
            --email "admin@${DOMAIN}" \
            --agree-tos \
            --no-eff-email \
            -d "${DOMAIN}"

        log "SSL certificate obtained! Now run: ./scripts/deploy.sh"
        ;;

    # ── Full deploy ────────────────────────────────────────────
    deploy)
        log "Starting full deployment..."

        # Build all images
        log "Building Docker images..."
        $COMPOSE build

        # Start services
        log "Starting services..."
        $COMPOSE up -d

        # Wait for backend health (via nginx; backend has no exposed port in prod)
        log "Waiting for backend to start..."
        sleep 15

        if curl -sf "https://${DOMAIN}/health" > /dev/null 2>&1; then
            log "Backend is healthy!"
        else
            warn "Backend may still be starting or DOMAIN not reachable. Check: ./scripts/deploy.sh logs"
        fi

        log "Deployment complete!"
        log ""
        _domain="${DOMAIN#https://}"
        _domain="${_domain#http://}"
        log "  TMA:  https://${_domain}"
        log "  API:  https://${_domain}/api/"
        log ""
        log "  Logs: ./scripts/deploy.sh logs"
        ;;

    # ── Update backend only ────────────────────────────────────
    update)
        log "Rebuilding and restarting backend..."
        $COMPOSE build backend
        $COMPOSE up -d backend
        log "Backend updated!"
        ;;

    # ── Show logs ──────────────────────────────────────────────
    logs)
        $COMPOSE logs -f --tail=100 ${2:-}
        ;;

    # ── Stop all ───────────────────────────────────────────────
    stop)
        log "Stopping all services..."
        $COMPOSE down
        log "All services stopped."
        ;;

    # ── Status ─────────────────────────────────────────────────
    status)
        $COMPOSE ps
        ;;

    # ── Start (up -d if something stopped) ──────────────────────
    start)
        log "Starting all services..."
        $COMPOSE up -d
        log "Done. Check: $0 status"
        ;;

    *)
        echo "Usage: $0 {deploy|update|ssl|logs|stop|status|start}"
        exit 1
        ;;
esac
