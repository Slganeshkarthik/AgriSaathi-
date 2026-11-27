"""HTTP routes for admin."""


import json
import os
import sqlite3

from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for

from agriconnect.settings import PROJECT_ROOT, database_path
from agriconnect.features.accounts.repository import get_user_details
from agriconnect.features.admin.notifications import admin_notifications


bp = Blueprint("admin", __name__)


@bp.route('/admin')
@bp.route('/admin.html')
def admin_panel():
    # Check if user is logged in as admin
    if not session.get('username'):
        return redirect(url_for('accounts.login'))
    
    # Check if user is admin or admin2
    if session.get('username') not in ['admin', 'admin2']:
        return redirect(url_for('storefront.home'))
    
    # Admin doesn't have user details in database
    if session.get('username') in ['admin', 'admin2']:
        user = {'username': session.get('username'), 'name': 'Administrator', 'address': None, 'phone': None, 'pincode': None}
    else:
        user = get_user_details(session.get('username'))
        if not user:
            return redirect(url_for('accounts.login'))
    
    # Get all orders grouped by pincode
    conn = sqlite3.connect(database_path())
    cur = conn.cursor()
    cur.execute('''
        SELECT id, order_number, username, name, address, pincode, phone, 
               total_amount, status, created_at, payment_method, otp
        FROM orders
        ORDER BY id DESC
    ''')
    orders = cur.fetchall()
    
    # Group orders by pincode
    orders_by_pincode = {}
    for order in orders:
        pincode = order[5] or 'No Pincode'
        if pincode not in orders_by_pincode:
            orders_by_pincode[pincode] = []
        orders_by_pincode[pincode].append({
            'id': order[0],
            'order_number': order[1],
            'username': order[2],
            'name': order[3],
            'address': order[4],
            'pincode': order[5],
            'phone': order[6],
            'total_amount': order[7],
            'status': order[8],
            'created_at': order[9],
            'payment_method': order[10],
            'otp': order[11]
        })
    
    # Count pending orders and total orders
    pending_count = sum(1 for order in orders if order[8] == 'pending')
    total_orders = len(orders)
    
    # Get notifications for admin2
    notifications = []
    soil_test_bookings = []
    if session.get('username') == 'admin2':
        # Show the freshest alerts first so new soil test requests are visible
        notifications = sorted(admin_notifications(), key=lambda n: n.get('id', 0), reverse=True)
        
        # Get all soil test bookings
        cur.execute('''
            SELECT st.id, st.booking_id, st.username, st.farm_location, st.farm_size, 
                   st.contact_number, st.preferred_date, st.test_type, st.status, st.created_at,
                   ud.name
            FROM soil_test_bookings st
            LEFT JOIN user_details ud ON st.username = ud.username
            ORDER BY st.id DESC
        ''')
        
        bookings_data = cur.fetchall()
        for booking in bookings_data:
            soil_test_bookings.append({
                'id': booking[0],
                'booking_id': booking[1],
                'username': booking[2],
                'farm_location': booking[3],
                'farm_size': booking[4],
                'contact_number': booking[5],
                'preferred_date': booking[6],
                'test_type': booking[7],
                'status': booking[8],
                'created_at': booking[9],
                'farmer_name': booking[10] or booking[2]
            })
    
    conn.close()
    
    # Load dealers data from JSON file
    try:
        data_path = os.path.join(PROJECT_ROOT, 'dealers.json')
        with open(data_path, 'r', encoding='utf-8') as f:
            dealers_data = json.load(f)
    except Exception as e:
        print(f"Error loading dealers.json: {e}")
        dealers_data = {}
    
    return render_template('admin/admin.html', 
                         orders_by_pincode=orders_by_pincode, 
                         order_statuses=sorted({order[8] for order in orders if order[8]}),
                         pending_count=pending_count,
                         total_orders=total_orders,
                         user=user,
                         notifications=notifications,
                         soil_test_bookings=soil_test_bookings,
                         dealers_data=dealers_data)


