from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from flask import (Blueprint, abort, current_app, flash, jsonify, redirect, render_template,
                   request, url_for)
from flask_login import current_user
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from extensions import db
from forms import BatchForm, ProductForm, StoreProfileForm
from models import Category, Order, OrderItem, Product, ProductBatch, StoreApproval
from models.order import STATUS_LABELS
from routes.helpers import page_arg, role_required
from services import analytics, expiry, ordering
from services.discount import quote
from services.inventory import adjust_stock, batch_quote, lock_batches
from services.notification import notify_admins
from services.uploads import delete_image, save_image

bp = Blueprint("store", __name__, url_prefix="/store")


def my_store():
    return current_user.store


def _own_product(product_id):
    product = db.session.get(Product, product_id)
    if product is None or product.store_id != my_store().id:
        abort(404)
    return product


def _own_batch(batch_id):
    batch = db.session.get(ProductBatch, batch_id)
    if batch is None or batch.product.store_id != my_store().id:
        abort(404)
    return batch


def _own_order(order_id):
    order = db.session.get(Order, order_id)
    if order is None or order.store_id != my_store().id:
        abort(404)
    return order


def low_stock(store_id):
    """Active products whose unexpired stock, over all batches, is at or below
    the product's own alert level."""
    in_stock = func.coalesce(func.sum(ProductBatch.quantity_available), 0)
    return (db.session.query(Product, in_stock)
            .outerjoin(ProductBatch, (ProductBatch.product_id == Product.id)
                       & ProductBatch.is_active.is_(True)
                       & (ProductBatch.sell_until >= expiry.business_today()))
            .filter(Product.store_id == store_id, Product.is_active.is_(True))
            .group_by(Product.id).having(in_stock <= Product.low_stock_threshold)
            .order_by(in_stock).all())


@bp.get("")
@role_required("store_owner")
def dashboard():
    store = my_store()
    expiry.run_expiry_sweep(store.id)  # alerts refresh here even without a schedule
    products = Product.query.filter_by(store_id=store.id)
    active_batches = (ProductBatch.query.join(Product).filter(
        Product.store_id == store.id, ProductBatch.is_active.is_(True),
        ProductBatch.quantity_available > 0,
        ProductBatch.sell_until >= expiry.business_today()).count())
    orders = Order.query.filter_by(store_id=store.id)
    return render_template(
        "store/dashboard.html", store=store, product_count=products.count(),
        active_batches=active_batches, buckets=expiry.expiry_buckets(store.id),
        low_stock=low_stock(store.id), order_count=orders.count(),
        new_orders=orders.filter_by(status="pending").order_by(Order.id).limit(6).all(),
        pending_count=orders.filter_by(status="pending").count(),
        impact=analytics.impact(store.id))


@bp.route("/profile", methods=["GET", "POST"])
@role_required("store_owner")
def profile():
    store = my_store()
    form = StoreProfileForm(obj=store)
    if request.method == "GET":
        form.store_name.data, form.store_phone.data = store.name, store.phone
    if form.validate_on_submit():
        for field in ("store_type", "address", "city", "pincode", "description",
                      "opening_hours", "latitude", "longitude", "supports_delivery"):
            setattr(store, field, getattr(form, field).data)
        store.name, store.phone = form.store_name.data, form.store_phone.data
        store.delivery_fee = form.delivery_fee.data or Decimal("0")
        db.session.commit()
        flash("Store profile saved.", "success")
        return redirect(url_for("store.profile"))
    return render_template("store/profile.html", store=store, form=form)


@bp.post("/resubmit")
@role_required("store_owner")
def resubmit():
    store = my_store()
    if store.approval_status != "rejected":
        flash("Only a rejected registration can be sent again.", "error")
        return redirect(url_for("store.dashboard"))
    store.approval_status = "pending"
    store.approvals.append(StoreApproval(decision="submitted"))
    notify_admins("store", f"{store.name} has asked for another review",
                  "The store updated its details after being rejected.",
                  link=f"/admin/stores/{store.id}")
    db.session.commit()
    flash("Your store has been sent for review again.", "success")
    return redirect(url_for("store.dashboard"))


# --- Products -----------------------------------------------------------------

@bp.get("/products")
@role_required("store_owner")
def products():
    text = request.args.get("q", "").strip()
    query = Product.query.filter_by(store_id=my_store().id)
    if text:
        query = query.filter(Product.name.contains(text, autoescape=True))
    page = query.order_by(Product.is_active.desc(), Product.name).paginate(
        page=page_arg(), per_page=current_app.config["ROWS_PER_PAGE"], error_out=False)
    return render_template("store/products.html", page=page, text=text,
                           today=expiry.business_today())


def _product_form(product=None):
    form = ProductForm(obj=product)
    form.category_id.choices = [
        (c.id, c.name) for c in Category.query.order_by(Category.name)
        if c.is_active or (product and c.id == product.category_id)]
    return form


