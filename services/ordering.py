"""Checkout and the order lifecycle. Each public function is one transaction."""
import secrets
from decimal import Decimal

from extensions import db
from models import Order, OrderItem
from models.base import utcnow
from services import expiry
from services.cart import get_cart, summarise
from services.inventory import lock_batches, return_stock, take_stock
from services.notification import notify

# What a store may do next: status -> {new status: button label}
STORE_ACTIONS = {
    "pending": {"accepted": "Accept order", "rejected": "Reject order"},
    "accepted": {"preparing": "Start preparing", "cancelled": "Cancel order"},
    "preparing": {"ready": "Mark ready for pickup", "dispatched": "Mark dispatched",
                  "cancelled": "Cancel order"},
    "ready": {"completed": "Mark collected", "cancelled": "Cancel order"},
    "dispatched": {"completed": "Mark delivered"},
}
CUSTOMER_CANCELLABLE = {"pending", "accepted"}
NEEDS_REASON = {"rejected", "cancelled"}
HANDOVER = {"ready", "dispatched"}
TIMESTAMPS = {"accepted": "accepted_at", "preparing": "preparing_at", "ready": "ready_at",
              "dispatched": "dispatched_at", "completed": "completed_at",
              "rejected": "closed_at", "cancelled": "closed_at"}


class CheckoutError(Exception):
    """Checkout stopped and nothing was saved. The message is for the customer."""


def _order_number(today):
    return f"SB{today:%y%m%d}-{secrets.token_hex(3).upper()}"


def orders_for_token(user, token):
    return Order.query.filter_by(customer_id=user.id, checkout_token=token).all()


def place_orders(user, *, token, fingerprint, fulfilment, contact_name, contact_phone,
                 delivery_address, customer_note, payment_method, sandbox_approved=True):
    """Turn the cart into one order per store. All of them succeed, or none do.

    `fulfilment` maps store id to 'pickup' or 'delivery'.
    """
    try:
        # Locking the cart makes a double-submitted form wait here, then find
        # the orders the first submission created.
        cart = get_cart(user, lock=True)
        existing = orders_for_token(user, token)
        if existing:
            db.session.rollback()
            return orders_for_token(user, token)
        if not cart.items:
            raise CheckoutError("Your cart is empty.")

        lock_batches([item.batch_id for item in cart.items])
        summary = summarise(cart)  # prices, dates, eligibility and stock, all fresh
        if summary.has_problems:
            raise CheckoutError("Some items are no longer available. "
                                "Please review your cart.")
        if summary.fingerprint != fingerprint:
            raise CheckoutError("Prices or quantities changed since you opened checkout. "
                                "Please check the new total and confirm again.")

        for group in summary.groups:
            choice = fulfilment.get(group.store.id, "pickup")
            if choice not in {"pickup", "delivery"}:
                raise CheckoutError("Choose pickup or delivery.")
            if choice == "delivery":
                if not group.can_deliver:
                    raise CheckoutError(f"{group.store.name} cannot deliver these items. "
                                        "Please choose pickup.")
                if not delivery_address:
                    raise CheckoutError("Enter a delivery address.")
                if payment_method == "cash_on_pickup":
                    raise CheckoutError("Cash on pickup is only for pickup orders. Choose "
                                        "the payment sandbox for delivery.")
        if payment_method == "sandbox" and not sandbox_approved:
            raise CheckoutError("The sandbox payment was declined, as you asked. "
                                "No order was placed.")

        today = expiry.business_today()
        orders = []
        for group in summary.groups:
            delivery = fulfilment.get(group.store.id) == "delivery"
            fee = group.store.delivery_fee if delivery else Decimal("0.00")
            order = Order(
                order_number=_order_number(today), checkout_token=token, customer_id=user.id,
                store_id=group.store.id, fulfilment="delivery" if delivery else "pickup",
                contact_name=contact_name, contact_phone=contact_phone,
                delivery_address=delivery_address if delivery else None,
                customer_note=customer_note or None, payment_method=payment_method,
                payment_status="paid" if payment_method == "sandbox" else "unpaid",
                original_total=group.original_total, subtotal=group.subtotal,
                delivery_fee=fee, total=group.subtotal + fee, order_date=today)
            for line in group.lines:
                batch, product = line.batch, line.batch.product
                take_stock(batch, line.item.quantity)
                order.items.append(OrderItem(
                    product_id=product.id, batch_id=batch.id, product_name=product.name,
                    unit_label=product.unit_label, batch_number=batch.batch_number,
                    date_type=batch.date_type, expiry_date=batch.expiry_date,
                    unit_weight_grams=product.unit_weight_grams, quantity=line.item.quantity,
                    original_unit_price=line.quote.original_price,
                    discount_percent=line.quote.percent, unit_price=line.quote.final_price,
                    line_total=line.total))
            db.session.add(order)
            orders.append(order)
        cart.items.clear()
        db.session.flush()

        for order in orders:
            notify(order.store.owner_id, "order", f"New order {order.order_number}",
                   f"{order.item_count} item(s), total ₹{order.total}.",
                   link=f"/store/orders/{order.id}")
            notify(user.id, "order", f"Order {order.order_number} placed",
                   f"{order.store.name} has been asked to confirm your order.",
                   link=f"/orders/{order.id}")
        db.session.commit()
        return orders
    except Exception:
        db.session.rollback()
        raise


