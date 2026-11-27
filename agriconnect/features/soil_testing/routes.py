"""HTTP routes for soil testing."""


import sqlite3

from flask import Blueprint, jsonify, request, session

from agriconnect.settings import database_path
from agriconnect.features.accounts.repository import get_user_details
from agriconnect.features.admin.notifications import notify_admin_soil_test
from agriconnect.features.soil_testing.service import add_soil_booking


bp = Blueprint("soil_testing", __name__)


@bp.route('/api/update-soil-test-status', methods=['POST'])
def update_soil_test_status():
    """Update soil test booking status"""
    if not session.get('username') or session.get('username') not in ['admin', 'admin2']:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    data = request.get_json()
    booking_id = data.get('booking_id')
    status = data.get('status')
    
    if not booking_id or not status:
        return jsonify({'success': False, 'message': 'Invalid data'}), 400
    
    conn = sqlite3.connect(database_path())
    cur = conn.cursor()
    
    try:
        cur.execute('UPDATE soil_test_bookings SET status = ? WHERE id = ?', (status, booking_id))
        conn.commit()
        conn.close()
        
        return jsonify({
            'success': True,
            'message': f'Soil test booking status updated to {status}'
        })
    except Exception as e:
        conn.close()
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/api/book-soil-test', methods=['POST'])
def book_soil_test():
    """Book a soil test"""
    if not session.get('username'):
        return jsonify({'success': False, 'message': 'Please login first'}), 401
    
    try:
        data = request.get_json()
        farm_location = data.get('farm_location', '').strip()
        farm_size = data.get('farm_size')
        contact_number = data.get('contact_number', '').strip()
        preferred_date = data.get('preferred_date', '').strip()
        test_type = data.get('test_type', '').strip()
        
        if not all([farm_location, farm_size, contact_number, preferred_date, test_type]):
            return jsonify({'success': False, 'message': 'All fields are required'}), 400
        
        username = session.get('username')
        user = get_user_details(username)
        
        conn = sqlite3.connect(database_path())
        try:
            with conn:
                booking_id = add_soil_booking(conn, username, dict(
                    farm_location=farm_location, farm_size=farm_size, contact_number=contact_number,
                    preferred_date=preferred_date, test_type=test_type,
                ))
        finally:
            conn.close()
        
        # Notify admin2 about soil test booking
        notify_admin_soil_test(username, user.get('name', username), booking_id, test_type)
        
        return jsonify({
            'success': True,
            'message': 'Soil test booked successfully',
            'booking_id': booking_id
        })
        
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500
