import io
import os
from datetime import timedelta

import pytest
from PIL import Image

from extensions import db
from models import Category, Notification, Product, ProductBatch, Store
from services import expiry
from services.inventory import search_listings

PRODUCT = {"name": "Milk", "description": "Fresh milk", "unit_label": "1 L",
           "original_price": "60.00", "storage_type": "chilled",
           "storage_instructions": "Keep cold", "min_sale_days": "1",
           "low_stock_threshold": "5"}


def batch_data(app, days, **changes):
    with app.app_context():
        when = expiry.business_today() + timedelta(days=days)
    return {"batch_number": "M1", "quantity": "12", "original_price": "60.00",
            "date_type": "use_by", "expiry_date": when.isoformat()} | changes


def listed(app, **filters):
    with app.app_context():
        return [batch.product.name for batch, _ in search_listings(**filters)]


def test_owner_creates_product_and_batch(app, login, make):
    client = login(make.store().owner)
    assert client.post("/store/products/new", data=PRODUCT | {
        "category_id": make.category()}).status_code == 302
    with app.app_context():
        product_id = Product.query.one().id
    client.post(f"/store/products/{product_id}/batches/new", data=batch_data(app, 2))
    with app.app_context():
        batch = ProductBatch.query.one()
        assert (batch.quantity_available, batch.date_type) == (12, "use_by")
    page = client.get(f"/products/{product_id}").get_data(as_text=True)
    assert "₹30.00" in page and "₹60.00" in page and "50% off" in page


@pytest.mark.parametrize("change", [
    {"original_price": "-5"}, {"original_price": "abc"}, {"name": ""},
    {"min_sale_days": "0"}, {"storage_type": "warm"}, {"original_price": "NaN"}])
def test_invalid_products_are_refused(app, login, make, change):
    client = login(make.store().owner)
    response = client.post("/store/products/new",
                           data=PRODUCT | {"category_id": make.category()} | change)
    assert response.status_code == 200
    with app.app_context():
        assert Product.query.count() == 0


@pytest.mark.parametrize("days, change", [
    (0, {}), (-1, {}), (5, {"quantity": "0"}), (5, {"quantity": "-3"}),
    (5, {"date_type": "whenever"}), (5, {"original_price": "0"})])
def test_invalid_batches_are_refused(app, login, make, days, change):
    shop = make.store()
    product = make.product(shop)
    response = login(shop.owner).post(f"/store/products/{product}/batches/new",
                                      data=batch_data(app, days, **change))
    assert response.status_code == 200
    with app.app_context():
        assert ProductBatch.query.count() == 0


def test_duplicate_batch_number(app, login, make):
    shop = make.store()
    url = f"/store/products/{make.product(shop)}/batches/new"
    client = login(shop.owner)
    assert client.post(url, data=batch_data(app, 5)).status_code == 302
    assert b"already has a batch" in client.post(url, data=batch_data(app, 5)).data


def test_batches_of_one_product_are_priced_separately(client, make):
    product = make.product(make.store())
    for days in (1, 4, 10):
        make.batch(product, days=days)
    page = client.get(f"/products/{product}").get_data(as_text=True)
    for price in ("₹30.00", "₹80.00", "₹100.00"):
        assert price in page
    assert page.count('type="radio" name="batch_id"') == 3


def test_owner_cannot_touch_another_store(login, make):
    product = make.product(make.store())
    batch = make.batch(product)
    client = login(make.store().owner)
    assert client.get(f"/store/products/{product}").status_code == 404
    assert client.post(f"/store/products/{product}/delete").status_code == 404
    assert client.post(f"/store/batches/{batch}/toggle").status_code == 404


@pytest.mark.parametrize("make_hidden", [
    lambda p, b: setattr(p, "is_active", False),
    lambda p, b: setattr(p, "moderation_status", "blocked"),
    lambda p, b: setattr(p.store, "approval_status", "pending"),
    lambda p, b: setattr(p.store.owner, "status", "suspended"),
    lambda p, b: setattr(p.category, "is_active", False),
])
def test_hidden_products_leave_the_catalogue(app, client, make, make_hidden):
    product = make.product(make.store())
    batch = make.batch(product)
    assert listed(app) == ["Bread"]
    with app.app_context():
        make_hidden(db.session.get(Product, product), db.session.get(ProductBatch, batch))
        db.session.commit()
    assert listed(app) == []
    assert client.get(f"/products/{product}").status_code == 404


def test_expired_batches_are_not_listed(app, make):
    product = make.product(make.store())
    make.batch(product, days=0)
    make.batch(product, days=-3)
    assert listed(app) == []


def test_store_safety_margin_overrides_discount(app, login, make):
    shop = make.store()
    product = make.product(shop, min_sale_days=3)
    make.batch(product, days=2)
    assert listed(app) == []
    # Lowering the margin updates existing batches.
    login(shop.owner).post(f"/store/products/{product}/edit", data=PRODUCT | {
        "category_id": make.category(), "min_sale_days": "1"})
    assert listed(app) == ["Milk"]


