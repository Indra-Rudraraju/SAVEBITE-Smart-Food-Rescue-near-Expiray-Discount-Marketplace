"""Business and food-waste figures, all calculated from database records.

How "estimated food rescued" is worked out
------------------------------------------
For every COMPLETED order, take the items that were bought with a near-expiry
discount (7 days or fewer left) and add up quantity x pack weight. The pack
weight is the figure the store typed in, copied onto the order at purchase.

It is an estimate, not a measurement. It assumes the food would otherwise have
been wasted and that the customer ate it, and SaveBite can check neither. Items
with no pack weight are left out. No carbon or water figure is derived from it.
"""
from datetime import date
from decimal import Decimal

from sqlalchemy import case, distinct, extract, func

from extensions import db
from models import Category, Order, OrderItem, Product, ProductBatch, Store, User
from services import expiry
from services.inventory import join_listing, sellable_filters


def _count(query):
    return query.order_by(None).count()


def _completed_items(store_id, *columns):
    query = (db.session.query(*columns).select_from(OrderItem)
             .join(Order, OrderItem.order_id == Order.id)
             .filter(Order.status == "completed"))
    return query.filter(Order.store_id == store_id) if store_id else query


def impact(store_id=None):
    rescued = OrderItem.discount_percent > 0
    units, rescued_units, grams, unweighed, savings, sales = _completed_items(
        store_id,
        func.sum(OrderItem.quantity),
        func.sum(case((rescued, OrderItem.quantity), else_=0)),
        func.sum(case((rescued, OrderItem.quantity * OrderItem.unit_weight_grams), else_=0)),
        func.sum(case((rescued & OrderItem.unit_weight_grams.is_(None), OrderItem.quantity),
                      else_=0)),
        func.sum((OrderItem.original_unit_price - OrderItem.unit_price) * OrderItem.quantity),
        func.sum(OrderItem.line_total),
    ).one()

    listed = join_listing(db.session.query(
        func.count(distinct(ProductBatch.product_id))).select_from(ProductBatch)
    ).filter(*sellable_filters())
    expired = (db.session.query(
        func.count(ProductBatch.id), func.sum(ProductBatch.quantity_available),
        func.sum(ProductBatch.quantity_available * ProductBatch.original_price))
        .join(Product).filter(ProductBatch.expiry_date <= expiry.business_today(),
                              ProductBatch.quantity_available > 0))
    if store_id:
        listed = listed.filter(Product.store_id == store_id)
        expired = expired.filter(Product.store_id == store_id)
    expired_batches, expired_units, expired_value = expired.one()

    return {
        "eligible_products": listed.scalar(),
        "units_sold": int(units or 0),
        "rescued_units": int(rescued_units or 0),
        "rescued_kg": (Decimal(int(grams or 0)) / 1000).quantize(Decimal("0.1")),
        "unweighed_units": int(unweighed or 0),
        "savings": Decimal(str(savings or 0)),
        "sales": Decimal(str(sales or 0)),
        "expired_batches": expired_batches,
        "expired_units": int(expired_units or 0),
        "expired_value": Decimal(str(expired_value or 0)),
    }


def sales_by_store():
    total = func.sum(OrderItem.line_total)
    return (_completed_items(None, Store.name, total, func.sum(OrderItem.quantity))
            .join(Store, Order.store_id == Store.id)
            .group_by(Store.id, Store.name).order_by(total.desc()).all())


def sales_by_category(store_id=None):
    total = func.sum(OrderItem.line_total)
    return (_completed_items(store_id, Category.name, total, func.sum(OrderItem.quantity))
            .join(Product, OrderItem.product_id == Product.id)
            .join(Category, Product.category_id == Category.id)
            .group_by(Category.id, Category.name).order_by(total.desc()).all())


def monthly_orders(store_id=None, months=6):
    """Orders placed and completed sales per month, oldest first, with no gaps."""
    today = expiry.business_today()
    periods = []
    year, month = today.year, today.month
    for _ in range(months):
        periods.append((year, month))
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    periods.reverse()

    y, m = extract("year", Order.order_date), extract("month", Order.order_date)
    query = (db.session.query(
        y, m, func.count(Order.id),
        func.sum(case((Order.status == "completed", Order.subtotal), else_=0)))
        .filter(Order.order_date >= date(*periods[0], 1)))
    if store_id:
        query = query.filter(Order.store_id == store_id)
    found = {(int(r[0]), int(r[1])): (r[2], Decimal(str(r[3] or 0)))
             for r in query.group_by(y, m).all()}
    return [{"label": date(*p, 1).strftime("%b %Y"), "orders": found.get(p, (0, 0))[0],
             "sales": found.get(p, (0, Decimal("0.00")))[1]} for p in periods]


def platform_counts():
    today = expiry.business_today()
    stock = ProductBatch.query.filter(ProductBatch.quantity_available > 0)
    return {
        "users": User.query.count(),
        "customers": User.query.filter_by(role="customer").count(),
        "stores": Store.query.count(),
        "pending_stores": Store.query.filter_by(approval_status="pending").count(),
        "approved_stores": Store.query.filter_by(approval_status="approved").count(),
        "products": Product.query.count(),
        "active_batches": _count(stock.filter(ProductBatch.is_active.is_(True),
                                              ProductBatch.sell_until >= today)),
        "expired_batches": _count(stock.filter(ProductBatch.expiry_date <= today)),
        "orders": Order.query.count(),
        "completed_orders": Order.query.filter_by(status="completed").count(),
    }
