from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal

import pytest

from extensions import db
from models import CartItem, Notification, Order, OrderItem, Product, ProductBatch
from services import analytics, expiry
from tests.helpers import add, buy, checkout_form


@pytest.fixture
def shop(make):
    return make.store(delivery=True)


def stock(fetch, batch):
    return fetch(ProductBatch, batch, "quantity_available")


def set_expiry(app, batch, days):
    """Move a batch's date, on the batch and on anything already ordered."""
    with app.app_context():
        when = expiry.business_today() + timedelta(days=days)
        row = db.session.get(ProductBatch, batch)
        row.expiry_date, row.sell_until = when, when - timedelta(days=1)
        OrderItem.query.filter_by(batch_id=batch).update({"expiry_date": when})
        db.session.commit()


def only_order(app):
    with app.app_context():
        return Order.query.one().id


def test_order_takes_stock_and_keeps_its_price(app, login, make, shop, fetch):
    batch = make.batch(make.product(shop), days=2, quantity=10)
    client = login(make.user())
    response = buy(client, batch, 3)
    assert "/checkout/done/" in response.headers["Location"]
    assert client.get(response.headers["Location"]).status_code == 200
    assert stock(fetch, batch) == 7
    with app.app_context():
        order = Order.query.one()
        item = order.items[0]
        assert (order.status, order.payment_status, order.total) == (
            "pending", "unpaid", Decimal("150.00"))
        assert (item.unit_price, item.discount_percent) == (Decimal("50.00"), 50)
        assert CartItem.query.count() == 0
        assert Notification.query.filter_by(user_id=shop.owner.id, kind="order").count() == 1
        db.session.get(ProductBatch, batch).original_price = Decimal("999")
        db.session.commit()
    set_expiry(app, batch, 1)
    assert fetch(Order, only_order(app), "total") == Decimal("150.00")


def test_one_order_per_store(app, login, make, shop):
    client = login(make.user())
    add(client, make.batch(make.product(shop)))
    add(client, make.batch(make.product(make.store())))
    client.post("/checkout", data=checkout_form(client))
    with app.app_context():
        assert Order.query.count() == 2


def test_same_form_twice_places_one_order(app, login, make, shop, fetch):
    batch = make.batch(make.product(shop))
    client = login(make.user())
    add(client, batch, 2)
    data = checkout_form(client)
    first, second = client.post("/checkout", data=data), client.post("/checkout", data=data)
    assert first.headers["Location"] == second.headers["Location"]
    only_order(app)
    assert stock(fetch, batch) == 8


def test_price_change_during_checkout_needs_a_new_confirmation(app, login, make, shop):
    batch = make.batch(make.product(shop), days=2)
    client = login(make.user())
    add(client, batch)
    data = checkout_form(client)
    set_expiry(app, batch, 5)
    response = client.post("/checkout", data=data)
    assert response.status_code == 200 and b"changed since you opened" in response.data
    with app.app_context():
        assert Order.query.count() == 0


@pytest.mark.parametrize("spoil", ["expired", "sold_out", "blocked"])
def test_checkout_revalidates(app, login, make, shop, fetch, spoil):
    product = make.product(shop)
    batch = make.batch(product, quantity=5)
    client = login(make.user())
    add(client, batch, 2)
    data = checkout_form(client)
    if spoil == "expired":
        set_expiry(app, batch, 0)
    with app.app_context():
        if spoil == "sold_out":
            db.session.get(ProductBatch, batch).quantity_available = 1
        if spoil == "blocked":
            db.session.get(Product, product).moderation_status = "blocked"
        db.session.commit()
    assert client.post("/checkout", data=data).headers["Location"] == "/cart"
    with app.app_context():
        assert Order.query.count() == 0
    assert stock(fetch, batch) == (1 if spoil == "sold_out" else 5)


def test_delivery_adds_fee_and_needs_sandbox(app, login, make, shop):
    batch = make.batch(make.product(shop))
    client = login(make.user())
    choice = {f"fulfilment_{shop.id}": "delivery", "delivery_address": "9 Lane"}
    assert buy(client, batch, 1, **choice).status_code == 200  # cash is refused
    response = client.post("/checkout", data=checkout_form(
        client, payment_method="sandbox", **choice))
    assert response.status_code == 302
    with app.app_context():
        order = Order.query.one()
        assert (order.total, order.delivery_fee, order.payment_status) == (
            Decimal("80.00"), Decimal("30.00"), "paid")


