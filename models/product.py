from extensions import db
from models.base import TimestampMixin, foreign_key


class Product(TimestampMixin, db.Model):
    """What is being sold. Stock, dates and prices live on ProductBatch."""
    __tablename__ = "products"
    __table_args__ = (
        db.CheckConstraint("original_price > 0", name="original_price"),
        db.CheckConstraint("unit_weight_grams IS NULL OR unit_weight_grams > 0",
                           name="unit_weight"),
        db.CheckConstraint("min_sale_days BETWEEN 1 AND 30", name="min_sale_days"),
        db.CheckConstraint("low_stock_threshold >= 0", name="low_stock"),
        db.CheckConstraint("storage_type IN ('ambient', 'chilled', 'frozen')",
                           name="storage_type"),
        db.CheckConstraint("moderation_status IN ('approved', 'blocked')", name="moderation"),
        db.Index("ix_products_visibility", "store_id", "is_active", "moderation_status"),
    )

    id = db.Column(db.Integer, primary_key=True)
    store_id = foreign_key("stores.id")
    category_id = foreign_key("categories.id", ondelete="RESTRICT", index=True)
    name = db.Column(db.String(140), nullable=False, index=True)
    brand = db.Column(db.String(80))
    description = db.Column(db.Text, nullable=False)
    unit_label = db.Column(db.String(40), nullable=False)
    unit_weight_grams = db.Column(db.Integer)
    original_price = db.Column(db.Numeric(10, 2), nullable=False)
    image = db.Column(db.String(200))
    storage_type = db.Column(db.String(20), nullable=False, default="ambient")
    storage_instructions = db.Column(db.String(300), nullable=False)
    # Stop selling when fewer than this many days remain. 1 is the platform
    # minimum; stores raise it for foods that need a longer safety margin.
    min_sale_days = db.Column(db.Integer, nullable=False, default=1)
    low_stock_threshold = db.Column(db.Integer, nullable=False, default=5)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    moderation_status = db.Column(db.String(20), nullable=False, default="approved")
    moderation_note = db.Column(db.String(400))

    store = db.relationship("Store", back_populates="products")
    category = db.relationship("Category", back_populates="products")
    batches = db.relationship("ProductBatch", back_populates="product",
                              cascade="all, delete-orphan", passive_deletes=True,
                              order_by="ProductBatch.expiry_date")
    reviews = db.relationship("ProductReview", back_populates="product",
                              cascade="all, delete-orphan", passive_deletes=True,
                              order_by="ProductReview.id.desc()")

    @property
    def image_file(self):
        return self.image or self.category.image

    @property
    def is_listed(self):
        return (self.is_active and self.moderation_status == "approved"
                and self.category.is_active and self.store.is_trading)


class ProductReview(TimestampMixin, db.Model):
    __tablename__ = "product_reviews"
    __table_args__ = (
        db.UniqueConstraint("user_id", "product_id"),
        db.CheckConstraint("rating BETWEEN 1 AND 5", name="rating"),
    )

    id = db.Column(db.Integer, primary_key=True)
    product_id = foreign_key("products.id", index=True)
    user_id = foreign_key("users.id")
    rating = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.String(600))

    product = db.relationship("Product", back_populates="reviews")
    user = db.relationship("User")
