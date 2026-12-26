from flask import (Blueprint, abort, current_app, flash, redirect, render_template, request,
                   session, url_for)
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db
from forms import LoginForm, PasswordForm, RegisterForm, StoreRegisterForm
from models import Store, StoreApproval, User
from routes.helpers import RateLimiter, safe_next
from services.notification import notify_admins

bp = Blueprint("auth", __name__)
failed_logins = RateLimiter()
# Checked when the email is unknown, so response time does not reveal accounts.
_DUMMY_HASH = generate_password_hash("not-a-real-password")


DEMO_ACCOUNTS = {"customer": "priya", "store": "oldoven", "admin": "admin"}


def home_for(user):
    return url_for({"customer": "customer.dashboard", "store_owner": "store.dashboard",
                    "admin": "admin.dashboard"}[user.role])


def _sign_in(user):
    session.clear()
    login_user(user)
    session.permanent = True


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(home_for(current_user))
    form = LoginForm()
    if form.validate_on_submit():
        key = f"{request.remote_addr}|{form.email.data}"
        if failed_logins.is_blocked(key, current_app.config["LOGIN_MAX_FAILURES"],
                                    current_app.config["LOGIN_WINDOW_SECONDS"]):
            flash("Too many failed attempts. Wait 10 minutes and try again.", "error")
            return render_template("auth/login.html", form=form), 429
        user = User.query.filter_by(email=form.email.data).first()
        if user:
            valid = user.check_password(form.password.data)
        else:
            valid = check_password_hash(_DUMMY_HASH, form.password.data) and False
        if not valid:
            failed_logins.record(key)
            flash("That email and password do not match.", "error")
            return render_template("auth/login.html", form=form), 401
        if not user.is_active:
            flash("This account is suspended. Contact us if you think this is a mistake.",
                  "error")
            return render_template("auth/login.html", form=form), 403
        failed_logins.clear(key)
        _sign_in(user)
        return redirect(safe_next(request.args.get("next")) or home_for(user))
    return render_template("auth/login.html", form=form)


@bp.post("/demo-login/<account>")
def demo_login(account):
    """Sign in to a demo account without a password. Exists only when start.py
    is running the site, and only for this computer."""
    if (not current_app.config["DEMO_LOGIN"] or account not in DEMO_ACCOUNTS
            or request.remote_addr not in ("127.0.0.1", "::1")):
        abort(404)
    user = User.query.filter_by(
        email=f"{DEMO_ACCOUNTS[account]}@demo.savebite.example").first_or_404()
    if not user.is_active:
        abort(403)
    _sign_in(user)
    # Only customers continue to where they were: carts and checkout are theirs.
    target = safe_next(request.args.get("next")) if user.is_customer else None
    return redirect(target or home_for(user))


@bp.post("/logout")
@login_required
def logout():
    logout_user()
    session.clear()
    flash("You are logged out.", "info")
    return redirect(url_for("main.index"))


def _create_account(form, role):
    """Build the user, or attach an error to the form and return None."""
    if User.query.filter_by(email=form.email.data).first():
        form.email.errors = ["An account with this email already exists."]
        return None
    user = User(full_name=form.full_name.data, email=form.email.data, phone=form.phone.data,
                role=role)
    user.set_password(form.password.data)
    db.session.add(user)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        form.email.errors = ["An account with this email already exists."]
        return None
    return user


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(home_for(current_user))
    form = RegisterForm()
    if form.validate_on_submit():
        user = _create_account(form, "customer")
        if user:
            db.session.commit()
            _sign_in(user)
            flash("Welcome to SaveBite. Your account is ready.", "success")
            return redirect(safe_next(request.args.get("next")) or home_for(user))
    return render_template("auth/register.html", form=form)


@bp.route("/register/store", methods=["GET", "POST"])
def register_store():
    if current_user.is_authenticated:
        return redirect(home_for(current_user))
    form = StoreRegisterForm()
    if form.validate_on_submit():
        user = _create_account(form, "store_owner")
        if user:
            store = Store(owner_id=user.id, name=form.store_name.data,
                          store_type=form.store_type.data, phone=form.store_phone.data,
                          address=form.address.data, city=form.city.data,
                          pincode=form.pincode.data)
            store.approvals.append(StoreApproval(decision="submitted"))
            db.session.add(store)
            db.session.flush()
            notify_admins("store", f"{store.name} is waiting for approval",
                          f"{store.name} in {store.city} has registered.",
                          link=f"/admin/stores/{store.id}")
            db.session.commit()
            _sign_in(user)
            flash("Your store is registered and waiting for approval. You can add products "
                  "now; they go on sale once you are approved.", "success")
            return redirect(url_for("store.dashboard"))
    return render_template("auth/register_store.html", form=form)


@bp.route("/account/password", methods=["GET", "POST"])
@login_required
def change_password():
    form = PasswordForm()
    if form.validate_on_submit():
        if current_user.check_password(form.current.data):
            current_user.set_password(form.password.data)
            db.session.commit()
            flash("Your password is changed.", "success")
            return redirect(home_for(current_user))
        form.current.errors = ["That is not your current password."]
    return render_template("auth/password.html", form=form)