def test_delivery_rules(app, login, make, shop):
    client = login(make.user())
    use_by = make.batch(make.product(shop), days=1, date_type="use_by")
    delivery = {"payment_method": "sandbox", "delivery_address": "9 Lane"}
    response = buy(client, use_by, 1, **{f"fulfilment_{shop.id}": "delivery"}, **delivery)
    assert b"cannot deliver" in response.data
    with app.app_context():
        assert Order.query.count() == 0


def test_declined_sandbox_payment_places_nothing(app, login, make, shop, fetch):
    batch = make.batch(make.product(shop))
    response = buy(login(make.user()), batch, 1, payment_method="sandbox",
                   sandbox_result="decline")
    assert b"declined" in response.data and stock(fetch, batch) == 10


def move(client, order, status, **extra):
    return client.post(f"/store/orders/{order}/status", data={"status": status, **extra})


def test_pickup_lifecycle(app, login, make, shop, fetch):
    buyer = make.user()
    buy(login(buyer), make.batch(make.product(shop)))
    order, owner = only_order(app), login(shop.owner)
    for skipped in ("completed", "ready", "dispatched", "nonsense"):
        move(owner, order, skipped)
        assert fetch(Order, order, "status") == "pending"
    for status in ("accepted", "preparing", "ready", "completed"):
        move(owner, order, status)
        assert fetch(Order, order, "status") == status
    assert fetch(Order, order, "payment_status") == "paid"
    move(owner, order, "cancelled", reason="Too late")
    assert fetch(Order, order, "status") == "completed"
    with app.app_context():
        assert Notification.query.filter_by(user_id=buyer.id).count() == 5


def test_delivery_lifecycle(app, login, make, shop, fetch):
    buy(login(make.user()), make.batch(make.product(shop)), 1, payment_method="sandbox",
        delivery_address="9 Lane", **{f"fulfilment_{shop.id}": "delivery"})
    order, owner = only_order(app), login(shop.owner)
    for status in ("accepted", "preparing"):
        move(owner, order, status)
    move(owner, order, "ready")
    assert fetch(Order, order, "status") == "preparing"
    for status in ("dispatched", "completed"):
        move(owner, order, status)
    assert fetch(Order, order, "status") == "completed"


def test_rejection_returns_stock_and_refunds(app, login, make, shop, fetch):
    batch = make.batch(make.product(shop))
    buy(login(make.user()), batch, 4, payment_method="sandbox")
    order, owner = only_order(app), login(shop.owner)
    move(owner, order, "rejected")
    assert fetch(Order, order, "status") == "pending"  # a reason is required
    for _ in range(2):  # the second attempt must not return stock again
        move(owner, order, "rejected", reason="Damaged")
    assert stock(fetch, batch) == 10
    assert fetch(Order, order, "payment_status") == "refunded"


def test_customer_cancellation(app, login, make, shop, fetch):
    batch = make.batch(make.product(shop))
    client = login(make.user())
    buy(client, batch, 2)
    order = only_order(app)
    login(make.user()).post(f"/orders/{order}/cancel")
    assert fetch(Order, order, "status") == "pending"  # not their order
    client.post(f"/orders/{order}/cancel")
    client.post(f"/orders/{order}/cancel")
    assert fetch(Order, order, "status") == "cancelled" and stock(fetch, batch) == 10


def test_customer_cannot_cancel_once_preparing(app, login, make, shop, fetch):
    client = login(make.user())
    buy(client, make.batch(make.product(shop)))
    order, owner = only_order(app), login(shop.owner)
    move(owner, order, "accepted")
    move(owner, order, "preparing")
    client.post(f"/orders/{order}/cancel")
    assert fetch(Order, order, "status") == "preparing"


def test_expired_food_cannot_be_handed_over(app, login, make, shop, fetch):
    batch = make.batch(make.product(shop))
    buy(login(make.user()), batch)
    order, owner = only_order(app), login(shop.owner)
    for status in ("accepted", "preparing", "ready"):
        move(owner, order, status)
    set_expiry(app, batch, 0)
    move(owner, order, "completed")
    assert fetch(Order, order, "status") == "ready"
    move(owner, order, "cancelled", reason="Past its date")
    assert fetch(Order, order, "status") == "cancelled"


