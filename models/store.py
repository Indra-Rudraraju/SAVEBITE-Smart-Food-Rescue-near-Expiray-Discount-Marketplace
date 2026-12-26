from extensions import db
from models.base import TimestampMixin, foreign_key, utcnow


class Store(TimestampMixin, db.Model):
    __tablename__ = "stores"
    __table_args__ = (
        db.CheckConstraint(
            "approval_status IN ('pending', 'approved', 'rejected', 'suspended')",
            name="approval_status"),
        db.CheckConstraint("delivery_fee >= 0", name="delivery_fee"),
        db.CheckConstraint("latitude IS NULL OR latitude BETWEEN -90 AND 90", name="latitude"),
        db.CheckConstraint("longitude IS NULL OR longitude BETWEEN -180 AND 180",
                           name="longitude"),
        db.Index("ix_stores_status_city", "approval_status", "city"),
    )

    id = db.Column(db.Integer, primary_key=True)
    owner_id = foreign_key("users.id", unique=True)
    name = db.Column(db.String(140), nullable=False)
    store_type = db.Column(db.String(30), nullable=False, default="grocery")
    description = db.Column(db.String(600))
    phone = db.Column(db.String(20), nullable=False)
    address = db.Column(db.String(300), nullable=False)
    city = db.Column(db.String(80), nullable=False)
    pincode = db.Column(db.String(10), nullable=False)
    latitude = db.Column(db.Numeric(9, 6))
    longitude = db.Column(db.Numeric(9, 6))
    opening_hours = db.Column(db.String(120))
    supports_delivery = db.Column(db.Boolean, nullable=False, default=False)
    delivery_fee = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    approval_status = db.Column(db.String(20), nullable=False, default="pending")

    owner = db.relationship("User", back_populates="store")
    products = db.relationship("Product", back_populates="store")
    approvals = db.relationship("StoreApproval", back_populates="store",
                                order_by="StoreApproval.id.desc()")

    @property
    def is_trading(self):
        """Only approved stores with an active owner may sell."""
        return self.approval_status == "approved" and self.owner.is_active


class StoreApproval(db.Model):
    """Append-only history of every approval decision for a store."""
    __tablename__ = "store_approvals"
    __table_args__ = (
        db.CheckConstraint(
            "decision IN ('submitted', 'approved', 'rejected', 'suspended')", name="decision"),
    )

    id = db.Column(db.Integer, primary_key=True)
    store_id = foreign_key("stores.id", index=True)
    reviewer_id = foreign_key("users.id", ondelete="SET NULL", nullable=True)
    decision = db.Column(db.String(20), nullable=False, default="submitted")
    note = db.Column(db.String(400))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    store = db.relationship("Store", back_populates="approvals")
    reviewer = db.relationship("User")
