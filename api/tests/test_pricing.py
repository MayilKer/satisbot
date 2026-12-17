"""Тесты расчёта заказа. Запуск: docker compose exec api pytest -q tests"""
from app.services.pricing import money, quote

RULES = {
    "pickup": {"fee": 0, "days": "bu gün / сегодня"},
    "courier": {"fee": 5, "free_from": 100, "days": "1 iş günü / 1 рабочий день"},
    "region": {"fee_min": 7, "fee_max": 12, "days": "2–4 iş günü / 2–4 рабочих дня"},
}


def test_pickup_is_free():
    q = quote(RULES, 129, 1, "pickup")
    assert q["delivery_fee_azn"] == 0
    assert q["total_azn"] == 129


def test_courier_paid_below_threshold():
    q = quote(RULES, 59, 1, "courier")
    assert q["delivery_fee_azn"] == 5
    assert q["total_azn"] == 64
    assert q["left_for_free_delivery_azn"] == 41


def test_courier_free_from_threshold():
    q = quote(RULES, 100, 1, "courier")  # ровно на пороге — уже бесплатно
    assert q["delivery_fee_azn"] == 0
    assert q["total_azn"] == 100
    assert "left_for_free_delivery_azn" not in q


def test_quantity_counts_towards_threshold():
    q = quote(RULES, 59, 2, "courier")  # 118 >= 100
    assert q["items_total_azn"] == 118
    assert q["delivery_fee_azn"] == 0
    assert q["total_azn"] == 118


def test_region_returns_range():
    q = quote(RULES, 199, 1, "region")
    assert q["delivery_fee_azn"] is None
    assert q["delivery_fee_range_azn"] == [7, 12]
    assert q["total_range_azn"] == [206, 211]


def test_unknown_delivery_and_no_price():
    assert "error" in quote(RULES, 199, 1, "drone")
    assert "error" in quote(RULES, None, 1, "pickup")


def test_money_rounds_half_up():
    assert money(2.675) == 2.68  # float(2.675) дал бы 2.67 из-за двоичной записи
    assert money(0.1 + 0.2) == 0.3