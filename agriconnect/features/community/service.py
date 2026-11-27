"""Store community discussions from the forum and the site assistant."""

from datetime import datetime

from agriconnect.clock import IST
from .repository import infer_crop


def add_community_post(db, username, title, content, image_path=None, *, crop=None, topic="general"):
    return db.execute(
        """INSERT INTO community_posts (username, title, content, image_path, created_at, crop, topic)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (username, title, content, image_path, datetime.now(IST).strftime("%d-%m-%Y %H:%M:%S"),
         crop or infer_crop(title, content), topic),
    ).lastrowid
