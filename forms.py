"""Form definitions. Everything here is validated on the server."""
from datetime import timedelta
from decimal import Decimal

from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField
from wtforms import (BooleanField, DateField, DecimalField, HiddenField, IntegerField,
                     PasswordField, RadioField, SelectField, StringField, TextAreaField)
from wtforms.validators import (EqualTo, InputRequired, Length, NumberRange, Optional, Regexp,
                                ValidationError)

from services.expiry import business_today

STORE_TYPES = [("grocery", "Grocery store"), ("supermarket", "Supermarket"),
               ("bakery", "Bakery")]
STORAGE_TYPES = [("ambient", "Room temperature"), ("chilled", "Chilled (0–5 °C)"),
                 ("frozen", "Frozen (−18 °C)")]
DATE_TYPES = [
    ("best_before", "Best before: a quality date"),
    ("use_by", "Use by: a safety date"),
]


def _strip(value):
    return value.strip() if isinstance(value, str) else value


def _lower(value):
    return value.strip().lower() if isinstance(value, str) else value


def _blank_to_none(value):
    return (value.strip() or None) if isinstance(value, str) else value


def text(label, maximum, required=True, cls=StringField, **kwargs):
    checks = [InputRequired("This field is required.") if required else Optional(),
              Length(max=maximum)]
    if required:
        checks.insert(1, Regexp(r"(?s).*\S", message="This field is required."))
    return cls(label, validators=checks, filters=[_strip if required else _blank_to_none],
               **kwargs)


def email():
    return StringField("Email", filters=[_lower], validators=[
        InputRequired("Enter your email."), Length(max=190),
        Regexp(r"^[^@\s]+@[^@\s]+\.[^@\s.]+$", message="Enter a valid email address.")])


def phone(required=True, label="Phone"):
    return StringField(label, filters=[_blank_to_none], validators=[
        InputRequired("Enter a phone number.") if required else Optional(),
        Regexp(r"^\+?[0-9][0-9 \-]{6,17}$", message="Enter a valid phone number.")])


def new_password(label="Password"):
    return PasswordField(label, validators=[
        InputRequired("Choose a password."), Length(8, 128, "Use at least 8 characters."),
        Regexp(r"^(?=.*[A-Za-z])(?=.*\d).+$", message="Include a letter and a number.")],
        description="At least 8 characters, with a letter and a number.")


class LoginForm(FlaskForm):
    email = email()
    password = PasswordField("Password", validators=[InputRequired("Enter your password."),
                                                     Length(max=128)])


class RegisterForm(FlaskForm):
    full_name = text("Full name", 120)
    email = email()
    phone = phone(required=False, label="Phone (optional)")
    password = new_password()
    confirm = PasswordField("Repeat password", validators=[
        InputRequired("Repeat the password."), EqualTo("password", "The passwords differ.")])


class StoreFields:
    store_name = text("Store name", 140)
    store_type = SelectField("Store type", choices=STORE_TYPES)
    store_phone = phone(label="Store phone")
    address = text("Street address", 300)
    city = text("City", 80)
    pincode = StringField("PIN code", filters=[_strip], validators=[
        InputRequired("Enter the PIN code."),
        Regexp(r"^[1-9][0-9]{5}$", message="Enter a 6-digit PIN code.")])


class StoreRegisterForm(StoreFields, RegisterForm):
    pass


class StoreProfileForm(StoreFields, FlaskForm):
    description = text("About the store", 600, required=False, cls=TextAreaField)
    opening_hours = text("Opening hours", 120, required=False)
    latitude = DecimalField("Latitude", places=6, validators=[Optional(), NumberRange(-90, 90)])
    longitude = DecimalField("Longitude", places=6,
                             validators=[Optional(), NumberRange(-180, 180)])
    supports_delivery = BooleanField("This store delivers its own orders")
    delivery_fee = DecimalField("Delivery fee (₹)", places=2, default=Decimal("0"),
                                validators=[Optional(), NumberRange(0, 1000)])