def available_actions(order):
    """Next steps for the store, given how the order is fulfilled and its dates."""
    actions = dict(STORE_ACTIONS.get(order.status, {}))
    actions.pop("dispatched" if order.fulfilment == "pickup" else "ready", None)
    if order.status != "dispatched" and has_expired_items(order):
        actions = {s: label for s, label in actions.items() if s in NEEDS_REASON}
    return actions


def has_expired_items(order):
    today = expiry.business_today()
    return any(item.expiry_date <= today for item in order.items)


def _lock_order(order_id):
    return (Order.query.filter_by(id=order_id).with_for_update()
            .execution_options(populate_existing=True).one())


def _apply_status(order, status, reason=None):
    order.status = status
    setattr(order, TIMESTAMPS[status], utcnow())
    if status in NEEDS_REASON:
        order.status_reason = reason
        return_stock(order)
        if order.payment_status == "paid":
            order.payment_status = "refunded"
    elif status == "completed" and order.payment_method == "cash_on_pickup":
        order.payment_status = "paid"


def store_update_status(order_id, status, reason=None):
    """Move an order on. Raises ValueError if that step is not allowed."""
    try:
        order = _lock_order(order_id)
        if status not in available_actions(order):
            if status in STORE_ACTIONS.get(order.status, {}) and has_expired_items(order):
                raise ValueError("This order contains food that has reached its date, so it "
                                 "cannot be handed over. Please cancel it.")
            raise ValueError(f"This order is {order.status_label.lower()} and cannot be "
                             "changed that way.")
        if status in NEEDS_REASON and not reason:
            raise ValueError("Give the customer a reason.")
        _apply_status(order, status, reason)
        message = f"{order.store.name} updated your order to: {order.status_label}."
        if reason and status in NEEDS_REASON:
            message += f" Reason: {reason}"
        notify(order.customer_id, "order",
               f"Order {order.order_number}: {order.status_label}", message,
               link=f"/orders/{order.id}")
        db.session.commit()
        return order
    except Exception:
        db.session.rollback()
        raise


def customer_cancel(order_id):
    try:
        order = _lock_order(order_id)
        if order.status not in CUSTOMER_CANCELLABLE:
            raise ValueError("The store has already started on this order, so it can no "
                             "longer be cancelled here. Please call the store.")
        _apply_status(order, "cancelled", "Cancelled by customer")
        notify(order.store.owner_id, "order", f"Order {order.order_number} cancelled",
               "The customer cancelled this order. Its stock has been returned.",
               link=f"/store/orders/{order.id}")
        db.session.commit()
        return order
    except Exception:
        db.session.rollback()
        raise
