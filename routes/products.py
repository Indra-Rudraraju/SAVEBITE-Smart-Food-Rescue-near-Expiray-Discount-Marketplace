from flask import (Blueprint, abort, current_app, flash, redirect, render_template, request,
                   url_for)
from flask_login import current_user

from extensions import db
from forms import ReviewForm
from models import Category, Order, OrderItem, Product, ProductReview, Store, WishlistItem
from routes.helpers import decimal_arg, page_arg, role_required
from routes.main import approved_stores
from services.inventory import batch_quote, search_listings, why_not_sellable

bp = Blueprint("products", __name__)

SORTS = {"deals": "Biggest discount", "price_low": "Price: low to high",
         "price_high": "Price: high to low", "expiry": "Expiring soonest", "newest": "Newest"}


def wishlist_ids(user):
    if not (user.is_authenticated and user.is_customer):
        return set()
    return {pid for (pid,) in db.session.query(WishlistItem.product_id)
            .filter_by(user_id=user.id)}


@bp.get("/shop")
def shop():
    filters = {
        "text": request.args.get("q", "").strip()[:100],
        "category_id": request.args.get("category", type=int),
        "store_id": request.args.get("store", type=int),
        "min_price": decimal_arg("min_price"),
        "max_price": decimal_arg("max_price"),
        "min_discount": request.args.get("discount", type=int),
        "sort": request.args.get("sort", "deals"),
    }
    if filters["sort"] not in SORTS:
        filters["sort"] = "deals"
    listings = search_listings(**filters).paginate(
        page=page_arg(), per_page=current_app.config["PRODUCTS_PER_PAGE"], error_out=False)
    query_args = {k: v for k, v in request.args.items() if k != "page" and v}
    return render_template(
        "products/shop.html", listings=listings, filters=filters, sorts=SORTS,
        query_args=query_args, stores=approved_stores().order_by(Store.name).all(),
        categories=Category.query.filter_by(is_active=True).order_by(Category.name).all())


def can_review(user, product):
    return (user.is_authenticated and user.is_customer and db.session.query(OrderItem.id)
            .join(Order).filter(Order.customer_id == user.id, Order.status == "completed",
                                OrderItem.product_id == product.id).first() is not None)


@bp.get("/products/<int:product_id>")
def detail(product_id):
    product = db.get_or_404(Product, product_id)
    if not product.is_listed:
        abort(404)
    options = [(batch, batch_quote(batch)) for batch in product.batches
               if why_not_sellable(batch) is None]
    ratings = [review.rating for review in product.reviews]
    mine = next((r for r in product.reviews
                 if current_user.is_authenticated and r.user_id == current_user.id), None)
    related = search_listings(category_id=product.category_id).limit(5).all()
    return render_template(
        "products/detail.html", product=product, options=options,
        average=sum(ratings) / len(ratings) if ratings else None,
        related=[row for row in related if row[0].product_id != product.id][:4],
        can_review=can_review(current_user, product),
        review_form=ReviewForm(obj=mine), my_review=mine)


@bp.post("/products/<int:product_id>/review")
@role_required("customer")
def review(product_id):
    product = db.get_or_404(Product, product_id)
    if not can_review(current_user, product):
        abort(403)
    form = ReviewForm()
    if form.validate_on_submit():
        mine = ProductReview.query.filter_by(user_id=current_user.id,
                                             product_id=product.id).first()
        if mine is None:
            mine = ProductReview(user_id=current_user.id, product_id=product.id)
            db.session.add(mine)
        mine.rating, mine.comment = form.rating.data, form.comment.data
        db.session.commit()
        flash("Thanks, your review is saved.", "success")
    else:
        flash("Choose a rating from 1 to 5.", "error")
    return redirect(url_for("products.detail", product_id=product.id) + "#reviews")
