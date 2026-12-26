"""The saved shopping cart. Prices are recalculated every time it is read."""
import hashlib
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy.exc import IntegrityError

from extensions import db
from models import Cart, CartItem, ProductBatch
from services.inventory import batch_quote, can_deliver, why_not_sellable

MAX_PER_LINE = 50


@dataclass
class CartLine:
    item: CartItem
    quote: object
    problem: str | None

    @property
    def batch(self):
        return self.item.batch

    @property
    def original_total(self):
        return self.quote.original_price * self.item.quantity

    @property
    def total(self):
        return Decimal("0.00") if self.problem else self.quote.final_price * self.item.quantity


@dataclass
class StoreGroup:
    store: object
    lines: list = field(default_factory=list)

    @property
    def subtotal(self):
        return sum((line.total for line in self.lines), Decimal("0.00"))

    @property
    def original_total(self):
        return sum((line.original_total for line in self.lines), Decimal("0.00"))

    @property
    def can_deliver(self):
        return self.store.supports_delivery and all(can_deliver(l.batch) for l in self.lines)


@dataclass
class CartSummary:
    lines: list

    @property
    def groups(self):
        groups = {}
        for line in self.lines:
            store = line.batch.product.store
            groups.setdefault(store.id, StoreGroup(store)).lines.append(line)
        return list(groups.values())

    @property
    def has_problems(self):
        return any(line.problem for line in self.lines)

    @property
    def count(self):
        return sum(line.item.quantity for line in self.lines)

    @property
    def original_total(self):
        return sum((l.original_total for l in self.lines if not l.problem), Decimal("0.00"))

    @property
    def subtotal(self):
        return sum((line.total for line in self.lines), Decimal("0.00"))

    @property
    def savings(self):
        return self.original_total - self.subtotal

    @property
    def fingerprint(self):
        """Identifies exactly what the customer was shown at checkout.

        It is compared, never trusted: if anything changed since, the customer
        reviews the new total before an order is placed.
        """
        parts = [f"{l.item.batch_id}:{l.item.quantity}:{l.quote.final_price}"
                 for l in sorted(self.lines, key=lambda l: l.item.batch_id)]
        parts += [f"fee:{g.store.id}:{g.store.delivery_fee}"
                  for g in sorted(self.groups, key=lambda g: g.store.id)]
        return hashlib.sha256("|".join(parts).encode()).hexdigest()


def get_cart(user, lock=False):
    """Fetch the user's cart, creating it on first use."""
    query = Cart.query.filter_by(user_id=user.id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    cart = query.first()
    if cart is None:
        try:
            with db.session.begin_nested():
                db.session.add(Cart(user_id=user.id))
        except IntegrityError:
            pass  # a parallel request created it
        cart = query.first()
    return cart


def summarise(cart):
    lines = [CartLine(item, batch_quote(item.batch),
                      why_not_sellable(item.batch, item.quantity)) for item in cart.items]
    return CartSummary(lines)


def cart_count(user):
    total = (db.session.query(db.func.sum(CartItem.quantity)).join(Cart)
             .filter(Cart.user_id == user.id).scalar())
    return int(total or 0)


def _check_quantity(quantity):
    if quantity < 1:
        raise ValueError("Choose at least 1.")
    if quantity > MAX_PER_LINE:
        raise ValueError(f"You can buy up to {MAX_PER_LINE} of one batch per order.")


def add_item(user, batch_id, quantity):
    _check_quantity(quantity)
    batch = db.session.get(ProductBatch, batch_id)
    if batch is None:
        raise ValueError("That item no longer exists.")
    cart = get_cart(user, lock=True)
    item = CartItem.query.filter_by(cart_id=cart.id, batch_id=batch_id).first()
    wanted = quantity + (item.quantity if item else 0)
    _check_quantity(wanted)
    problem = why_not_sellable(batch, wanted)
    if problem:
        raise ValueError(problem)
    if item:
        item.quantity = wanted
    else:
        db.session.add(CartItem(cart_id=cart.id, batch_id=batch_id, quantity=wanted))
    db.session.commit()


def _own_item(user, item_id):
    return CartItem.query.join(Cart).filter(Cart.user_id == user.id,
                                            CartItem.id == item_id).first_or_404()


def update_item(user, item_id, quantity):
    _check_quantity(quantity)
    item = _own_item(user, item_id)
    problem = why_not_sellable(item.batch, quantity)
    if problem:
        raise ValueError(problem)
    item.quantity = quantity
    db.session.commit()


def remove_item(user, item_id):
    db.session.delete(_own_item(user, item_id))
    db.session.commit()
