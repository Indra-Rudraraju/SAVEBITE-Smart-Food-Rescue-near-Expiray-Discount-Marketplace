"""The SaveBite discount engine.

This module is the only place that knows the discount policy:

    more than 7 days left    0%
    5-7 days                10%
    3-4 days                20%
    2 days                  50%
    1 day                   70%
    0 days or past          not sellable

"Days left" is a whole number of calendar days: expiry date minus today's date
in the business timezone. Something dated tomorrow has 1 day left; something
dated today has 0 and can no longer be sold.
"""
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import and_, case

# (fewest days, most days, percent off). Days above the last tier get 0%.
TIERS = (
    (1, 1, 70),
    (2, 2, 50),
    (3, 4, 20),
    (5, 7, 10),
)
NEAR_EXPIRY_DAYS = TIERS[-1][1]
PAISE = Decimal("0.01")


@dataclass(frozen=True)
class Quote:
    """The price of one unit of a batch on a given day."""
    days_left: int
    original_price: Decimal
    percent: int | None         # None when the batch is expired
    final_price: Decimal | None

    @property
    def is_expired(self):
        return self.percent is None

    @property
    def saving(self):
        return Decimal("0.00") if self.is_expired else self.original_price - self.final_price


def money(value):
    return Decimal(value).quantize(PAISE, rounding=ROUND_HALF_UP)


def days_left(expiry_date: date, today: date) -> int:
    return (expiry_date - today).days


def discount_percent(days: int) -> int | None:
    """Percent off for the days left, or None if it must not be sold."""
    if days < 1:
        return None
    for fewest, most, percent in TIERS:
        if fewest <= days <= most:
            return percent
    return 0


def quote(original_price, expiry_date: date, today: date) -> Quote:
    original = money(original_price)
    days = days_left(expiry_date, today)
    percent = discount_percent(days)
    final = None if percent is None else money(original * (100 - percent) / 100)
    return Quote(days, original, percent, final)


def percent_sql(expiry_column, today: date):
    """The same policy as a SQL expression, for filtering and sorting.

    Built from TIERS so it cannot drift from discount_percent(). Only meaningful
    for rows already restricted to unexpired batches.
    """
    return case(
        *((and_(expiry_column >= today + timedelta(days=fewest),
                expiry_column <= today + timedelta(days=most)), percent)
          for fewest, most, percent in TIERS),
        else_=0,
    )