def _save_product(form, product):
    """Copy the form onto the product. Returns False if the image was refused."""
    new_image = None
    if form.image.data and getattr(form.image.data, "filename", ""):
        try:
            new_image = save_image(form.image.data)
        except ValueError as error:
            form.image.errors = [str(error)]
            return False
    for field in ("name", "brand", "category_id", "description", "unit_label",
                  "unit_weight_grams", "original_price", "storage_type",
                  "storage_instructions", "min_sale_days", "low_stock_threshold"):
        setattr(product, field, getattr(form, field).data)
    old_image = product.image
    if new_image:
        product.image = new_image
    for batch in product.batches:
        batch.refresh_sell_until(product.min_sale_days)
    db.session.add(product)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        delete_image(new_image)
        raise
    if new_image:
        delete_image(old_image)
    return True


@bp.route("/products/new", methods=["GET", "POST"])
@role_required("store_owner")
def new_product():
    form = _product_form()
    if form.validate_on_submit():
        product = Product(store_id=my_store().id)
        if _save_product(form, product):
            flash("Product added. Now add a batch with its date and stock.", "success")
            return redirect(url_for("store.new_batch", product_id=product.id))
    return render_template("store/product_form.html", form=form, product=None)


@bp.get("/products/<int:product_id>")
@role_required("store_owner")
def product(product_id):
    item = _own_product(product_id)
    return render_template("store/product.html", product=item,
                           rows=[(batch, batch_quote(batch)) for batch in item.batches])


@bp.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
@role_required("store_owner")
def edit_product(product_id):
    item = _own_product(product_id)
    form = _product_form(item)
    if form.validate_on_submit() and _save_product(form, item):
        flash("Product saved.", "success")
        return redirect(url_for("store.product", product_id=item.id))
    return render_template("store/product_form.html", form=form, product=item)


@bp.post("/products/<int:product_id>/toggle")
@role_required("store_owner")
def toggle_product(product_id):
    item = _own_product(product_id)
    item.is_active = not item.is_active
    db.session.commit()
    flash("Product is listed again." if item.is_active else "Product is hidden from customers.",
          "success")
    return redirect(url_for("store.product", product_id=item.id))


@bp.post("/products/<int:product_id>/delete")
@role_required("store_owner")
def delete_product(product_id):
    item = _own_product(product_id)
    image = item.image
    if not OrderItem.query.filter_by(product_id=item.id).first():
        try:
            db.session.delete(item)
            db.session.commit()
            delete_image(image)
            flash("Product deleted.", "success")
            return redirect(url_for("store.products"))
        except IntegrityError:  # it was ordered a moment ago
            db.session.rollback()
            item = _own_product(product_id)
    item.is_active = False
    db.session.commit()
    flash("This product has past orders, so it was hidden instead of deleted.", "info")
    return redirect(url_for("store.products"))


# --- Batches ------------------------------------------------------------------

@bp.get("/inventory")
@role_required("store_owner")
def inventory():
    today = expiry.business_today()
    view = request.args.get("view", "all")
    query = (ProductBatch.query.join(Product).filter(Product.store_id == my_store().id))
    in_stock = ProductBatch.quantity_available > 0
    views = {
        "all": None,
        "tomorrow": (in_stock, ProductBatch.expiry_date == today + timedelta(days=1)),
        "two_days": (in_stock, ProductBatch.expiry_date > today,
                     ProductBatch.expiry_date <= today + timedelta(days=2)),
        "five_days": (in_stock, ProductBatch.expiry_date > today,
                      ProductBatch.expiry_date <= today + timedelta(days=5)),
        "expired": (in_stock, ProductBatch.expiry_date <= today),
    }
    if views.get(view):
        query = query.filter(*views[view])
    page = query.order_by(ProductBatch.expiry_date.desc() if view in ("all", "expired")
                          else ProductBatch.expiry_date, ProductBatch.id).paginate(
        page=page_arg(), per_page=current_app.config["ROWS_PER_PAGE"], error_out=False)
    return render_template("store/inventory.html", page=page, view=view,
                           rows=[(batch, batch_quote(batch)) for batch in page.items],
                           low_stock=low_stock(my_store().id))


def _commit_batch(form):
    try:
        db.session.commit()
        return True
    except IntegrityError:
        db.session.rollback()
        form.batch_number.errors = ["This product already has a batch with that number."]
        return False