def test_search_filters_and_sorting(app, make):
    shop, other = make.store(), make.store()
    dairy = make.category("Dairy")
    make.batch(make.product(shop, "Milk", category_id=dairy), days=1, price="50")
    make.batch(make.product(shop, "Rice"), days=20, price="200")
    make.batch(make.product(other, "100% Juice"), days=4, price="99.99")
    assert listed(app, sort="price_low") == ["Milk", "100% Juice", "Rice"]
    assert listed(app, sort="price_high") == ["Rice", "100% Juice", "Milk"]
    assert listed(app, text="dairy") == ["Milk"]
    assert listed(app, text="100%") == ["100% Juice"]
    assert listed(app, text="0_") == []
    assert listed(app, min_discount=20) == ["Milk", "100% Juice"]
    assert listed(app, store_id=other.id) == ["100% Juice"]
    assert listed(app, category_id=dairy) == ["Milk"]
    from decimal import Decimal
    assert listed(app, min_price=Decimal("79.99"), max_price=Decimal("80")) == ["100% Juice"]


def test_shop_survives_odd_parameters(client, make):
    make.batch(make.product(make.store()))
    for query in ("page=-1", "page=999999999999", "min_price=NaN", "max_price=1e999",
                  "sort=drop", "category=x", "q=%25'\"--", "discount=-5"):
        assert client.get(f"/shop?{query}").status_code == 200


def test_price_preview_uses_the_engine(app, login, make):
    client = login(make.store().owner)
    with app.app_context():
        when = expiry.business_today() + timedelta(days=1)
    data = client.get(f"/store/price-preview?original_price=100&expiry_date={when}").get_json()
    assert (data["percent"], data["final_price"]) == (70, "30.00")
    assert client.get("/store/price-preview?original_price=x").status_code == 400


def _png():
    data = io.BytesIO()
    Image.new("RGB", (40, 30), "green").save(data, "PNG")
    return data.getvalue()


@pytest.mark.parametrize("content, accepted", [(_png(), True), (b"<script>alert(1)</script>",
                                                                False)])
def test_uploads_are_checked_and_re_encoded(app, login, make, tmp_path, monkeypatch, content,
                                            accepted):
    monkeypatch.setitem(app.config, "UPLOAD_FOLDER", str(tmp_path))
    client = login(make.store().owner)
    client.post("/store/products/new", content_type="multipart/form-data", data=PRODUCT | {
        "category_id": make.category(), "image": (io.BytesIO(content), "../../x.png")})
    files = os.listdir(tmp_path)
    assert len(files) == (1 if accepted else 0)
    if accepted:
        assert files[0].endswith(".jpg") and Image.open(tmp_path / files[0]).format == "JPEG"


def test_oversized_upload(login, make):
    client = login(make.store().owner)
    response = client.post("/store/products/new", content_type="multipart/form-data",
                           data=PRODUCT | {"image": (io.BytesIO(b"x" * 5_000_000), "x.png")})
    assert response.status_code == 413


def test_expiry_sweep_alerts_once_per_stage(app, make):
    shop = make.store()
    product = make.product(shop)
    for days in (-1, 1, 2, 5, 6):
        make.batch(product, days=days)
    with app.app_context():
        assert expiry.run_expiry_sweep() == 4
        assert expiry.run_expiry_sweep() == 0
        assert Notification.query.filter_by(user_id=shop.owner.id, kind="expiry").count() == 4
        buckets = expiry.expiry_buckets(shop.id)
        assert {k: len(v) for k, v in buckets.items()} == {
            "expired": 1, "tomorrow": 1, "two_days": 2, "five_days": 3}


def test_admin_approves_store(app, login, make):
    shop = make.store("pending")
    make.batch(make.product(shop))
    client = login(make.user("admin"))
    assert listed(app) == []
    client.post(f"/admin/stores/{shop.id}/decide", data={"decision": "approved"})
    assert listed(app) == ["Bread"]
    with app.app_context():
        assert Notification.query.filter_by(user_id=shop.owner.id, kind="store").count() == 1


def test_rejection_needs_a_reason_and_can_be_resubmitted(app, login, make, fetch):
    shop = make.store("pending")
    admin = login(make.user("admin"))
    url = f"/admin/stores/{shop.id}/decide"
    admin.post(url, data={"decision": "rejected"})
    assert fetch(Store, shop.id, "approval_status") == "pending"
    admin.post(url, data={"decision": "rejected", "note": "Bad address"})
    assert fetch(Store, shop.id, "approval_status") == "rejected"
    login(shop.owner).post("/store/resubmit")
    assert fetch(Store, shop.id, "approval_status") == "pending"


def test_admin_actions_are_admin_only(login, make, fetch):
    shop = make.store("pending")
    victim = make.user()
    product = make.product(shop)
    for client in (login(shop.owner), login(make.user())):
        for url in (f"/admin/stores/{shop.id}/decide", f"/admin/users/{victim.id}/toggle",
                    f"/admin/products/{product}/moderate", "/admin/categories/new"):
            assert client.post(url, data={"decision": "approved"}).status_code == 403
    assert fetch(Store, shop.id, "approval_status") == "pending"


def test_admin_moderation_suspension_and_categories(app, login, make, fetch):
    product = make.product(make.store())
    make.batch(product)
    user = make.user()
    client = login(make.user("admin"))
    client.post(f"/admin/products/{product}/moderate", data={"status": "blocked", "note": "No"})
    assert listed(app) == []
    client.post(f"/admin/users/{user.id}/toggle")
    from models import User
    assert fetch(User, user.id, "status") == "suspended"
    client.post("/admin/categories/new", data={"name": "Bakery"})
    assert b"already a category" in client.post("/admin/categories/new",
                                                 data={"name": "Bakery"}).data
    with app.app_context():
        assert Category.query.filter_by(name="Bakery").count() == 1
