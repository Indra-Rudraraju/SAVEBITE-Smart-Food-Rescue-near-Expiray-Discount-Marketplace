from datetime import timedelta
from decimal import Decimal

from extensions import db
from models import CartItem, Product, ProductBatch, User, WishlistItem
from services import cart as cart_service
from services import expiry
from tests.helpers import add


def summary(app, user):
    with app.app_context():
        result = cart_service.summarise(cart_service.get_cart(db.session.get(User, user.id)))
        return (result.count, result.original_total, result.subtotal, result.savings,
                result.has_problems)


def test_totals_and_persistence(app, login, make):
    product = make.product(make.store())
    user = make.user()
    client = login(user)
    add(client, make.batch(product, days=1), 2)    # 2 x 30
    add(client, make.batch(product, days=4), 1)    # 1 x 80
    assert summary(app, user) == (3, Decimal("300"), Decimal("140"), Decimal("160"), False)
    client.post("/logout")
    assert "₹140.00" in login(user).get("/cart").get_data(as_text=True)


def test_adding_again_merges_and_respects_stock(app, login, make):
    batch = make.batch(make.product(make.store()), quantity=5)
    user = make.user()
    client = login(user)
    assert add(client, batch, 3).get_json()["count"] == 3
    assert add(client, batch, 2).get_json()["count"] == 5
    refused = add(client, batch, 1)
    assert refused.status_code == 400 and "Only 5 left" in refused.get_json()["message"]


def test_update_and_remove(app, login, make):
    batch = make.batch(make.product(make.store()), quantity=5)
    user = make.user()
    client = login(user)
    add(client, batch, 1)
    with app.app_context():
        item = CartItem.query.one().id
    client.post(f"/cart/items/{item}", data={"quantity": 4})
    assert summary(app, user)[0] == 4
    for bad in ("6", "0", "-1", "x", ""):
        client.post(f"/cart/items/{item}", data={"quantity": bad})
        assert summary(app, user)[0] == 4
    client.post(f"/cart/items/{item}/remove")
    assert summary(app, user)[0] == 0


def test_expired_and_unavailable_items_cannot_be_added(login, make):
    product = make.product(make.store())
    client = login(make.user())
    for batch in (make.batch(product, days=0), make.batch(product, days=-2), 99999):
        assert add(client, batch).status_code == 400
    assert add(client, make.batch(make.product(make.store("pending")))).status_code == 400
    margin = make.product(make.store(), min_sale_days=3)
    assert add(client, make.batch(margin, days=2)).status_code == 400


def test_browser_prices_are_ignored(app, login, make):
    batch = make.batch(make.product(make.store()), days=8)
    user = make.user()
    login(user).post("/cart/add", data={"batch_id": batch, "quantity": 1, "price": "1",
                                        "discount": "99"})
    assert summary(app, user)[2] == Decimal("100")


def test_item_that_expires_in_the_cart_blocks_checkout(app, login, make):
    batch = make.batch(make.product(make.store()))
    user = make.user()
    client = login(user)
    add(client, batch)
    with app.app_context():
        row = db.session.get(ProductBatch, batch)
        row.expiry_date = expiry.business_today()
        row.sell_until = row.expiry_date - timedelta(days=1)
        db.session.commit()
    assert summary(app, user)[4]
    assert b"has expired" in client.get("/cart").data
    assert client.get("/checkout").headers["Location"] == "/cart"


def test_cannot_change_someone_elses_cart(app, login, make):
    add(login(make.user()), make.batch(make.product(make.store())))
    with app.app_context():
        item = CartItem.query.one().id
    other = login(make.user())
    assert other.post(f"/cart/items/{item}/remove").status_code == 404
    assert other.post(f"/cart/items/{item}", data={"quantity": 2}).status_code == 404


def test_only_customers_have_carts(client, login, make):
    shop = make.store()
    batch = make.batch(make.product(shop))
    assert client.post("/cart/add", data={"batch_id": batch}).status_code == 302
    assert add(login(shop.owner), batch).status_code == 403


def test_wishlist_toggle(app, login, make):
    product = make.product(make.store())
    client = login(make.user())
    for expected in (1, 0):
        client.post(f"/account/wishlist/{product}")
        with app.app_context():
            assert WishlistItem.query.count() == expected
    client.post(f"/account/wishlist/{product}")
    assert b"Nothing on sale" in client.get("/account/wishlist").data


def test_deleting_a_product_clears_it_from_carts(app, login, make):
    shop = make.store()
    product = make.product(shop)
    user = make.user()
    client = login(user)
    add(client, make.batch(product))
    client.post(f"/account/wishlist/{product}")
    login(shop.owner).post(f"/store/products/{product}/delete")
    with app.app_context():
        assert db.session.get(Product, product) is None
        if db.engine.dialect.name == "mysql":  # SQLite does not enforce the cascade
            assert CartItem.query.count() == 0 and WishlistItem.query.count() == 0
