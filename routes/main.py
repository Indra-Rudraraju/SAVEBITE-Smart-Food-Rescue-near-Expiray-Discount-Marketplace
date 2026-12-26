from math import asin, cos, radians, sin, sqrt

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func

from extensions import db
from forms import STORE_TYPES, ContactForm
from models import Category, Notification, Product, ProductBatch, Store, User
from routes.helpers import RateLimiter, page_arg
from services import analytics
from services.discount import NEAR_EXPIRY_DAYS
from services.inventory import join_listing, search_listings, sellable_filters
from services.notification import notify_admins

bp = Blueprint("main", __name__)
contact_messages = RateLimiter()


def approved_stores():
    return (Store.query.join(User, Store.owner_id == User.id)
            .filter(Store.approval_status == "approved", User.status == "active"))


def _product_counts(column):
    query = join_listing(db.session.query(
        column, func.count(func.distinct(Product.id))).select_from(ProductBatch))
    return dict(query.filter(*sellable_filters()).group_by(column).all())


@bp.get("/")
def index():
    deals = search_listings(min_discount=50, sort="deals").limit(8).all()
    shown = [batch.id for batch, _ in deals]
    near_expiry = (search_listings(min_discount=10, sort="expiry")
                   .filter(ProductBatch.id.notin_(shown)).limit(4).all())
    return render_template(
        "index.html", deals=deals, near_expiry=near_expiry,
        categories=Category.query.filter_by(is_active=True).order_by(Category.name).all(),
        category_counts=_product_counts(Category.id),
        stores=approved_stores().order_by(Store.name).limit(4).all(),
        store_counts=_product_counts(Store.id), impact=analytics.impact(),
        near_expiry_days=NEAR_EXPIRY_DAYS)


@bp.get("/categories")
def categories():
    return render_template(
        "public/categories.html", counts=_product_counts(Category.id),
        categories=Category.query.filter_by(is_active=True).order_by(Category.name).all())


def distance_km(lat1, lng1, lat2, lng2):
    """Straight-line distance between two points (haversine)."""
    lat1, lng1, lat2, lng2 = (radians(float(v)) for v in (lat1, lng1, lat2, lng2))
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 2 * 6371 * asin(sqrt(min(1, a)))


@bp.get("/stores")
def stores():
    city = request.args.get("city", "").strip()
    kind = request.args.get("type", "").strip()
    lat = request.args.get("lat", type=float)
    lng = request.args.get("lng", type=float)
    located = (lat is not None and lng is not None
               and -90 <= lat <= 90 and -180 <= lng <= 180)
    query = approved_stores()
    if city:
        query = query.filter(Store.city == city)
    if kind:
        query = query.filter(Store.store_type == kind)
    rows = [(store, distance_km(lat, lng, store.latitude, store.longitude)
             if located and store.latitude is not None and store.longitude is not None
             else None)
            for store in query.order_by(Store.name).all()]
    if located:
        rows.sort(key=lambda row: (row[1] is None, row[1] or 0))
    cities = [c for (c,) in approved_stores().with_entities(Store.city).distinct()
              .order_by(Store.city)]
    return render_template("public/stores.html", rows=rows, cities=cities, city=city,
                           kind=kind, store_types=STORE_TYPES, located=located,
                           counts=_product_counts(Store.id))


@bp.get("/stores/<int:store_id>")
def store_page(store_id):
    store = approved_stores().filter(Store.id == store_id).first_or_404()
    listings = search_listings(store_id=store.id).paginate(page=page_arg(), per_page=12,
                                                           error_out=False)
    return render_template("public/store.html", store=store, listings=listings)


@bp.get("/about")
def about():
    return render_template("public/about.html", impact=analytics.impact())


@bp.route("/contact", methods=["GET", "POST"])
def contact():
    form = ContactForm()
    if request.method == "GET" and current_user.is_authenticated:
        form.name.data, form.email.data = current_user.full_name, current_user.email
    if form.validate_on_submit():
        if contact_messages.is_blocked(request.remote_addr, 5, 3600):
            flash("You have sent several messages already. Please try again later.", "error")
            return render_template("public/contact.html", form=form), 429
        contact_messages.record(request.remote_addr)
        sent = notify_admins("contact", f"Message from {form.name.data}",
                             f"{form.message.data}\n\nReply to: {form.email.data}")
        db.session.commit()
        if sent:
            flash("Thanks, your message has reached the SaveBite team.", "success")
            return redirect(url_for("main.contact"))
        flash("Messages cannot be received right now. Please try again later.", "error")
    return render_template("public/contact.html", form=form)


@bp.get("/notifications")
@login_required
def notifications():
    page = (Notification.query.filter_by(user_id=current_user.id)
            .order_by(Notification.id.desc())
            .paginate(page=page_arg(), per_page=20, error_out=False))
    return render_template("public/notifications.html", page=page)


@bp.post("/notifications/<int:note_id>/open")
@login_required
def open_notification(note_id):
    note = db.session.get(Notification, note_id)
    if note is None or note.user_id != current_user.id:
        abort(404)
    note.is_read = True
    db.session.commit()
    return redirect(note.link or url_for("main.notifications"))


@bp.post("/notifications/read-all")
@login_required
def read_all_notifications():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update(
        {"is_read": True})
    db.session.commit()
    return redirect(url_for("main.notifications"))
