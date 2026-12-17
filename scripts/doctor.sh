#!/usr/bin/env bash
# Диагностика цепочки: Telegram -> туннель -> n8n -> API
# Запуск из корня проекта:  ./scripts/doctor.sh
cd "$(dirname "$0")/.." || exit 1

TOKEN=$(grep '^TELEGRAM_BOT_TOKEN=' .env | cut -d= -f2-)

echo "== 1. Контейнеры =="
docker compose ps --format 'table {{.Service}}\t{{.State}}\t{{.Status}}'

echo
echo "== 2. API =="
curl -s -o /dev/null -w "GET /health -> %{http_code} (200 = всё хорошо)\n" http://localhost:8000/health

echo
echo "== 3. Туннель =="
TUNNEL=$(docker compose logs cloudflared 2>/dev/null | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' | tail -1)
WEBHOOK=$(docker compose exec -T n8n printenv WEBHOOK_URL 2>/dev/null)
echo "адрес туннеля сейчас: ${TUNNEL:-не найден}"
echo "WEBHOOK_URL в n8n:    ${WEBHOOK:-пусто}"
if [ -z "$TUNNEL" ]; then
  echo "ПРОБЛЕМА: туннель не поднят"
elif [[ "$WEBHOOK" == "$TUNNEL"* ]]; then
  echo "OK: n8n знает актуальный адрес"
else
  echo "ПРОБЛЕМА: адрес туннеля сменился, n8n и Telegram используют старый"
fi

echo
echo "== 4. Что знает Telegram (токен в ответ не попадает) =="
if [ -z "$TOKEN" ]; then
  echo "TELEGRAM_BOT_TOKEN не найден в .env"
else
  curl -s "https://api.telegram.org/bot${TOKEN}/getWebhookInfo" | python3 -m json.tool
fi