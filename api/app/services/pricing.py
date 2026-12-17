"""Расчёт заказа: цена × количество + доставка. Чистые функции, без БД и LLM -> легко тестировать.

Правила доставки хранятся у магазина (stores.delivery_rules), пример:
{
  "pickup":  {"fee": 0, "days": "bu gün / сегодня"},
  "courier": {"fee": 5, "free_from": 100, "days": "1 iş günü / 1 рабочий день"},
  "region":  {"fee_min": 7, "fee_max": 12, "days": "2–4 iş günü / 2–4 рабочих дня"}
}
"""
from decimal import ROUND_HALF_UP, Decimal


def d(value) -> Decimal:
    """Любое число -> Decimal через строку (Decimal(0.1) дал бы 0.1000000000000000055...)."""
    return Decimal(str(value))


def money(value) -> float:
    """Округление до копеек по-бухгалтерски: 2.675 -> 2.68."""
    return float(d(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def quote(rules: dict, unit_price, quantity: int, delivery: str) -> dict:
    """Итог заказа. Модель показывает эти цифры покупателю и ничего не считает сама."""
    if unit_price is None:
        return {"error": "У товара нет цены. Предложи уточнить у менеджера."}
    rule = (rules or {}).get(delivery)
    if rule is None:
        return {"error": f"Способ получения «{delivery}» в этом магазине недоступен."}

    items = d(unit_price) * quantity
    result = {
        "unit_price_azn": money(unit_price),
        "quantity": quantity,
        "items_total_azn": money(items),
        "delivery": delivery,
        "delivery_days": rule.get("days"),
    }

    # Доставка с диапазоном (регионы): точную сумму назовёт менеджер
    if "fee_min" in rule:
        result.update(
            delivery_fee_azn=None,
            delivery_fee_range_azn=[money(rule["fee_min"]), money(rule["fee_max"])],
            total_range_azn=[money(items + d(rule["fee_min"])), money(items + d(rule["fee_max"]))],
            note="Точную стоимость доставки в регион назовёт менеджер.",
        )
        return result

    fee = d(rule.get("fee", 0))
    free_from = rule.get("free_from")

    if free_from is not None and items >= d(free_from):
        fee = Decimal("0")
    if free_from is not None and fee > 0:
        result["free_delivery_from_azn"] = money(free_from)
        result["left_for_free_delivery_azn"] = money(d(free_from) - items)

    result["delivery_fee_azn"] = money(fee)
    result["total_azn"] = money(items + fee)
    return result