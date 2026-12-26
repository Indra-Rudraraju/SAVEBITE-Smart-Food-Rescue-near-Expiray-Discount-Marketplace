from flask import (Blueprint, abort, current_app, flash, redirect, render_template, request,
                   url_for)
from flask_login import current_user
from sqlalchemy.exc import IntegrityError

from extensions import db
from forms import CategoryForm
from models import Category, Order, Product, Store, StoreApproval, User
from models.order import STATUS_LABELS
from routes.helpers import page_arg, role_required
from services import analytics, expiry
from services.inventory import batch_quote
from services.notification import notify

bp = Blueprint("admin", __name__, url_prefix="/admin")

STORE_STATUSES = ("pending", "approved", "rejected", "suspended")
# decision -> store statuses it can be made from
STORE_DECISIONS = {
    "approved": {"pending", "rejected", "suspended"},
    "rejected": {"pending"},
    "suspended": {"approved"},
}


def _paginate(query):
    return query.paginate(page=page_arg(), per_page=current_app.config["ROWS_PER_PAGE"],
                          error_out=False)


@bp.get("")
@role_required("admin")
def dashboard():
    return render_template(
        "admin/dashboard.html", counts=analytics.platform_counts(), impact=analytics.impact(),
        months=analytics.monthly_orders(),
        pending=Store.query.filter_by(approval_status="pending").order_by(Store.id).limit(5).all(),
        recent=Order.query.order_by(Order.id.desc()).limit(6).all())


@bp.get("/users")
@role_required("admin")
def users():
    text = request.args.get("q", "").strip()
    role = request.args.get("role", "")
    query = User.query
    if role in ("customer", "store_owner", "admin"):
        query = query.filter_by(role=role)
    if text:
        query = query.filter(db.or_(User.full_name.contains(text, autoescape=True),
                                    User.email.contains(text, autoescape=True)))
    return render_template("admin/users.html", page=_paginate(query.order_by(User.id.desc())),
                           text=text, role=role)


@bp.post("/users/<int:user_id>/toggle")
@role_required("admin")
def toggle_user(user_id):
    user = db.get_or_404(User, user_id)
    if user.is_admin:
        flash("Admin accounts cannot be suspended here.", "error")
    else:
        user.status = "suspended" if user.is_active else "active"
        db.session.commit()
        flash(f"{user.full_name} is now {user.status}.", "success")
    return redirect(url_for("admin.users", role=user.role))


@bp.get("/stores")
@role_required("admin")
def stores():
    status = request.args.get("status", "")
    query = Store.query
    if status in STORE_STATUSES:
        query = query.filter_by(approval_status=status)
    return render_template("admin/stores.html", page=_paginate(query.order_by(Store.id.desc())),
                           status=status, statuses=STORE_STATUSES)


@bp.get("/stores/<int:store_id>")
@role_required("admin")
def store(store_id):
    item = db.get_or_404(Store, store_id)
    decisions = [d for d, allowed in STORE_DECISIONS.items() if item.approval_status in allowed]
    return render_template("admin/store.html", store=item, decisions=decisions,
                           impact=analytics.impact(item.id),
                           product_count=Product.query.filter_by(store_id=item.id).count())


@bp.post("/stores/<int:store_id>/decide")
@role_required("admin")
def decide_store(store_id):
    item = Store.query.filter_by(id=store_id).with_for_update().first_or_404()
    decision = request.form.get("decision", "")
    note = request.form.get("note", "").strip()[:400] or None
    if item.approval_status not in STORE_DECISIONS.get(decision, ()):
        flash("That decision does not apply to this store any more.", "error")
    elif decision != "approved" and not note:
        flash("Give the store a reason.", "error")
    else:
        item.approval_status = decision
        db.session.add(StoreApproval(store_id=item.id, reviewer_id=current_user.id,
                                     decision=decision, note=note))
        message = ("Your products are now visible to customers." if decision == "approved"
                   else f"Reason: {note}")
        notify(item.owner_id, "store", f"Your store was {decision}", message, link="/store")
        db.session.commit()
        flash(f"{item.name} is {decision}.", "success")
    return redirect(url_for("admin.store", store_id=store_id))


