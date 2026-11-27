"""HTTP routes for community."""


import sqlite3
from pathlib import Path
from uuid import uuid4

from flask import Blueprint, current_app, jsonify, render_template, request, session
from werkzeug.exceptions import RequestEntityTooLarge

from agriconnect.clock import get_current_time
from agriconnect.settings import UPLOAD_FOLDER
from agriconnect.features.accounts.repository import get_user_details
from agriconnect.features.community.repository import (
    CONTENT_LIMIT, CROPS, REPLY_LIMIT, SEARCH_LIMIT, TITLE_LIMIT, TOPICS, feed_filters, feed_posts, field_text, post_fields,
)
from agriconnect.features.community.service import add_community_post
from iot.db import get_db


bp = Blueprint("community", __name__)


ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}


def community_error(message, status):
    return jsonify(success=False, message=message), status


def community_unavailable(error):
    current_app.logger.error("Community request failed: %s", type(error).__name__)
    return community_error("Community discussions are temporarily unavailable. Try again.", 503)


@bp.get('/community.html')
def community():
    user = get_user_details(session.get('username')) if session.get('username') else None
    return render_template('community/community.html', user=user, crops=CROPS, topics=TOPICS, title_limit=TITLE_LIMIT,
                           content_limit=CONTENT_LIMIT, reply_limit=REPLY_LIMIT, search_limit=SEARCH_LIMIT)


@bp.get('/api/community/posts')
def get_community_posts():
    try:
        filters = feed_filters(request.args)
        db = get_db()
        with db:
            db.execute("BEGIN")
            posts, more, correction = feed_posts(db, filters)
    except ValueError as error:
        return community_error(str(error), 400)
    except sqlite3.Error as error:
        return community_unavailable(error)
    return jsonify(success=True, posts=posts, has_more=more, search_correction=correction)


@bp.post('/api/community/posts')
def create_community_post():
    if not (username := session.get('username')):
        return community_error("Sign in to start a discussion.", 401)

    photo = None
    try:
        title, content, crop, topic = post_fields(request.form)
        upload = request.files.get('image')
        if upload and upload.filename:
            extension = Path(upload.filename).suffix.lower().lstrip('.')
            if extension not in ALLOWED_EXTENSIONS:
                return community_error("Choose a JPG, PNG, GIF or WebP photo.", 400)
            photo = Path(UPLOAD_FOLDER) / f"{uuid4().hex}.{extension}"
            upload.save(photo)
        db = get_db()
        with db:
            post_id = add_community_post(db, username, title, content, f"/static/uploads/{photo.name}" if photo else None,
                                         crop=crop, topic=topic)
    except RequestEntityTooLarge:
        return community_error("Choose a photo under 16 MB.", 413)
    except ValueError as error:
        return community_error(str(error), 400)
    except (OSError, sqlite3.Error) as error:
        if photo:
            try:
                photo.unlink(missing_ok=True)
            except OSError:
                current_app.logger.warning("Unable to clear an incomplete community photo.")
        return community_unavailable(error)
    return jsonify(success=True, message="Discussion posted.", post_id=post_id, crop=crop, topic=topic)


@bp.post('/api/community/posts/<int:post_id>/replies')
def add_community_reply(post_id):
    if not (username := session.get('username')):
        return community_error("Sign in to reply.", 401)
    if post_id > 2**63 - 1:
        return community_error("Discussion not found.", 404)

    try:
        data = request.get_json(silent=True)
        content = field_text(data if isinstance(data, dict) else {}, 'content', 'Reply', REPLY_LIMIT)
        created_at = ' '.join(get_current_time())
        db = get_db()
        with db:
            reply = db.execute("""
                INSERT INTO community_replies (post_id, username, content, created_at)
                SELECT id, ?, ?, ? FROM community_posts WHERE id = ?
            """, (username, content, created_at, post_id))
            if not reply.rowcount:
                return community_error("Discussion not found.", 404)
            author = db.execute("SELECT name FROM user_details WHERE username = ?", (username,)).fetchone()
    except ValueError as error:
        return community_error(str(error), 400)
    except sqlite3.Error as error:
        return community_unavailable(error)

    return jsonify(success=True, message="Reply posted.", reply={
        'id': reply.lastrowid, 'username': username, 'content': content,
        'created_at': created_at, 'author_name': (author and author['name']) or username,
    })


@bp.route('/api/community/posts/<int:post_id>', methods=['PATCH', 'DELETE'])
def change_community_post(post_id):
    if not (username := session.get('username')):
        return community_error("Sign in to manage your discussions.", 401)
    if post_id > 2**63 - 1:
        return community_error("Discussion not found.", 404)

    try:
        db = get_db()
        with db:
            db.execute("BEGIN IMMEDIATE")
            post = db.execute("SELECT username, image_path FROM community_posts WHERE id = ?", (post_id,)).fetchone()
            if post is None:
                return community_error("Discussion not found.", 404)
            if post['username'] != username:
                return community_error("Only the author can change this discussion.", 403)
            if request.method == 'PATCH':
                data = request.get_json(silent=True)
                fields = post_fields(data if isinstance(data, dict) else {})
                db.execute("UPDATE community_posts SET title = ?, content = ?, crop = ?, topic = ? WHERE id = ?",
                           (*fields, post_id))
                return jsonify(success=True, message="Discussion updated.")
            db.execute("DELETE FROM community_replies WHERE post_id = ?", (post_id,))
            db.execute("DELETE FROM community_posts WHERE id = ?", (post_id,))
    except ValueError as error:
        return community_error(str(error), 400)
    except sqlite3.Error as error:
        return community_unavailable(error)

    image = post['image_path'] or ''
    filename = Path(image).name
    if filename and image == f"/static/uploads/{filename}" and Path(filename).suffix.lower().lstrip('.') in ALLOWED_EXTENSIONS:
        try:
            (Path(UPLOAD_FOLDER) / filename).unlink(missing_ok=True)
        except OSError:
            current_app.logger.warning("Unable to clear a deleted community photo.")
    return jsonify(success=True, message="Discussion deleted.")
