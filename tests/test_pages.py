"""Opens every page for every role, and checks that linked files exist."""
import re

import pytest

from tests.helpers import add, buy


@pytest.fixture
def world(app, make, login):
    shop = make.store(delivery=True)
    product = make.product(shop)
    batch = make.batch(product)
    buyer = make.user()
    client = login(buyer)
    buy(client, batch)
    add(client, batch)
    from models import Order
    with app.app_context():
        order = Order.query.one().id
    return {"store_id": shop.id, "product_id": product, "batch_id": batch, "order_id": order,
            "owner": shop.owner, "buyer": buyer}


def pages(app):
    skip = {"static", "store.price_preview", "orders.confirmation"}
    return [r for r in app.url_map.iter_rules() if "GET" in r.methods and r.endpoint not in skip]


def test_every_page_renders(app, client, login, make, world):
    clients = {"admin": login(make.user("admin")), "store": login(world["owner"]),
               "customer": login(world["buyer"])}
    values = world | {"category_id": make.category()}
    opened, assets, links = 0, set(), set()
    for rule in pages(app):
        with app.test_request_context():
            url = rule.build({a: values[a] for a in rule.arguments}, append_unknown=False)[1]
        for name, visitor in clients.items():
            response = visitor.get(url)
            assert response.status_code in (200, 302, 403), (name, url, response.status_code)
            if response.status_code == 200:
                opened += 1
                html = response.get_data(as_text=True)
                assets.update(re.findall(r'(?:src|href)="(/static/[^"]+)"', html))
                links.update((name, link) for link in re.findall(r'href="(/[^"#]*)', html)
                             if not link.startswith("/static/"))
        assert client.get(url).status_code in (200, 302)
    assert opened > 40
    for asset in assets:
        assert client.get(asset).status_code == 200, asset
    for name, link in links:
        status = clients[name].get(link.replace("&amp;", "&")).status_code
        assert status in (200, 302), (name, link, status)


def test_empty_site_renders(client):
    for path in ("/", "/shop", "/stores", "/categories", "/about", "/contact", "/login",
                 "/register", "/register/store"):
        assert client.get(path).status_code == 200


def test_unknown_page_and_headers(client):
    response = client.get("/nope")
    assert response.status_code == 404
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]


def test_stores_sort_by_distance(app, client, make):
    from extensions import db
    from models import Store
    near, far = make.store(), make.store()
    with app.app_context():
        for shop, lat in ((near, "17.40"), (far, "18.40")):
            row = db.session.get(Store, shop.id)
            row.latitude, row.longitude = lat, "78.40"
        db.session.commit()
    page = client.get("/stores?lat=17.41&lng=78.40").get_data(as_text=True)
    assert "1.1 km away" in page
    assert page.index(f"/stores/{near.id}") < page.index(f"/stores/{far.id}")


def test_contact_reaches_admins(client, login, make):
    admin = login(make.user("admin"))
    client.post("/contact", data={"name": "Asha", "email": "a@b.co", "message": "Hello there"})
    assert b"Hello there" in admin.get("/notifications").data
