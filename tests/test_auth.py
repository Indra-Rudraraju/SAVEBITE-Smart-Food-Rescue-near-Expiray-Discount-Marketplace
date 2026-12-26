import pytest

from extensions import db
from models import Notification, Store, StoreApproval, User
from tests.conftest import PASSWORD

CUSTOMER = {"full_name": "Asha Rao", "email": "Asha@Example.com", "password": PASSWORD,
            "confirm": PASSWORD}
STORE = CUSTOMER | {"store_name": "Corner Shop", "store_type": "grocery",
                    "store_phone": "9000000000", "address": "1 Road", "city": "Pune",
                    "pincode": "411001"}


def test_customer_registration_hashes_password(app, client):
    assert client.post("/register", data=CUSTOMER).headers["Location"] == "/account"
    with app.app_context():
        user = User.query.one()
        assert (user.email, user.role) == ("asha@example.com", "customer")
        assert PASSWORD not in user.password_hash and user.check_password(PASSWORD)


def test_role_cannot_be_chosen_by_the_browser(app, client):
    client.post("/register", data=CUSTOMER | {"role": "admin", "status": "active"})
    with app.app_context():
        assert User.query.one().role == "customer"


def test_duplicate_email_is_refused(app, client, make):
    make.user(email="asha@example.com")
    assert b"already exists" in client.post("/register", data=CUSTOMER).data
    with app.app_context():
        assert User.query.count() == 1


@pytest.mark.parametrize("change", [
    {"email": "nope"}, {"password": "short1", "confirm": "short1"},
    {"password": "onlyletters", "confirm": "onlyletters"}, {"confirm": "different-1"},
    {"full_name": "   "}])
def test_invalid_registration(app, client, change):
    assert client.post("/register", data=CUSTOMER | change).status_code == 200
    with app.app_context():
        assert User.query.count() == 0


def test_store_registration_starts_pending(app, client, make):
    admin = make.user("admin")
    assert client.post("/register/store", data=STORE).headers["Location"] == "/store"
    with app.app_context():
        assert Store.query.one().approval_status == "pending"
        assert StoreApproval.query.one().decision == "submitted"
        assert Notification.query.filter_by(user_id=admin.id).count() == 1


def test_login_and_logout(client, make):
    user = make.user()
    response = client.post("/login", data={"email": user.email, "password": PASSWORD})
    assert response.headers["Location"] == "/account"
    assert client.get("/account").status_code == 200
    client.post("/logout")
    assert "/login" in client.get("/account").headers["Location"]


def test_wrong_password_and_unknown_email_look_the_same(client, make):
    user = make.user()
    for email in (user.email, "nobody@example.com"):
        response = client.post("/login", data={"email": email, "password": "wrong-pass-1"})
        assert response.status_code == 401 and b"do not match" in response.data


def test_suspended_account_cannot_log_in(client, make):
    user = make.user(status="suspended")
    response = client.post("/login", data={"email": user.email, "password": PASSWORD})
    assert response.status_code == 403 and b"suspended" in response.data


def test_suspension_ends_existing_session(app, login, make):
    user = make.user()
    client = login(user)
    with app.app_context():
        db.session.get(User, user.id).status = "suspended"
        db.session.commit()
    assert client.get("/account").status_code == 302


def test_repeated_failures_are_blocked(client, make):
    user = make.user()
    for _ in range(8):
        client.post("/login", data={"email": user.email, "password": "wrong-pass-1"})
    response = client.post("/login", data={"email": user.email, "password": PASSWORD})
    assert response.status_code == 429


@pytest.mark.parametrize("target, expected", [
    ("/cart", "/cart"), ("https://evil.example", "/account"), ("//evil.example", "/account"),
    ("/\\evil.example", "/account")])
def test_next_only_redirects_within_the_site(client, make, target, expected):
    response = client.post("/login", query_string={"next": target},
                           data={"email": make.user().email, "password": PASSWORD})
    assert response.headers["Location"] == expected


def test_change_password(client, login, make):
    user = make.user()
    session = login(user)
    data = {"current": "wrong", "password": "brand-new-2", "confirm": "brand-new-2"}
    assert session.post("/account/password", data=data).status_code == 200
    assert session.post("/account/password", data=data | {"current": PASSWORD}).status_code == 302
    assert client.post("/login", data={"email": user.email,
                                       "password": "brand-new-2"}).status_code == 302


@pytest.mark.parametrize("role, allowed", [
    ("customer", "/account"), ("store_owner", "/store"), ("admin", "/admin")])
def test_roles_only_reach_their_own_area(login, make, role, allowed):
    user = make.store().owner if role == "store_owner" else make.user(role)
    client = login(user)
    for path in ("/account", "/store", "/admin"):
        assert client.get(path).status_code == (200 if path == allowed else 403)


def test_csrf_is_enforced(app, client, make):
    user = make.user()
    app.config["WTF_CSRF_ENABLED"] = True
    try:
        response = client.post("/login", data={"email": user.email, "password": PASSWORD})
        assert client.get("/account").status_code == 302 and response.status_code in (200, 302)
    finally:
        app.config["WTF_CSRF_ENABLED"] = False


def test_demo_login_is_off_by_default(client, make):
    make.user("admin", email="admin@demo.savebite.example")
    assert client.post("/demo-login/admin").status_code == 404
    assert b"without a password" not in client.get("/login").data


def test_demo_login_is_local_and_only_for_demo_accounts(app, client, make, monkeypatch):
    make.user(email="priya@demo.savebite.example")
    make.user("admin", email="boss@example.com")
    monkeypatch.setitem(app.config, "DEMO_LOGIN", True)
    outside = {"REMOTE_ADDR": "192.168.1.20"}
    assert client.post("/demo-login/customer", environ_base=outside).status_code == 404
    assert client.post("/demo-login/admin").status_code == 404  # no demo admin exists
    assert client.post("/demo-login/boss").status_code == 404
    assert client.post("/demo-login/customer?next=/cart").headers["Location"] == "/cart"