@bp.route("/products/<int:product_id>/batches/new", methods=["GET", "POST"])
@role_required("store_owner")
def new_batch(product_id):
    item = _own_product(product_id)
    form = BatchForm()
    if request.method == "GET":
        form.original_price.data = item.original_price
    if form.validate_on_submit():
        if form.expiry_date.data <= expiry.business_today():
            form.expiry_date.errors = ["This date has already been reached. "
                                       "Expired food cannot be listed."]
        elif form.quantity.data < 1:
            form.quantity.errors = ["Enter at least 1."]
        else:
            batch = ProductBatch(
                product_id=item.id, batch_number=form.batch_number.data,
                initial_quantity=form.quantity.data, quantity_available=form.quantity.data,
                original_price=form.original_price.data, date_type=form.date_type.data,
                expiry_date=form.expiry_date.data)
            batch.refresh_sell_until(item.min_sale_days)
            db.session.add(batch)
            if _commit_batch(form):
                flash("Batch added.", "success")
                return redirect(url_for("store.product", product_id=product_id))
            item = _own_product(product_id)
    return render_template("store/batch_form.html", form=form, product=item, batch=None)


@bp.route("/batches/<int:batch_id>/edit", methods=["GET", "POST"])
@role_required("store_owner")
def edit_batch(batch_id):
    batch = _own_batch(batch_id)
    product_id = batch.product_id
    form = BatchForm(obj=batch)
    if request.method == "GET":
        form.quantity.data = form.seen_quantity.data = batch.quantity_available
    if form.validate_on_submit():
        batch = lock_batches([batch_id])[batch_id]
        try:
            seen = int(form.seen_quantity.data)
        except (TypeError, ValueError):
            abort(400)
        try:
            adjust_stock(batch, seen, form.quantity.data)
        except ValueError as error:
            db.session.rollback()
            form.quantity.errors = [str(error)]
            form.seen_quantity.data = _own_batch(batch_id).quantity_available
        else:
            batch.batch_number = form.batch_number.data
            batch.original_price = form.original_price.data
            batch.date_type = form.date_type.data
            batch.expiry_date = form.expiry_date.data
            batch.refresh_sell_until()
            if _commit_batch(form):
                flash("Batch saved.", "success")
                return redirect(url_for("store.product", product_id=product_id))
        batch = _own_batch(batch_id)
    return render_template("store/batch_form.html", form=form, product=batch.product,
                           batch=batch)


@bp.post("/batches/<int:batch_id>/toggle")
@role_required("store_owner")
def toggle_batch(batch_id):
    batch = _own_batch(batch_id)
    batch.is_active = not batch.is_active
    db.session.commit()
    flash("Batch is back on sale." if batch.is_active else "Batch taken off sale.", "success")
    return redirect(url_for("store.product", product_id=batch.product_id))


@bp.get("/price-preview")
@role_required("store_owner")
def price_preview():
    """Suggested discount for the batch form, from the same engine as checkout."""
    try:
        when = date.fromisoformat(request.args.get("expiry_date", ""))
        price = Decimal(request.args.get("original_price", ""))
        if not price.is_finite() or not 0 < price <= 100_000:
            raise ValueError
    except (ValueError, InvalidOperation):
        return jsonify(ok=False), 400
    result = quote(price, when, expiry.business_today())
    return jsonify(ok=True, days_left=result.days_left, expired=result.is_expired,
                   percent=result.percent, original_price=str(result.original_price),
                   final_price=None if result.is_expired else str(result.final_price))


# --- Orders -------------------------------------------------------------------

@bp.get("/orders")
@role_required("store_owner")
def orders():
    status = request.args.get("status", "")
    query = Order.query.filter_by(store_id=my_store().id)
    if status in STATUS_LABELS:
        query = query.filter_by(status=status)
    page = query.order_by(Order.id.desc()).paginate(
        page=page_arg(), per_page=current_app.config["ROWS_PER_PAGE"], error_out=False)
    return render_template("store/orders.html", page=page, status=status,
                           labels=STATUS_LABELS)


@bp.get("/orders/<int:order_id>")
@role_required("store_owner")
def order(order_id):
    item = _own_order(order_id)
    return render_template("store/order.html", order=item,
                           actions=ordering.available_actions(item),
                           needs_reason=ordering.NEEDS_REASON,
                           expired=item.status in ordering.STORE_ACTIONS
                           and item.status != "dispatched"
                           and ordering.has_expired_items(item))


@bp.post("/orders/<int:order_id>/status")
@role_required("store_owner")
def update_order(order_id):
    _own_order(order_id)
    try:
        item = ordering.store_update_status(order_id, request.form.get("status", ""),
                                            request.form.get("reason", "").strip()[:300])
        flash(f"Order is now: {item.status_label}.", "success")
    except ValueError as error:
        flash(str(error), "error")
    return redirect(url_for("store.order", order_id=order_id))


@bp.get("/analytics")
@role_required("store_owner")
def analytics_page():
    store = my_store()
    return render_template("store/analytics.html", impact=analytics.impact(store.id),
                           months=analytics.monthly_orders(store.id),
                           by_category=analytics.sales_by_category(store.id))
