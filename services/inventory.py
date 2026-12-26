"""Which batches can be sold, and every change to stock levels."""
from sqlalchemy import func, literal_column

from extensions import db
from models import Category, Product, ProductBatch, Store, User
from services import expiry
from services.discount import days_left, percent_sql, quote
from services.notification import notify


def batch_quote(batch):
    return quote(batch.original_price, batch.expiry_date, expiry.business_today())


def why_not_sellable(batch, quantity=1):
    """The reason a batch cannot be bought, or None if it can.

    Safety rules are checked first, and no discount can override them.
    """
    today = expiry.business_today()
    days = days_left(batch.expiry_date, today)
    if days < 1:
        return "This batch has expired and cannot be sold."
    if days < batch.product.min_sale_days:
        return "This batch is too close to its date to be sold safely."
    if not batch.is_active or not batch.product.is_listed:
        return "This item is no longer available."
    if batch.quantity_available < 1:
        return "This batch is sold out."
    if quantity > batch.quantity_available:
        return f"Only {batch.quantity_available} left in this batch."
    return None


def can_deliver(batch):
    """Use-by food on its last day is pickup only: a delivery could arrive late."""
    return not (batch.is_use_by
                and days_left(batch.expiry_date, expiry.business_today()) <= 1)


def sellable_filters():
    """The SQL form of why_not_sellable(). Needs the joins in sellable_query()."""
    return (
        ProductBatch.is_active.is_(True),
        ProductBatch.quantity_available > 0,
        ProductBatch.sell_until >= expiry.business_today(),
        Product.is_active.is_(True),
        Product.moderation_status == "approved",
        Category.is_active.is_(True),
        Store.approval_status == "approved",
        User.status == "active",
    )


def join_listing(query):
    return (query.join(Product, ProductBatch.product_id == Product.id)
            .join(Category, Product.category_id == Category.id)
            .join(Store, Product.store_id == Store.id)
            .join(User, Store.owner_id == User.id))


def search_listings(text=None, category_id=None, store_id=None, city=None, min_price=None,
                    max_price=None, min_discount=None, sort="deals"):
    """Best matching batch of each product, as a query of
    (ProductBatch, number of matching batches)."""
    percent = percent_sql(ProductBatch.expiry_date, expiry.business_today())
    # 0.01 is written as a literal so MySQL keeps this in exact decimal arithmetic.
    price = func.round(ProductBatch.original_price * (100 - percent) * literal_column("0.01"),
                       2, type_=db.Numeric(10, 2))

    matches = join_listing(db.session.query(
        ProductBatch.id.label("batch_id"),
        percent.label("percent"),
        price.label("price"),
        func.row_number().over(
            partition_by=ProductBatch.product_id,
            order_by=(price, ProductBatch.expiry_date, ProductBatch.id)).label("rank_no"),
        func.count(ProductBatch.id).over(
            partition_by=ProductBatch.product_id).label("batch_count"),
    ).select_from(ProductBatch)).filter(*sellable_filters())

    if text:
        escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like = f"%{escaped}%"
        matches = matches.filter(db.or_(
            Product.name.ilike(like, escape="\\"), Product.brand.ilike(like, escape="\\"),
            Category.name.ilike(like, escape="\\"), Store.name.ilike(like, escape="\\")))
    if category_id:
        matches = matches.filter(Product.category_id == category_id)
    if store_id:
        matches = matches.filter(Product.store_id == store_id)
    if city:
        matches = matches.filter(Store.city == city)
    if min_price is not None:
        matches = matches.filter(price >= min_price)
    if max_price is not None:
        matches = matches.filter(price <= max_price)
    if min_discount:
        matches = matches.filter(percent >= min_discount)

    best = matches.subquery()
    orders = {
        "deals": (best.c.percent.desc(), best.c.price),
        "price_low": (best.c.price,),
        "price_high": (best.c.price.desc(),),
        "expiry": (ProductBatch.expiry_date,),
        "newest": (ProductBatch.product_id.desc(),),
    }
    return (db.session.query(ProductBatch, best.c.batch_count)
            .join(best, best.c.batch_id == ProductBatch.id)
            .filter(best.c.rank_no == 1)
            .order_by(*orders.get(sort, orders["deals"]), ProductBatch.id))


def lock_batches(batch_ids):
    """Lock rows in id order, so two checkouts can never deadlock each other."""
    rows = (ProductBatch.query.filter(ProductBatch.id.in_(batch_ids))
            .order_by(ProductBatch.id).with_for_update()
            .execution_options(populate_existing=True).all())
    return {batch.id: batch for batch in rows}


def take_stock(batch, quantity):
    """Remove stock from a batch the caller has already locked."""
    if quantity < 1 or quantity > batch.quantity_available:
        raise ValueError("Not enough stock.")
    before = batch.quantity_available
    batch.quantity_available = before - quantity
    threshold = batch.product.low_stock_threshold
    if batch.quantity_available <= threshold < before or batch.quantity_available == 0:
        left = batch.quantity_available
        notify(batch.product.store.owner_id, "inventory",
               f"{batch.product.name} is {'sold out' if left == 0 else 'running low'}",
               f"Batch {batch.batch_number} has {left} left.",
               link=f"/store/products/{batch.product_id}")


def return_stock(order):
    """Put a rejected or cancelled order's units back into their batches."""
    batches = lock_batches([item.batch_id for item in order.items])
    for item in order.items:
        batches[item.batch_id].quantity_available += item.quantity


def adjust_stock(batch, seen_quantity, new_quantity):
    """Apply a store's stock edit as a change, not an overwrite.

    If customers bought units while the form was open, those sales are kept.
    """
    change = new_quantity - seen_quantity
    if batch.quantity_available + change < 0:
        raise ValueError("Some of this stock was sold while you were editing. "
                         "Check the current quantity and try again.")
    batch.quantity_available += change
    batch.initial_quantity = max(batch.initial_quantity + change, batch.quantity_available)