class ProfileForm(FlaskForm):
    full_name = text("Full name", 120)
    phone = phone(required=False)
    address = text("Delivery address", 300, required=False, cls=TextAreaField)


class PasswordForm(FlaskForm):
    current = PasswordField("Current password", validators=[InputRequired(), Length(max=128)])
    password = new_password("New password")
    confirm = PasswordField("Repeat new password", validators=[
        InputRequired(), EqualTo("password", "The passwords differ.")])


class ProductForm(FlaskForm):
    name = text("Product name", 140)
    brand = text("Brand", 80, required=False)
    category_id = SelectField("Category", coerce=int)
    description = text("Description", 2000, cls=TextAreaField)
    unit_label = text("Pack size", 40, description="Shown to customers, e.g. 400 g loaf")
    unit_weight_grams = IntegerField(
        "Pack weight in grams", validators=[Optional(), NumberRange(1, 100_000)],
        description="Used only to estimate how much food is rescued.")
    original_price = DecimalField("Original price (₹)", places=2, validators=[
        InputRequired("Enter a price."), NumberRange(Decimal("0.10"), 100_000)],
        description="The default for new batches.")
    storage_type = SelectField("Storage", choices=STORAGE_TYPES)
    storage_instructions = text("Storage instructions", 300)
    min_sale_days = IntegerField(
        "Stop selling when fewer than this many days are left", default=1,
        validators=[InputRequired(), NumberRange(1, 30)],
        description="1 is the minimum. Raise it for food that needs a longer safety margin.")
    low_stock_threshold = IntegerField("Low-stock alert at", default=5, validators=[
        InputRequired(), NumberRange(0, 10_000)])
    image = FileField("Photo", validators=[
        FileAllowed(["jpg", "jpeg", "png", "webp"], "Use a JPG, PNG or WebP image.")],
        description="JPG, PNG or WebP, up to 4 MB.")


class BatchForm(FlaskForm):
    batch_number = text("Batch number", 60)
    quantity = IntegerField("Quantity in stock", validators=[
        InputRequired("Enter a quantity."), NumberRange(0, 100_000)])
    seen_quantity = HiddenField()
    original_price = DecimalField("Original price (₹)", places=2, validators=[
        InputRequired("Enter a price."), NumberRange(Decimal("0.10"), 100_000)])
    date_type = SelectField("Type of date on the pack", choices=DATE_TYPES)
    expiry_date = DateField("Date on the pack", validators=[InputRequired("Enter the date.")])

    def validate_expiry_date(self, field):
        if field.data and field.data > business_today() + timedelta(days=3650):
            raise ValidationError("That date is more than 10 years away.")


class CategoryForm(FlaskForm):
    name = text("Name", 80)
    description = text("Description", 300, required=False)


class ReviewForm(FlaskForm):
    rating = RadioField("Rating", coerce=int, choices=[(n, str(n)) for n in range(5, 0, -1)])
    comment = text("Comment (optional)", 600, required=False, cls=TextAreaField)


class ContactForm(FlaskForm):
    name = text("Your name", 120)
    email = email()
    message = text("Message", 1000, cls=TextAreaField)


class CheckoutForm(FlaskForm):
    contact_name = text("Full name", 120)
    contact_phone = phone()
    delivery_address = text("Delivery address", 300, required=False, cls=TextAreaField)
    customer_note = text("Note for the store (optional)", 300, required=False)
    payment_method = RadioField("Payment", default="cash_on_pickup", choices=[
        ("cash_on_pickup", "Cash on pickup"), ("sandbox", "Payment sandbox (simulated)")])
    sandbox_result = SelectField("Sandbox result", choices=[
        ("approve", "Approve the payment"), ("decline", "Decline the payment")])
    checkout_token = HiddenField(validators=[InputRequired(), Length(36, 36)])
    fingerprint = HiddenField(validators=[InputRequired(), Length(64, 64)])
