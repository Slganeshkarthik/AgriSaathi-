"""Account lookups shared by the server-rendered pages."""


import sqlite3

from agriconnect.settings import database_path


def get_user_details(username: str):
    """Fetch user details by username from user_details table."""
    if not username:
        return None
    conn = sqlite3.connect(database_path())
    cur = conn.cursor()
    cur.execute('SELECT name, address, pincode, phone, username, login_type FROM user_details WHERE username = ?', (username,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return None
    return {
        'name': row[0],
        'address': row[1],
        'pincode':row[2],
        'phone': row[3],
        'username': row[4],
        'login_type': row[5] or 'customer',
    }
