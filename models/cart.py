from extensions import db
from models.base import TimestampMixin, foreign_key, utcnow


class Cart(TimestampMixin, db.Model):
    __tablename__ = "cart"

    id = db.Column(db.Integer, primary_key=True)
    user_id = foreign_key("users.id", unique=True)

    items = db.relationship("CartItem", back_populates="cart", cascade="all, delete-orphan",
                            passive_deletes=True, order_by="CartItem.id")


class CartItem(TimestampMixin, db.Model):
    """Holds no price: prices are always recalculated from the batch."""
    __tablename__ = "cart_items"
    __table_args__ = (
        db.UniqueConstraint("cart_id", "batch_id"),
        db.CheckConstraint("quantity > 0", name="quantity"),
    )

    id = db.Column(db.Integer, primary_key=True)
    cart_id = foreign_key("cart.id")
    batch_id = foreign_key("product_batches.id", index=True)
    quantity = db.Column(db.Integer, nullable=False)

    cart = db.relationship("Cart", back_populates="items")
    batch = db.relationship("ProductBatch")


class WishlistItem(db.Model):
    __tablename__ = "wishlist"
    __table_args__ = (db.UniqueConstraint("user_id", "product_id"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = foreign_key("users.id")
    product_id = foreign_key("products.id", index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    product = db.relationship("Product")
