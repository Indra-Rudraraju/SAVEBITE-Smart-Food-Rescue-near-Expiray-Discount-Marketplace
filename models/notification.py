from extensions import db
from models.base import foreign_key, utcnow


class Notification(db.Model):
    __tablename__ = "notifications"
    __table_args__ = (
        # Stops the same alert being raised twice, e.g. one per batch per stage.
        db.UniqueConstraint("user_id", "dedupe_key"),
        db.Index("ix_notifications_user_id_is_read", "user_id", "is_read"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = foreign_key("users.id")
    kind = db.Column(db.String(30), nullable=False)  # expiry, order, store, inventory, contact
    title = db.Column(db.String(160), nullable=False)
    message = db.Column(db.String(1500), nullable=False)
    link = db.Column(db.String(200))
    dedupe_key = db.Column(db.String(120))
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User")