def test_orders_are_private(app, login, make, shop):
    buy(login(make.user()), make.batch(make.product(shop)))
    order = only_order(app)
    assert login(make.user()).get(f"/orders/{order}").status_code == 404
    assert login(make.store().owner).get(f"/store/orders/{order}").status_code == 404
    assert login(make.user("admin")).get(f"/admin/orders/{order}").status_code == 200


def test_product_with_orders_is_hidden_not_deleted(app, login, make, shop, fetch):
    product = make.product(shop)
    buy(login(make.user()), make.batch(product))
    login(shop.owner).post(f"/store/products/{product}/delete")
    assert fetch(Product, product, "is_active") is False


def test_stock_edit_keeps_sales_made_meanwhile(app, login, make, shop, fetch):
    batch = make.batch(make.product(shop), quantity=10)
    owner = login(shop.owner)
    buy(login(make.user()), batch, 4)
    data = {"batch_number": "NEW", "original_price": "100", "date_type": "best_before",
            "expiry_date": fetch(ProductBatch, batch, "expiry_date").isoformat(),
            "seen_quantity": "10"}
    owner.post(f"/store/batches/{batch}/edit", data=data | {"quantity": "12"})
    assert stock(fetch, batch) == 8
    response = owner.post(f"/store/batches/{batch}/edit", data=data | {"quantity": "0"})
    assert b"sold while you were editing" in response.data and stock(fetch, batch) == 8


def test_low_stock_alert(app, login, make, shop):
    buy(login(make.user()), make.batch(make.product(shop), quantity=6), 2)
    with app.app_context():
        assert Notification.query.filter_by(user_id=shop.owner.id, kind="inventory").count() == 1


def test_reviews_need_a_completed_order(app, login, make, shop):
    product = make.product(shop)
    client = login(make.user())
    buy(client, make.batch(product))
    url = f"/products/{product}/review"
    assert client.post(url, data={"rating": 5}).status_code == 403
    order, owner = only_order(app), login(shop.owner)
    for status in ("accepted", "preparing", "ready", "completed"):
        move(owner, order, status)
    client.post(url, data={"rating": 9})
    client.post(url, data={"rating": 5, "comment": "<b>Great</b>"})
    page = client.get(f"/products/{product}").get_data(as_text=True)
    assert "&lt;b&gt;Great" in page and "5.0 out of 5" in page


def test_analytics_use_completed_orders(app, login, make, shop):
    product = make.product(shop)
    owner = login(shop.owner)
    for days, quantity in ((2, 2), (10, 1)):  # discounted, then full price
        buy(login(make.user()), make.batch(product, days=days), quantity)
    make.batch(product, days=-1, quantity=4)
    with app.app_context():
        assert analytics.impact()["units_sold"] == 0
        ids = [order.id for order in Order.query]
    for order in ids:
        for status in ("accepted", "preparing", "ready", "completed"):
            move(owner, order, status)
    with app.app_context():
        result = analytics.impact()
        assert (result["units_sold"], result["rescued_units"]) == (3, 2)
        assert result["rescued_kg"] == Decimal("1.0")  # 2 x 500 g
        assert (result["savings"], result["sales"]) == (100, 200)
        assert (result["expired_units"], result["expired_value"]) == (4, 400)
        month = analytics.monthly_orders()[-1]
        assert (month["orders"], month["sales"]) == (2, 200)
        assert analytics.sales_by_store()[0][1] == 200
        assert analytics.sales_by_category()[0][2] == 3


def test_concurrent_checkouts_never_oversell(app, login, make, shop, fetch):
    with app.app_context():
        if db.engine.dialect.name != "mysql":
            pytest.skip("Row locks need MySQL. Set TEST_DATABASE_URL to run this.")
    batch = make.batch(make.product(shop), quantity=5)
    ready = []
    for _ in range(8):
        client = login(make.user())
        add(client, batch, 1)
        ready.append((client, checkout_form(client)))
    # One customer also double-clicks "Place order".
    ready.append(ready[0])
    with ThreadPoolExecutor(len(ready)) as pool:
        codes = list(pool.map(lambda c: c[0].post(
            "/checkout", data=c[1]).status_code, ready))
    assert set(codes) <= {200, 302}
    with app.app_context():
        assert Order.query.count() == 5
        assert sum(item.quantity for item in OrderItem.query) == 5
    assert stock(fetch, batch) == 0
