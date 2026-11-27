from contextlib import closing
from pathlib import Path
import sqlite3

from flask import current_app, g


def connect(path):
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def migrate(path):
    with closing(connect(path)) as db:
        db.execute("PRAGMA journal_mode = WAL")
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS iot_migrations (version TEXT PRIMARY KEY)")
            for migration in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
                if db.execute("SELECT 1 FROM iot_migrations WHERE version = ?",
                              (migration.name,)).fetchone():
                    continue
                statement = ""
                for line in migration.read_text(encoding="utf-8").splitlines(keepends=True):
                    statement += line
                    if sqlite3.complete_statement(statement):
                        db.execute(statement)
                        statement = ""
                if statement.strip():
                    raise ValueError(f"Incomplete SQL statement in {migration.name}")
                db.execute("INSERT INTO iot_migrations VALUES (?)", (migration.name,))


def get_db():
    if "iot_db" not in g:
        g.iot_db = connect(current_app.extensions["iot_db_path"]())
    return g.iot_db


def close_db(_error=None):
    db = g.pop("iot_db", None)
    if db is not None:
        db.close()
