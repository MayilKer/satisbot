from datetime import datetime, timedelta, timezone

from app.services.conversations import hours_since

NOW = datetime(2026, 12, 17, 9, 0, tzinfo=timezone.utc)


def test_no_previous_message():
    assert hours_since(None, NOW) == 0.0


def test_regular_gap():
    assert hours_since(NOW - timedelta(hours=14), NOW) == 14.0


def test_clock_skew_is_not_negative():
    assert hours_since(NOW + timedelta(minutes=5), NOW) == 0.0