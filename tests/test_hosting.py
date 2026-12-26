import os
import subprocess
import sys
from datetime import timedelta

from app import create_app
from extensions import db
from models import ProductBatch, User
from services import expiry
from services.demo import refresh_demo_shop
from tests.conftest import Settings

ROOT = os.path.dirname(os.path.dirname(__file__))


def test_demo_shop_is_brought_up_to_date_once(app, make, fetch):
    shop = make.store()
    product = make.product(shop)
    reference, later = make.batch(product, days=-3), make.batch(product, days=0)
    own = make.batch(product, days=1)
    with app.app_context():
        assert refresh_demo_shop() == 0  # not a demo store
        db.session.get(User, shop.owner.id).email = "oldoven@demo.savebite.example"
        db.session.get(ProductBatch, reference).batch_number = "SA-A01"
        db.session.get(ProductBatch, later).batch_number = "SA-B01"
        db.session.get(ProductBatch, later).quantity_available = 0
        db.session.commit()
        today = expiry.business_today()
        assert refresh_demo_shop() == 2
        assert refresh_demo_shop() == 0
    assert fetch(ProductBatch, reference, "expiry_date") == today + timedelta(days=1)
    assert fetch(ProductBatch, later, "expiry_date") == today + timedelta(days=4)
    assert fetch(ProductBatch, later, "quantity_available") == 10
    assert fetch(ProductBatch, own, "expiry_date") == today + timedelta(days=1)


def test_demo_shop_setting_refreshes_on_a_visit(monkeypatch):
    calls = []
    monkeypatch.setattr("app.refresh_demo_shop", lambda: calls.append(1))

    class DemoShop(Settings):
        DEMO_SHOP = True
    client = create_app(DemoShop).test_client()
    client.get("/static/css/style.css")
    assert calls == []
    client.get("/nope-1")
    client.get("/nope-2")
    assert calls == [1]


def test_wsgi_entry_point_is_safe_for_the_internet():
    """Even if .env asks for demo logins, the hosted app must refuse them."""
    code = ("import wsgi; a = wsgi.application; "
            "assert not a.config['DEMO_LOGIN'] and not a.debug; "
            "assert a.config['SESSION_COOKIE_SECURE']; "
            "from flask import request; "
            "a.add_url_rule('/ip', 'ip', lambda: request.remote_addr + ' ' + request.scheme); "
            "r = a.test_client().get('/ip', headers={'X-Forwarded-For': '203.0.113.9', "
            "'X-Forwarded-Proto': 'https'}); assert r.text == '203.0.113.9 https', r.text")
    env = os.environ | {"SECRET_KEY": "x", "DATABASE_URL": "sqlite://", "DEMO_LOGIN": "1",
                        "FLASK_DEBUG": "1", "BEHIND_PROXY": "1", "SESSION_COOKIE_SECURE": "1"}
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env,
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
