"""Store receipts for confirmed actions performed by the site assistant."""

from agriconnect.features.community.service import add_community_post as add_community_post
from agriconnect.features.soil_testing.service import add_soil_booking as add_soil_booking


def create_agent_receipt_table(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS site_agent_receipts (
            nonce TEXT PRIMARY KEY,
            owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires_at INTEGER NOT NULL,
            result TEXT NOT NULL
        )
    """)
