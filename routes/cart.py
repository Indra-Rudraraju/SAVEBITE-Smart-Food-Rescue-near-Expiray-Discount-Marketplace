from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from extensions import db
from routes.helpers import role_required
from services import cart as cart_service

bp = Blueprint("cart", __name__, url_prefix="/cart")


def _wants_json():
    return request.headers.get("X-Requested-With") == "fetch"


def _run(action, success):
    """Run a cart change and answer in JSON for cart.js, or redirect without it."""
    try:
        action()
    except ValueError as error:
        db.session.rollback()
        if _wants_json():
            return jsonify(ok=False, message=str(error)), 400
        flash(str(error), "error")
        return redirect(url_for("cart.view"))
    if _wants_json():
        return jsonify(ok=True, message=success, count=cart_service.cart_count(current_user))
    flash(success, "success")
    return redirect(url_for("cart.view"))


@bp.get("")
@role_required("customer")
def view():
    summary = cart_service.summarise(cart_service.get_cart(current_user))
    db.session.commit()
    return render_template("cart/cart.html", cart=summary)


@bp.post("/add")
@role_required("customer")
def add():
    batch_id = request.form.get("batch_id", type=int) or 0
    quantity = request.form.get("quantity", 1, type=int)
    return _run(lambda: cart_service.add_item(current_user, batch_id, quantity),
                "Added to your cart.")


@bp.post("/items/<int:item_id>")
@role_required("customer")
def update(item_id):
    quantity = request.form.get("quantity", 0, type=int)
    return _run(lambda: cart_service.update_item(current_user, item_id, quantity),
                "Cart updated.")


@bp.post("/items/<int:item_id>/remove")
@role_required("customer")
def remove(item_id):
    return _run(lambda: cart_service.remove_item(current_user, item_id),
                "Removed from your cart.")
