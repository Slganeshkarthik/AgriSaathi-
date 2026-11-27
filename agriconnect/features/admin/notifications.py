"""In-memory admin notifications shared with registration and soil bookings."""


from flask import current_app

from agriconnect.clock import get_current_time


def admin_notifications():
    return current_app.extensions["admin_notifications"]


def notify_admin_new_farmer(username, name):
    """Notify second admin about new farmer registration"""
    date_str, time_str = get_current_time()
    notification = {
        'id': len(admin_notifications()) + 1,
        'type': 'new_farmer',
        'username': username,
        'name': name,
        'message': f'New farmer registered: {name} ({username})',
        'timestamp': f'{date_str} {time_str}',
        'read': False
    }
    admin_notifications().append(notification)
    return notification


def notify_admin_soil_test(username, name, booking_id, test_type):
    """Notify admin2 about soil test booking"""
    date_str, time_str = get_current_time()
    notification = {
        'id': len(admin_notifications()) + 1,
        'type': 'soil_test',
        'username': username,
        'name': name,
        'booking_id': booking_id,
        'test_type': test_type,
        'message': f'Soil test booked by {name}: {test_type} (ID: {booking_id})',
        'timestamp': f'{date_str} {time_str}',
        'read': False
    }
    admin_notifications().append(notification)
    return notification
