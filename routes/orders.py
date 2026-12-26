import uuid

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from extensions import db
from forms import CheckoutForm
from models import Order
from routes.helpers import page_arg, role_required
from services import ordering
from services.cart import get_cart, summarise

bp = Blueprint("orders", __name__)


@bp.route("/checkout", methods=["GET", "POST"])
@role_required("customer")
def checkout():
    form = CheckoutForm()
    choices = {}
    if request.method == "POST":
        for key, value in request.form.items():
            store_id = key.removeprefix("fulfilment_")
            if store_id != key and store_id.isdigit():
                choices[int(store_id)] = value

    if form.validate_on_submit():
        try:
            ordering.place_orders(
                current_user, token=form.checkout_token.data, fingerprint=form.fingerprint.data,
                fulfilment=choices, contact_name=form.contact_name.data,
                contact_phone=form.contact_phone.data,
                delivery_address=form.delivery_address.data,
                customer_note=form.customer_note.data, payment_method=form.payment_method.data,
                sandbox_approved=form.sandbox_result.data == "approve")
        except ordering.CheckoutError as error:
            flash(str(error), "error")
        else:
            return redirect(url_for("orders.confirmation", token=form.checkout_token.data))

    summary = summarise(get_cart(current_user))
    db.session.commit()
    if not summary.lines:
        return redirect(url_for("cart.view"))
    if summary.has_problems:
        flash("Update or remove the marked items before you check out.", "error")
        return redirect(url_for("cart.view"))
    if request.method == "GET":
        form.contact_name.data = current_user.full_name
        form.contact_phone.data = current_user.phone
        form.delivery_address.data = current_user.address
        form.checkout_token.data = str(uuid.uuid4())
    form.fingerprint.data = summary.fingerprint
    return render_template("cart/checkout.html", form=form, cart=summary, choices=choices)


@bp.get("/checkout/done/<token>")
@role_required("customer")
def confirmation(token):
    orders = ordering.orders_for_token(current_user, token)
    if not orders:
        abort(404)
    return render_template("cart/confirmation.html", orders=orders)


@bp.get("/orders")
@role_required("customer")
def history():
    orders = (Order.query.filter_by(customer_id=current_user.id).order_by(Order.id.desc())
              .paginate(page=page_arg(), per_page=10, error_out=False))
    return render_template("customer/orders.html", orders=orders)


def _own_order(order_id):
    order = db.session.get(Order, order_id)
    if order is None or order.customer_id != current_user.id:
        abort(404)
    return order


@bp.get("/orders/<int:order_id>")
@role_required("customer")
def detail(order_id):
    order = _own_order(order_id)
    return render_template("customer/order.html", order=order,
                           can_cancel=order.status in ordering.CUSTOMER_CANCELLABLE)


@bp.post("/orders/<int:order_id>/cancel")
@role_required("customer")
def cancel(order_id):
    _own_order(order_id)
    try:
        ordering.customer_cancel(order_id)
        flash("Your order is cancelled.", "success")
    except ValueError as error:
        flash(str(error), "error")
    return redirect(url_for("orders.detail", order_id=order_id))
