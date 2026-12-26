"""Expiry dates: what today is, what is about to expire, and who to tell.

Whether something has expired is always worked out from its date when it is
read, so an expired batch is blocked even if no scheduled job ever runs. The
sweep below only creates alerts.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from flask import current_app

from extensions import db
from models import Product, ProductBatch, Store
from services.discount import days_left
from services.notification import notify

ALERT_WINDOW_DAYS = 5


def business_timezone():
    return ZoneInfo(current_app.config["BUSINESS_TIMEZONE"])


def business_today():
    """Today's date in the business timezone. Every expiry check uses this."""
    return datetime.now(business_timezone()).date()


def expiry_buckets(store_id):
    """In-stock batches of one store, grouped for its dashboard."""
    today = business_today()
    batches = (ProductBatch.query.join(Product)
               .filter(Product.store_id == store_id,
                       ProductBatch.is_active.is_(True),
                       ProductBatch.quantity_available > 0,
                       ProductBatch.expiry_date <= today + timedelta(days=ALERT_WINDOW_DAYS))
               .order_by(ProductBatch.expiry_date).all())
    buckets = {"expired": [], "tomorrow": [], "two_days": [], "five_days": []}
    for batch in batches:
        days = days_left(batch.expiry_date, today)
        if days < 1:
            buckets["expired"].append(batch)
            continue
        # Cumulative: "within five days" includes what expires tomorrow.
        buckets["five_days"].append(batch)
        if days <= 2:
            buckets["two_days"].append(batch)
        if days == 1:
            buckets["tomorrow"].append(batch)
    return buckets


def _stage(days):
    if days < 1:
        return "expired", "has expired and has been taken off sale"
    if days == 1:
        return "1", "expires tomorrow (70% off)"
    if days == 2:
        return "2", "expires in 2 days (50% off)"
    return "5", f"expires in {days} days"


def run_expiry_sweep(store_id=None):
    """Raise one alert per batch per stage. Safe to run as often as you like."""
    today = business_today()
    query = (db.session.query(ProductBatch, Product, Store)
             .join(Product, ProductBatch.product_id == Product.id)
             .join(Store, Product.store_id == Store.id)
             .filter(ProductBatch.is_active.is_(True),
                     ProductBatch.quantity_available > 0,
                     ProductBatch.expiry_date <= today + timedelta(days=ALERT_WINDOW_DAYS)))
    if store_id is not None:
        query = query.filter(Store.id == store_id)

    created = 0
    for batch, product, store in query.all():
        stage, text = _stage(days_left(batch.expiry_date, today))
        created += notify(
            store.owner_id, "expiry", f"{product.name} {text.split(' and ')[0]}",
            f"Batch {batch.batch_number}: {batch.quantity_available} left, {text}.",
            link=f"/store/products/{product.id}",
            dedupe_key=f"expiry:{batch.id}:{batch.expiry_date.isoformat()}:{stage}")
    db.session.commit()
    return created
