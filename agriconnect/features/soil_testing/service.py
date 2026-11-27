"""Store soil test bookings from the booking page and the site assistant."""

from datetime import datetime
import secrets

from agriconnect.clock import IST


def add_soil_booking(db, username, fields):
    booking_id = f"ST{secrets.randbelow(10**8):08d}"
    db.execute(
        """INSERT INTO soil_test_bookings
           (booking_id, username, farm_location, farm_size, contact_number, preferred_date,
            test_type, status, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)""",
        (booking_id, username, fields["farm_location"], fields["farm_size"], fields["contact_number"],
         fields["preferred_date"], fields["test_type"], datetime.now(IST).strftime("%d-%m-%Y %H:%M:%S")),
    )
    return booking_id
