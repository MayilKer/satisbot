#!/usr/bin/env bash
# Чинит Telegram-бота после сна ноутбука: новый туннель -> .env -> n8n -> webhook.
# Запуск из корня проекта:  ./scripts/refresh_tunnel.sh
set -u
cd "$(dirname "$0")/.." || exit 1

TOKEN=$(grep '^TELEGRAM_BOT_TOKEN=' .env | cut -d= -f2-)
tg_url() { curl -s "https://api.telegram.org/bot${TOKEN}/getWebhookInfo" | python3 -c 'import sys,json; print(json.load(sys.stdin)["result"].get("url",""))'; }
tg_error() { curl -s "https://api.telegram.org/bot${TOKEN}/getWebhookInfo" | python3 -c 'import sys,json; print(json.load(sys.stdin)["result"].get("last_error_message",""))'; }
current_tunnel() { docker compose logs cloudflared 2>/dev/null | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' | tail -1; }

echo "== 1. Docker =="
docker compose up -d >/dev/null 2>&1 || { echo "Docker не запущен: открой Docker Desktop и повтори"; exit 1; }
echo "контейнеры запущены"

echo
echo "== 2. Жив ли текущий туннель =="
TUNNEL=$(current_tunnel)
CODE=$(curl -s -o /dev/null -m 10 -w "%{http_code}" "${TUNNEL:-http://invalid}/healthz")
WEBHOOK=$(tg_url)
echo "туннель: ${TUNNEL:-нет}  (healthz: $CODE)"
echo "Telegram шлёт на: ${WEBHOOK:-никуда}"
if [ "$CODE" = "200" ] && [[ -n "$WEBHOOK" && "$WEBHOOK" == "$TUNNEL"* ]] && [ -z "$(tg_error)" ]; then
  echo "Всё в порядке, чинить нечего."
  exit 0
fi

echo
echo "== 3. Новый туннель =="
docker compose restart cloudflared >/dev/null
NEW=""
for _ in $(seq 1 12); do
  sleep 5
  NEW=$(current_tunnel)
  [ -n "$NEW" ] && [ "$NEW" != "$TUNNEL" ] && break
done
[ -z "$NEW" ] || [ "$NEW" = "$TUNNEL" ] && { echo "Туннель не поднялся, смотри: docker compose logs cloudflared --tail 30"; exit 1; }
echo "новый адрес: $NEW"

echo
echo "== 4. Ждём, пока адрес появится в публичном DNS (иначе Telegram запомнит «адреса нет») =="
HOST=${NEW#https://}
for i in $(seq 1 24); do
  if dig +short @1.1.1.1 "$HOST" | grep -q . && dig +short @8.8.8.8 "$HOST" | grep -q .; then
    echo "DNS готов"
    break
  fi
  echo "  ещё нет... ($((i * 5)) с)"
  sleep 5
done

echo
echo "== 5. .env и n8n =="
sed -i '' "s|^N8N_WEBHOOK_URL=.*|N8N_WEBHOOK_URL=${NEW}/|" .env
docker compose up -d n8n >/dev/null
echo "n8n пересоздан, при старте он сам зарегистрирует webhook в Telegram"
sleep 25

echo
echo "== 6. Проверка =="
WEBHOOK=$(tg_url)
ERR=$(tg_error)
echo "Telegram шлёт на: ${WEBHOOK:-никуда}"
if [[ -n "$WEBHOOK" && "$WEBHOOK" == "$NEW"* ]] && [ -z "$ERR" ]; then
  echo "Готово: напиши боту в Telegram."
else
  echo "Webhook не зарегистрировался${ERR:+: $ERR}"
  echo "Открой n8n (localhost:5678) -> workflow «SatışBot» -> Unpublish -> Publish"
fi