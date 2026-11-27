"""Persist the floating assistant's recent conversation for its current visitor."""

import json
import secrets
from time import time

from flask import session

from iot.db import get_db


MAX_TURNS = 20
MAX_MESSAGE = 2000
LIFETIME = 30 * 24 * 60 * 60


def create_conversation_table(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS site_guide_conversations (
            owner TEXT PRIMARY KEY,
            account_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            generation TEXT NOT NULL,
            turns TEXT NOT NULL,
            expires_at INTEGER NOT NULL
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS site_guide_conversation_expiry ON site_guide_conversations (expires_at)")


def conversation_owner(account):
    if account is not None:
        return f"account:{account['id']}", account["id"]
    if "site_guide_visitor" not in session:
        session["site_guide_visitor"] = secrets.token_urlsafe(24)
    return f"visitor:{session['site_guide_visitor']}", None


def read_conversation(owner):
    row = get_db().execute("""
        SELECT generation, turns FROM site_guide_conversations WHERE owner = ? AND expires_at > ?
    """, (owner, int(time()))).fetchone()
    return (row["generation"], json.loads(row["turns"])) if row else ("", [])


def write_conversation(db, owner, account_id, generation, turns):
    now = int(time())
    db.execute("DELETE FROM site_guide_conversations WHERE expires_at <= ?", (now,))
    db.execute("""
        INSERT INTO site_guide_conversations (owner, account_id, generation, turns, expires_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(owner) DO UPDATE SET
            generation = excluded.generation, turns = excluded.turns, expires_at = excluded.expires_at
    """, (owner, account_id, generation, json.dumps(turns), now + LIFETIME))


def append_turn(owner, account_id, generation, turn):
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        current, turns = read_conversation(owner)
        if current != generation:
            return False
        write_conversation(db, owner, account_id, generation, [*turns[-(MAX_TURNS - 1):], turn])
    return True


def reset_conversation(owner, account_id):
    db = get_db()
    with db:
        write_conversation(db, owner, account_id, secrets.token_urlsafe(16), [])


def transcript(turns):
    return [item for turn in turns for item in (
        {"role": "user", "content": turn["message"]},
        {"role": "assistant", "content": turn["response"]},
    )]


def model_history(history):
    recent = []
    remaining = 7200
    for item in reversed(history):
        if not remaining:
            break
        content = item["content"][:min(MAX_MESSAGE, remaining)]
        if not content:
            continue
        recent.append({"role": item["role"], "content": content})
        remaining -= len(content)
    return recent[::-1]
