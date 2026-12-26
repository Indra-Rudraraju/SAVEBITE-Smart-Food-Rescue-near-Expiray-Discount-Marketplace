"""Column helpers shared by the models."""
from datetime import datetime, timezone

from extensions import db


def utcnow():
    """Current UTC time without tzinfo, which is how timestamps are stored."""
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def foreign_key(target, ondelete="CASCADE", **kwargs):
    kwargs.setdefault("nullable", False)
    return db.Column(db.Integer, db.ForeignKey(target, ondelete=ondelete), **kwargs)


class TimestampMixin:
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
