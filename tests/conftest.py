"""Shared fixtures. Uses SQLite in memory unless TEST_DATABASE_URL is set."""
import os
import sys
from datetime import timedelta
from decimal import Decimal
from itertools import count
from types import SimpleNamespace

import pytest
from sqlalchemy.engine import make_url
from sqlalchemy.pool import StaticPool
from werkzeug.security import generate_password_hash

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app import create_app  # noqa: E402
from config import TestConfig  # noqa: E402
from extensions import db  # noqa: E402
from models import (Category, Product, ProductBatch, Store, User)  # noqa: E402
from routes.auth import failed_logins  # noqa: E402
from routes.main import contact_messages  # noqa: E402
from services import expiry  # noqa: E402

PASSWORD = "secret-pass-1"
_numbers = count(1)


class Settings(TestConfig):
    if TestConfig.SQLALCHEMY_DATABASE_URI.startswith("sqlite"):
        SQLALCHEMY_ENGINE_OPTIONS = {"poolclass": StaticPool,
                                     "connect_args": {"check_same_thread": False}}


@pytest.fixture(scope="session")
def _app():
    url = make_url(Settings.SQLALCHEMY_DATABASE_URI)
    if url.get_backend_name() != "sqlite" and not (url.database or "").endswith("_test"):
        pytest.exit("TEST_DATABASE_URL must name a database ending in _test: "
                    "the tests delete everything in it.")
    app = create_app(Settings)
    with app.app_context():
        db.drop_all()
        db.create_all()
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def app(_app):
    # Outside a request every query needs a context, but holding one open would
    # share the signed-in user between requests. So tests open their own.
    yield _app
    with _app.app_context():
        db.session.remove()
        for table in reversed(db.metadata.sorted_tables):
            db.session.execute(table.delete())
        db.session.commit()
    failed_logins._events.clear()
    contact_messages._events.clear()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def make(app):
    """Factories that save a record and return its id."""

    def user(role="customer", email=None, status="active"):
        with app.app_context():
            n = next(_numbers)
            row = User(full_name=f"{role.title()} {n}", email=email or f"user{n}@example.com",
                       phone="9000000000", role=role, status=status)
            # A deliberately cheap hash keeps the suite fast. Registration tests
            # exercise the real one.
            row.password_hash = generate_password_hash(PASSWORD, method="pbkdf2:sha256:1")
            db.session.add(row)
            db.session.commit()
            return SimpleNamespace(id=row.id, email=row.email)

    def store(status="approved", delivery=False, fee="30.00"):
        owner = user("store_owner")
        with app.app_context():
            row = Store(owner_id=owner.id, name=f"Shop {owner.id}", phone="9000000001",
                        address="1 Road", city="Hyderabad", pincode="500001",
                        approval_status=status, supports_delivery=delivery,
                        delivery_fee=Decimal(fee))
            db.session.add(row)
            db.session.commit()
            return SimpleNamespace(id=row.id, owner=owner)

    def category(name=None):
        with app.app_context():
            row = Category(name=name or f"Category {next(_numbers)}")
            db.session.add(row)
            db.session.commit()
            return row.id

    def product(shop, name="Bread", price="100.00", **extra):
        extra.setdefault("category_id", None)
        extra["category_id"] = extra["category_id"] or category()
        with app.app_context():
            row = Product(store_id=shop.id, name=name, description="Test", unit_label="1 pack",
                          unit_weight_grams=500, original_price=Decimal(price),
                          storage_instructions="Keep dry.", **extra)
            db.session.add(row)
            db.session.commit()
            return row.id

    def batch(product_id, days=2, quantity=10, price="100.00", date_type="best_before"):
        with app.app_context():
            item = db.session.get(Product, product_id)
            row = ProductBatch(product_id=product_id, batch_number=f"B{next(_numbers)}",
                               initial_quantity=quantity, quantity_available=quantity,
                               original_price=Decimal(price), date_type=date_type,
                               expiry_date=expiry.business_today() + timedelta(days=days))
            row.refresh_sell_until(item.min_sale_days)
            db.session.add(row)
            db.session.commit()
            return row.id

    return SimpleNamespace(user=user, store=store, category=category, product=product,
                           batch=batch)


@pytest.fixture
def login(app):
    def sign_in(user):
        client = app.test_client()
        response = client.post("/login", data={"email": user.email, "password": PASSWORD})
        assert response.status_code == 302
        return client
    return sign_in


@pytest.fixture
def fetch(app):
    """Read one attribute path of a record, e.g. fetch(Order, 1, 'status')."""
    def read(model, row_id, name):
        with app.app_context():
            return getattr(db.session.get(model, row_id), name)
    return read
