"""Creates notification records. Callers commit."""
from sqlalchemy.exc import IntegrityError

from extensions import db
from models import Notification, User


def notify(user_id, kind, title, message, link=None, dedupe_key=None):
    """Queue a notification. Returns False if dedupe_key was already used."""
    note = Notification(user_id=user_id, kind=kind, title=title[:160], message=message[:1500],
                        link=link, dedupe_key=dedupe_key)
    if dedupe_key is None:
        db.session.add(note)
        return True

    exists = db.session.query(Notification.id).filter_by(
        user_id=user_id, dedupe_key=dedupe_key).first()
    if exists:
        return False
    try:
        with db.session.begin_nested():
            db.session.add(note)
    except IntegrityError:  # another request created it a moment ago
        return False
    return True


def notify_admins(kind, title, message, link=None):
    admins = User.query.filter_by(role="admin", status="active").all()
    for admin in admins:
        notify(admin.id, kind, title, message, link)
    return len(admins)


def unread_count(user):
    return Notification.query.filter_by(user_id=user.id, is_read=False).count()
