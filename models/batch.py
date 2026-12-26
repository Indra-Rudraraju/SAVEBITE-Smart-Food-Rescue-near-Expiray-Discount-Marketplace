from datetime import timedelta

from extensions import db
from models.base import TimestampMixin, foreign_key


class ProductBatch(TimestampMixin, db.Model):
    """One delivery of a product: its own stock, date and price."""
    __tablename__ = "product_batches"
    __table_args__ = (
        db.UniqueConstraint("product_id", "batch_number"),
        db.CheckConstraint("quantity_available >= 0", name="quantity_available"),
        db.CheckConstraint("initial_quantity >= quantity_available", name="initial_quantity"),
        db.CheckConstraint("original_price > 0", name="original_price"),
        db.CheckConstraint("date_type IN ('best_before', 'use_by')", name="date_type"),
        db.Index("ix_product_batches_sellable", "sell_until", "is_active", "quantity_available"),
        db.Index("ix_product_batches_expiry_date", "expiry_date"),
    )

    id = db.Column(db.Integer, primary_key=True)
    product_id = foreign_key("products.id")
    batch_number = db.Column(db.String(60), nullable=False)
    initial_quantity = db.Column(db.Integer, nullable=False)
    quantity_available = db.Column(db.Integer, nullable=False)
    original_price = db.Column(db.Numeric(10, 2), nullable=False)
    date_type = db.Column(db.String(20), nullable=False)
    expiry_date = db.Column(db.Date, nullable=False)
    # Last date this batch may be sold: expiry_date - product.min_sale_days.
    # Stored so the catalogue can filter on an index; see refresh_sell_until().
    sell_until = db.Column(db.Date, nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    product = db.relationship("Product", back_populates="batches")

    def refresh_sell_until(self, min_sale_days=None):
        days = min_sale_days if min_sale_days is not None else self.product.min_sale_days
        self.sell_until = self.expiry_date - timedelta(days=max(1, days))

    @property
    def is_use_by(self):
        return self.date_type == "use_by"

    @property
    def date_label(self):
        return "Use by" if self.is_use_by else "Best before"
