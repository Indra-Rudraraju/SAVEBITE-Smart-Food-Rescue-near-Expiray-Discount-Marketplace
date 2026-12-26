from extensions import db
from models.base import TimestampMixin, foreign_key

STATUS_LABELS = {
    "pending": "Pending",
    "accepted": "Accepted",
    "rejected": "Rejected",
    "preparing": "Preparing",
    "ready": "Ready for pickup",
    "dispatched": "Dispatched",
    "completed": "Completed",
    "cancelled": "Cancelled",
}


class Order(TimestampMixin, db.Model):
    """An order with one store. A multi-store cart becomes several orders."""
    __tablename__ = "orders"
    __table_args__ = (
        # A checkout form can only ever produce one order per store.
        db.UniqueConstraint("checkout_token", "store_id"),
        db.CheckConstraint(
            "status IN ('pending', 'accepted', 'rejected', 'preparing', 'ready', "
            "'dispatched', 'completed', 'cancelled')", name="status"),
        db.CheckConstraint("fulfilment IN ('pickup', 'delivery')", name="fulfilment"),
        db.CheckConstraint("payment_method IN ('cash_on_pickup', 'sandbox')",
                           name="payment_method"),
        db.CheckConstraint("payment_status IN ('unpaid', 'paid', 'refunded')",
                           name="payment_status"),
        db.CheckConstraint("total >= 0", name="total"),
        db.Index("ix_orders_customer_id_order_date", "customer_id", "order_date"),
        db.Index("ix_orders_store_id_status", "store_id", "status"),
        db.Index("ix_orders_status_order_date", "status", "order_date"),
    )

    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(24), nullable=False, unique=True)
    checkout_token = db.Column(db.String(36), nullable=False)
    customer_id = foreign_key("users.id", ondelete="RESTRICT")
    store_id = foreign_key("stores.id", ondelete="RESTRICT")
    status = db.Column(db.String(20), nullable=False, default="pending")
    fulfilment = db.Column(db.String(20), nullable=False)
    contact_name = db.Column(db.String(120), nullable=False)
    contact_phone = db.Column(db.String(20), nullable=False)
    delivery_address = db.Column(db.String(300))
    customer_note = db.Column(db.String(300))
    status_reason = db.Column(db.String(300))
    payment_method = db.Column(db.String(20), nullable=False)
    payment_status = db.Column(db.String(20), nullable=False, default="unpaid")
    original_total = db.Column(db.Numeric(10, 2), nullable=False)
    subtotal = db.Column(db.Numeric(10, 2), nullable=False)
    delivery_fee = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    total = db.Column(db.Numeric(10, 2), nullable=False)
    order_date = db.Column(db.Date, nullable=False)  # in the business timezone
    accepted_at = db.Column(db.DateTime)
    preparing_at = db.Column(db.DateTime)
    ready_at = db.Column(db.DateTime)
    dispatched_at = db.Column(db.DateTime)
    completed_at = db.Column(db.DateTime)
    closed_at = db.Column(db.DateTime)  # rejected or cancelled

    customer = db.relationship("User", back_populates="orders")
    store = db.relationship("Store")
    items = db.relationship("OrderItem", back_populates="order", cascade="all, delete-orphan",
                            passive_deletes=True, order_by="OrderItem.id")

    @property
    def status_label(self):
        return STATUS_LABELS[self.status]

    @property
    def savings(self):
        return self.original_total - self.subtotal

    @property
    def item_count(self):
        return sum(item.quantity for item in self.items)


class OrderItem(db.Model):
    """A snapshot. Later price, discount or product edits never change it."""
    __tablename__ = "order_items"
    __table_args__ = (
        db.CheckConstraint("quantity > 0", name="quantity"),
        db.CheckConstraint("discount_percent IN (0, 10, 20, 50, 70)", name="discount"),
    )

    id = db.Column(db.Integer, primary_key=True)
    order_id = foreign_key("orders.id", index=True)
    product_id = foreign_key("products.id", ondelete="RESTRICT", index=True)
    batch_id = foreign_key("product_batches.id", ondelete="RESTRICT", index=True)
    product_name = db.Column(db.String(140), nullable=False)
    unit_label = db.Column(db.String(40), nullable=False)
    batch_number = db.Column(db.String(60), nullable=False)
    date_type = db.Column(db.String(20), nullable=False)
    expiry_date = db.Column(db.Date, nullable=False)
    unit_weight_grams = db.Column(db.Integer)
    quantity = db.Column(db.Integer, nullable=False)
    original_unit_price = db.Column(db.Numeric(10, 2), nullable=False)
    discount_percent = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.Numeric(10, 2), nullable=False)
    line_total = db.Column(db.Numeric(10, 2), nullable=False)

    order = db.relationship("Order", back_populates="items")
    product = db.relationship("Product")
    batch = db.relationship("ProductBatch")
