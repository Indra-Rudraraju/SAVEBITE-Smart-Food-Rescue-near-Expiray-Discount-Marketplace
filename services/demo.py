"""Keeps the demo shop from database/seed.sql in date."""
import re
from datetime import timedelta

from extensions import db
from models import Product, ProductBatch, Store, User
from services import expiry

DEMO_DOMAIN = "@demo.savebite.example"
SEEDED_BATCH = re.compile(r"[A-Z]{2}-[ABC]\d\d")
# seed.sql gives this batch a date of tomorrow, so it shows how old the data is.
REFERENCE_BATCH = "SA-A01"


def _demo_batches():
    return (ProductBatch.query.join(Product).join(Store).join(User)
            .filter(User.email.endswith(DEMO_DOMAIN)))


def refresh_demo_shop():
    """Move the seeded batches forward to today and restock them. Batches that
    people added themselves are left alone. Returns how many were changed."""
    # Locked, so two server processes cannot both move the dates.
    reference = (_demo_batches().filter(ProductBatch.batch_number == REFERENCE_BATCH)
                 .with_for_update().execution_options(populate_existing=True).first())
    if reference is None:
        db.session.rollback()
        return 0
    days = (expiry.business_today() + timedelta(days=1) - reference.expiry_date).days
    if days < 1:
        db.session.rollback()
        return 0
    seeded = [b for b in _demo_batches() if SEEDED_BATCH.fullmatch(b.batch_number)]
    for batch in seeded:
        batch.expiry_date += timedelta(days=days)
        batch.refresh_sell_until()
        batch.quantity_available = batch.initial_quantity
    db.session.commit()
    return len(seeded)
