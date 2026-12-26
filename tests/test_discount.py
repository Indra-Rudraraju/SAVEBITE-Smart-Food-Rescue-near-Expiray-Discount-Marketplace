from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from extensions import db
from models import ProductBatch
from services import expiry
from services.discount import discount_percent, percent_sql, quote

TODAY = date(2026, 3, 10)


@pytest.mark.parametrize("days, percent, price", [
    (30, 0, "100.00"), (8, 0, "100.00"),
    (7, 10, "90.00"), (6, 10, "90.00"), (5, 10, "90.00"),
    (4, 20, "80.00"), (3, 20, "80.00"),
    (2, 50, "50.00"), (1, 70, "30.00"),
])
def test_policy(days, percent, price):
    result = quote("100", TODAY + timedelta(days=days), TODAY)
    assert (result.days_left, result.percent, result.final_price) == (
        days, percent, Decimal(price))
    assert not result.is_expired


@pytest.mark.parametrize("days", [0, -1, -400])
def test_expired_has_no_price(days):
    result = quote("100", TODAY + timedelta(days=days), TODAY)
    assert result.is_expired and result.percent is None and result.final_price is None


def test_rounds_half_up_to_paise():
    assert quote("0.15", TODAY + timedelta(days=2), TODAY).final_price == Decimal("0.08")
    assert quote("33.33", TODAY + timedelta(days=1), TODAY).final_price == Decimal("10.00")


def test_price_changes_as_days_pass():
    expires = TODAY + timedelta(days=8)
    seen = [quote("100", expires, TODAY + timedelta(days=n)).percent for n in range(9)]
    assert seen == [0, 10, 10, 10, 20, 20, 50, 70, None]


def test_sql_policy_matches_python(app, make):
    product = make.product(make.store())
    for days in range(1, 12):
        make.batch(product, days=days)
    with app.app_context():
        today = expiry.business_today()
        rows = db.session.query(ProductBatch.expiry_date,
                                percent_sql(ProductBatch.expiry_date, today)).all()
        assert len(rows) == 11
        for expires, percent in rows:
            assert percent == discount_percent((expires - today).days)


def test_today_uses_business_timezone(app, monkeypatch):
    class LateEvening(datetime):
        @classmethod
        def now(cls, tz=None):  # 20:00 UTC is already the next day in India
            return datetime(2026, 3, 10, 20, 0, tzinfo=timezone.utc).astimezone(tz)
    monkeypatch.setattr(expiry, "datetime", LateEvening)
    with app.app_context():
        assert expiry.business_today() == date(2026, 3, 11)