@bp.route('/api/update-order-status', methods=['POST'])
def update_order_status():
    if not session.get('username'):
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    data = request.get_json()
    order_id = data.get('order_id')
    status = data.get('status')
    
    if not order_id or not status:
        return jsonify({'success': False, 'message': 'Invalid data'}), 400
    
    conn = sqlite3.connect(database_path())
    cur = conn.cursor()
    
    try:
        # Check payment method before updating
        cur.execute('SELECT payment_method FROM orders WHERE id = ?', (order_id,))
        result = cur.fetchone()
        payment_method = result[0] if result else None
        
        cur.execute('UPDATE orders SET status = ? WHERE id = ?', (status, order_id))
        
        # If order is completed, reduce stock for farmer products
        if status == 'completed':
            # Get all order items
            cur.execute(
                'SELECT product_id, quantity FROM order_items WHERE order_id = ?',
                (order_id,)
            )
            order_items = cur.fetchall()
            
            # Update stock in products.json
            try:
                json_path = os.path.join(PROJECT_ROOT, 'products.json')
                with open(json_path, 'r', encoding='utf-8') as f:
                    json_data = json.load(f)
                
                products_list = json_data.get('products', []) if isinstance(json_data, dict) else json_data
                
                for product_id, quantity in order_items:
                    # Find and update the product stock
                    for p in products_list:
                        if p.get('id') == product_id and p.get('seller_type') == 'farmer':
                            if p.get('stock', 0) >= quantity:
                                p['stock'] -= quantity
                            break
                
                # Write back to file
                with open(json_path, 'w', encoding='utf-8') as f:
                    json.dump(json_data, f, indent=2)
                    
            except Exception as e:
                print(f"Error updating stock in products.json: {e}")
            
            # Update farmer notifications status
            cur.execute(
                'UPDATE farmer_order_notifications SET status = ? WHERE order_id = ?',
                (status, order_id)
            )

            # Remove notifications after completion so they no longer appear for the farmer
            cur.execute(
                'DELETE FROM farmer_order_notifications WHERE order_id = ?',
                (order_id,)
            )
        
        # If order is cancelled, update farmer notifications
        if status == 'cancelled':
            cur.execute(
                'UPDATE farmer_order_notifications SET status = ? WHERE order_id = ?',
                (status, order_id)
            )
        
        conn.commit()
        conn.close()
        
        response = {
            'success': True,
            'message': f'Order status updated to {status}'
        }
        
        # Add refund message for cancelled prepaid orders
        if status == 'cancelled' and payment_method == 'Online':
            response['refund_message'] = '💰 Refund will be processed within 2 business days.'
        
        return jsonify(response)
    except Exception as e:
        conn.close()
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/api/admin/orders', methods=['GET'])
def api_admin_orders():
    """Get all orders for admin"""
    if not session.get('username') or session.get('username') != 'admin':
        return jsonify({'success': False}), 403
    
    conn = sqlite3.connect(database_path())
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    
    cur.execute('''
        SELECT id, order_number, username, name, address, pincode, phone, 
               total_amount, status, created_at 
        FROM orders 
        ORDER BY created_at DESC
    ''')
    
    orders = []
    for order in cur.fetchall():
        orders.append({
            'id': order['id'],
            'order_number': order['order_number'],
            'username': order['username'],
            'name': order['name'],
            'address': order['address'],
            'pincode': order['pincode'],
            'phone': order['phone'],
            'total_amount': order['total_amount'],
            'status': order['status'],
            'created_at': order['created_at']
        })
    
    conn.close()
    
    return jsonify({
        'success': True,
        'orders': orders
    })


@bp.route('/api/get-order-items/<int:order_id>', methods=['GET'])
def get_order_items(order_id):
    """Get items for a specific order (Admin only)"""
    if not session.get('username') or session.get('username') not in ['admin', 'admin2']:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    conn = sqlite3.connect(database_path())
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    
    try:
        cur.execute('''
            SELECT product_name, quantity, price 
            FROM order_items 
            WHERE order_id = ?
        ''', (order_id,))
        
        items = []
        for row in cur.fetchall():
            items.append({
                'product_name': row['product_name'],
                'quantity': row['quantity'],
                'price': row['price']
            })
            
        return jsonify({'success': True, 'items': items})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        conn.close()


@bp.route('/api/admin/notifications', methods=['GET'])
def get_admin_notifications():
    """Get admin notifications"""
    if not session.get('username') or session.get('username') != 'admin2':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    return jsonify({
        'success': True,
        'notifications': admin_notifications(),
        'count': len(admin_notifications())
    })
