from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db
from models.base import TimestampMixin


class User(UserMixin, TimestampMixin, db.Model):
    __tablename__ = "users"
    __table_args__ = (
        db.CheckConstraint("role IN ('customer', 'store_owner', 'admin')", name="role"),
        db.CheckConstraint("status IN ('active', 'suspended')", name="status"),
        db.Index("ix_users_role_status", "role", "status"),
    )

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(190), nullable=False, unique=True)
    phone = db.Column(db.String(20))
    address = db.Column(db.String(300))
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="customer")
    status = db.Column(db.String(20), nullable=False, default="active")

    store = db.relationship("Store", back_populates="owner", uselist=False)
    orders = db.relationship("Order", back_populates="customer")

    @property
    def is_active(self):
        return self.status == "active"

    @property
    def is_customer(self):
        return self.role == "customer"

    @property
    def is_store_owner(self):
        return self.role == "store_owner"

    @property
    def is_admin(self):
        return self.role == "admin"

    @property
    def first_name(self):
        return self.full_name.split()[0]

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
