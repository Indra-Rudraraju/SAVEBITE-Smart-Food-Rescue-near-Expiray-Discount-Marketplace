from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy.exc import IntegrityError

from extensions import db
from forms import ProfileForm
from models import Order, Product, WishlistItem
from routes.helpers import role_required
from services.inventory import batch_quote, search_listings, why_not_sellable

bp = Blueprint("customer", __name__, url_prefix="/account")


@bp.get("")
@role_required("customer")
def dashboard():
    mine = Order.query.filter_by(customer_id=current_user.id)
    completed = mine.filter_by(status="completed")
    saved = completed.with_entities(
        db.func.sum(Order.original_total - Order.subtotal)).scalar() or 0
    active = ("pending", "accepted", "preparing", "ready", "dispatched")
    return render_template(
        "customer/dashboard.html", saved=saved, order_count=mine.count(),
        active_orders=mine.filter(Order.status.in_(active)).order_by(Order.id.desc()).all(),
        wishlist_count=WishlistItem.query.filter_by(user_id=current_user.id).count(),
        deals=search_listings(min_discount=20).limit(4).all())


@bp.route("/profile", methods=["GET", "POST"])
@role_required("customer")
def profile():
    form = ProfileForm(obj=current_user)
    if form.validate_on_submit():
        form.populate_obj(current_user)
        db.session.commit()
        flash("Your profile is saved.", "success")
        return redirect(url_for("customer.profile"))
    return render_template("customer/profile.html", form=form)


def best_batch(product):
    """The cheapest batch on sale now, with its price, or None."""
    options = [(batch, batch_quote(batch)) for batch in product.batches
               if why_not_sellable(batch) is None]
    return min(options, key=lambda o: o[1].final_price, default=None)


@bp.get("/wishlist")
@role_required("customer")
def wishlist():
    items = (WishlistItem.query.filter_by(user_id=current_user.id)
             .order_by(WishlistItem.id.desc()).all())
    return render_template("customer/wishlist.html",
                           items=[(item.product, best_batch(item.product)) for item in items])


@bp.post("/wishlist/<int:product_id>")
@role_required("customer")
def toggle_wishlist(product_id):
    db.get_or_404(Product, product_id)
    item = WishlistItem.query.filter_by(user_id=current_user.id, product_id=product_id).first()
    if item:
        db.session.delete(item)
        message = "Removed from your wishlist."
    else:
        db.session.add(WishlistItem(user_id=current_user.id, product_id=product_id))
        message = "Saved to your wishlist."
    try:
        db.session.commit()
    except IntegrityError:  # a double click saved it already
        db.session.rollback()
    if request.headers.get("X-Requested-With") == "fetch":
        return jsonify(ok=True, saved=item is None, message=message)
    flash(message, "success")
    return redirect(url_for("customer.wishlist"))
