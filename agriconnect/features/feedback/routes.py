"""HTTP routes for feedback."""


import sqlite3

from flask import Blueprint, jsonify, request

from agriconnect.clock import get_current_time
from agriconnect.settings import database_path


bp = Blueprint("feedback", __name__)


@bp.route('/api/feedback', methods=['POST'])
def submit_feedback():
    """Store customer feedback from home.html and farmers2.html"""
    try:
        data = request.json
        
        name = (data.get('name') or '').strip()
        email = (data.get('email') or '').strip()
        phone = (data.get('phone') or '').strip()
        rating = int(data.get('rating', 0))
        message = (data.get('message') or '').strip()
        page_source = (data.get('page_source') or 'unknown').strip()
        
        if not name or not email or rating < 1 or rating > 5:
            return jsonify({'success': False, 'message': 'Please provide name, email, and a valid rating (1-5)'}), 400
        
        # Get current IST time
        date_str, time_str = get_current_time()
        created_at = f"{date_str} {time_str}"
        
        conn = sqlite3.connect(database_path())
        cur = conn.cursor()
        
        cur.execute(
            '''INSERT INTO customer_feedback (name, email, phone, rating, message, page_source, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)''',
            (name, email, phone, rating, message, page_source, created_at)
        )
        
        conn.commit()
        feedback_id = cur.lastrowid
        conn.close()
        
        return jsonify({'success': True, 'message': 'Thank you for your feedback!', 'feedback_id': feedback_id})
        
    except Exception as e:
        print(f"Feedback error: {e}")
        return jsonify({'success': False, 'message': 'Could not save feedback'}), 500
