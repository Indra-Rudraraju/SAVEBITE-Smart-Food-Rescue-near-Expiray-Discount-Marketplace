"""SaveBite application factory. Start it with:  flask run"""
from datetime import timezone

from flask import Flask, flash, redirect, render_template, request, url_for
from flask_login import current_user
from flask_wtf.csrf import CSRFError

import cli
from config import Config
from extensions import csrf, db, login_manager
from models import User
from routes import admin, auth, cart, customer, main, orders, products, store
from services import expiry
from services.cart import cart_count
from services.demo import refresh_demo_shop
from services.inventory import batch_quote
from services.notification import unread_count


def create_app(config=Config):
    app = Flask(__name__)
    app.config.from_object(config)
    if not app.config["SECRET_KEY"]:
        raise RuntimeError("SECRET_KEY is not set. Copy .env.example to .env and fill it in.")

    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to continue."
    login_manager.login_message_category = "info"

    for module in (main, auth, products, cart, orders, customer, store, admin):
        app.register_blueprint(module.bp)
    cli.register(app)
    _register_templates(app)
    _register_errors(app)

    if app.config["DEMO_SHOP"]:
        refreshed = {}

        @app.before_request
        def keep_demo_in_date():
            today = expiry.business_today()
            if request.endpoint != "static" and refreshed.get("on") != today:
                refresh_demo_shop()
                refreshed["on"] = today

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; object-src 'none'; "
            "base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
        if current_user.is_authenticated and request.endpoint != "static":
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    return app


@login_manager.user_loader
def load_user(user_id):
    user = db.session.get(User, int(user_id))
    # Suspending an account ends its existing sessions too.
    return user if user and user.is_active else None


def _register_templates(app):
    @app.template_filter("money")
    def money_filter(value):
        return f"₹{value:,.2f}"

    @app.template_filter("day")
    def day_filter(value):
        return f"{value.day} {value:%b %Y}"

    @app.template_filter("localtime")
    def localtime_filter(value):
        local = value.replace(tzinfo=timezone.utc).astimezone(expiry.business_timezone())
        return f"{local.day} {local:%b %Y, %H:%M}"

    @app.template_filter("days_left")
    def days_left_filter(days):
        if days < 1:
            return "Expired"
        return "1 day left" if days == 1 else f"{days} days left"

    @app.context_processor
    def shared():
        signed_in = current_user.is_authenticated
        return {
            "quote_for": batch_quote,
            "cart_count": cart_count(current_user) if signed_in and current_user.is_customer
            else 0,
            "unread": unread_count(current_user) if signed_in else 0,
            "wishlist_ids": products.wishlist_ids(current_user),
        }


def _register_errors(app):
    pages = {
        403: ("You can't open this page", "Your account doesn't have access to it."),
        404: ("We can't find that page", "It may have moved, or the item is no longer on sale."),
        413: ("That file is too large", "Upload an image under 4 MB."),
        500: ("Something went wrong", "The problem is on our side. Nothing was changed."),
    }

    def handler(code):
        def handle(_error):
            if code == 500:
                db.session.rollback()
            title, message = pages[code]
            return render_template("errors/error.html", code=code, title=title,
                                   message=message), code
        return handle

    for code in pages:
        app.register_error_handler(code, handler(code))

    @app.errorhandler(CSRFError)
    def csrf_failed(_error):
        if request.headers.get("X-Requested-With") == "fetch":
            return {"ok": False, "message": "Your session expired. Reload the page."}, 400
        flash("Your session expired before that was sent. Please try again.", "error")
        return redirect(url_for("main.index"))


if __name__ == "__main__":
    create_app().run()
