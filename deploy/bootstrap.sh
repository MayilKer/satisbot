#!/usr/bin/env bash
# Первичное наполнение данных на новом сервере (или после docker compose down -v).
# Запуск из корня проекта:  ./deploy/bootstrap.sh
set -euo pipefail
cd "$(dirname "$0")/.."
DC="docker compose -f docker-compose.yml -f docker-compose.prod.yml"

echo "== 1. Магазин (настройки, правила доставки, чат операторов)"
$DC exec -T api python -m app.seed

echo "== 2. Каталог из MSSQL + демо-цены"
$DC exec -T api python -m scraper.import_catalog --store "Marthouse" --demo-prices

echo "== 3. FAQ"
$DC exec -T api python -m scraper.load_faq --store "Marthouse" --file scraper/faq_marthouse.yaml

echo "== 4. Векторный индекс (Voyage -> Qdrant)"
$DC exec -T api python -m scraper.index_catalog --store "Marthouse"

echo "== 5. Проверка"
$DC exec -T api python -m pytest -q tests
$DC exec -T api python -m eval.understand_eval | tail -1
echo "Готово."