@bp.get("/products")
@role_required("admin")
def products():
    text = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    query = Product.query
    if status in ("approved", "blocked"):
        query = query.filter_by(moderation_status=status)
    if text:
        query = query.join(Store).filter(db.or_(Product.name.contains(text, autoescape=True),
                                                Store.name.contains(text, autoescape=True)))
    return render_template("admin/products.html", text=text, status=status,
                           page=_paginate(query.order_by(Product.id.desc())),
                           today=expiry.business_today())


@bp.get("/products/<int:product_id>")
@role_required("admin")
def product(product_id):
    item = db.get_or_404(Product, product_id)
    return render_template("admin/product.html", product=item,
                           rows=[(batch, batch_quote(batch)) for batch in item.batches])


@bp.post("/products/<int:product_id>/moderate")
@role_required("admin")
def moderate_product(product_id):
    item = db.get_or_404(Product, product_id)
    status = request.form.get("status")
    note = request.form.get("note", "").strip()[:400]
    if status not in ("approved", "blocked"):
        abort(400)
    if status == "blocked" and not note:
        flash("Give the store a reason for blocking this product.", "error")
    else:
        item.moderation_status = status
        item.moderation_note = note if status == "blocked" else None
        notify(item.store.owner_id, "inventory",
               f"{item.name} was {'blocked' if status == 'blocked' else 'unblocked'}",
               f"Reason: {note}" if status == "blocked" else "It can be sold again.",
               link=f"/store/products/{item.id}")
        db.session.commit()
        flash("Product blocked." if status == "blocked" else "Product unblocked.", "success")
    return redirect(url_for("admin.product", product_id=item.id))


@bp.get("/categories")
@role_required("admin")
def categories():
    return render_template("admin/categories.html", form=CategoryForm(),
                           categories=Category.query.order_by(Category.name).all(),
                           counts=dict(db.session.query(Product.category_id,
                                                        db.func.count(Product.id))
                                       .group_by(Product.category_id).all()))


@bp.route("/categories/new", methods=["GET", "POST"], defaults={"category_id": None})
@bp.route("/categories/<int:category_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def edit_category(category_id):
    item = db.get_or_404(Category, category_id) if category_id else None
    form = CategoryForm(obj=item)
    if form.validate_on_submit():
        if item is None:
            item = Category()
            db.session.add(item)
        form.populate_obj(item)
        try:
            db.session.commit()
            flash("Category saved.", "success")
            return redirect(url_for("admin.categories"))
        except IntegrityError:
            db.session.rollback()
            form.name.errors = ["There is already a category with that name."]
            item = db.session.get(Category, category_id) if category_id else None
    return render_template("admin/category_form.html", form=form, category=item)


@bp.post("/categories/<int:category_id>/toggle")
@role_required("admin")
def toggle_category(category_id):
    item = db.get_or_404(Category, category_id)
    item.is_active = not item.is_active
    db.session.commit()
    flash(f"{item.name} is {'visible' if item.is_active else 'hidden, with its products'}.",
          "success")
    return redirect(url_for("admin.categories"))


@bp.get("/orders")
@role_required("admin")
def orders():
    status = request.args.get("status", "")
    text = request.args.get("q", "").strip()
    query = Order.query
    if status in STATUS_LABELS:
        query = query.filter_by(status=status)
    if text:
        query = query.filter(Order.order_number.contains(text, autoescape=True))
    return render_template("admin/orders.html", page=_paginate(query.order_by(Order.id.desc())),
                           status=status, text=text, labels=STATUS_LABELS)


@bp.get("/orders/<int:order_id>")
@role_required("admin")
def order(order_id):
    return render_template("admin/order.html", order=db.get_or_404(Order, order_id))


@bp.get("/analytics")
@role_required("admin")
def analytics_page():
    return render_template("admin/analytics.html", impact=analytics.impact(),
                           months=analytics.monthly_orders(), by_store=analytics.sales_by_store(),
                           by_category=analytics.sales_by_category())
