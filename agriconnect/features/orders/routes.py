"""HTTP routes for orders."""


import json
import os
import sqlite3

from flask import Blueprint, jsonify, render_template, request, session

from agriconnect.clock import get_current_time
from agriconnect.settings import PROJECT_ROOT, database_path
from agriconnect.features.accounts.repository import get_user_details


bp = Blueprint("orders", __name__)


@bp.route('/create-order', methods=['POST'])
def create_order():
    """Create order for COD payments"""
    try:
        if not session.get('username'):
            return jsonify({'success': False, 'message': 'Please login first'}), 401
        
        data = request.json
        payment_method = data.get('payment_method')
        amount = data.get('amount')
        cart_items = data.get('cart', [])
        
        username = session.get('username')
        user = get_user_details(username)
        
        if not user:
            return jsonify({'success': False, 'message': 'User not found'}), 404
        
        if not cart_items:
            return jsonify({'success': False, 'message': 'Cart items missing for this order'}), 400
        
        # Generate order number and OTP
        import random, string
        order_number = 'ORD' + ''.join(random.choices(string.digits, k=8))
        otp = ''.join(random.choices(string.digits, k=6))
        
        # Get current IST time
        date_str, time_str = get_current_time()
        created_at = f"{date_str} {time_str}"
        
        conn = sqlite3.connect(database_path())
        cur = conn.cursor()
        
        # Insert order with payment method, OTP and IST timestamp
        cur.execute(
            """INSERT INTO orders (order_number, username, name, address, pincode, phone, total_amount, status, payment_method, otp, created_at) 
               VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)""",
            (order_number, username, user.get('name', ''), user.get('address', ''), 
             user.get('pincode', ''), user.get('phone', ''), amount, payment_method, otp, created_at)
        )
        order_id = cur.lastrowid
        
        # Load products.json for farmer lookup
        farmer_products = {}
        try:
            data_path = os.path.join(PROJECT_ROOT, 'products.json')
            with open(data_path, 'r', encoding='utf-8') as f:
                json_data = json.load(f)
                products_list = json_data.get('products', []) if isinstance(json_data, dict) else json_data
                for p in products_list:
                    if p.get('seller_type') == 'farmer':
                        farmer_products[p['id']] = p['seller_username']
        except Exception as e:
            print(f"Error loading products.json for notifications: {e}")
        
        # Optimize: Batch insert order items and notifications
        order_items_to_insert = []
        notifications_to_insert = []
        
        for item in cart_items:
            product_id = item.get('id')
            product_name = item.get('name')
            quantity = int(item.get('qty', 1))
            price = float(item.get('price', 0))

            order_items_to_insert.append((
                order_id,
                product_id,
                product_name,
                quantity,
                price
            ))
            
            # Check if this is a farmer product from JSON
            farmer_username = farmer_products.get(product_id)
            if farmer_username:
                notifications_to_insert.append((
                    farmer_username, order_id, product_id, product_name, quantity, 
                    username, user.get('name', ''), 'pending', created_at, price
                ))
        
        if order_items_to_insert:
            cur.executemany(
                """INSERT INTO order_items (order_id, product_id, product_name, quantity, price)
                   VALUES (?, ?, ?, ?, ?)""",
                order_items_to_insert
            )
        
        if notifications_to_insert:
            cur.executemany(
                """INSERT INTO farmer_order_notifications 
                   (farmer_username, order_id, product_id, product_name, quantity, 
                    customer_username, customer_name, status, created_at, price)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                notifications_to_insert
            )
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'success': True,
            'order_id': order_id,
            'order_number': order_number,
            'otp': otp
        })
        
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/verify-payment', methods=['POST'])
def verify_payment():
    """Dummy payment verification - always succeeds for simulation"""
    data = request.json

    try:
        # Simulate payment verification (always successful in dummy mode)
        # Save payment details to database if needed
        if session.get('username'):
            username = session.get('username')
            user = get_user_details(username)
            amount = data.get('amount')
            cart_items = data.get('cart', [])
            
            if not cart_items:
                return jsonify({'success': False, 'error': 'Cart items missing for this order'}), 400
            
            # Generate order number, payment ID and OTP
            import random, string
            order_number = 'ORD' + ''.join(random.choices(string.digits, k=8))
            payment_id = data.get('razorpay_payment_id', 'DUMMY_' + ''.join(random.choices(string.digits, k=10)))
            otp = ''.join(random.choices(string.digits, k=6))
            
            # Get current IST time
            date_str, time_str = get_current_time()
            created_at = f"{date_str} {time_str}"
            
            conn = sqlite3.connect(database_path())
            cur = conn.cursor()
            
            # Insert order with payment details, OTP and IST timestamp
            cur.execute(
                """INSERT INTO orders (order_number, username, name, address, pincode, phone, total_amount, status, payment_method, payment_id, otp, created_at) 
                   VALUES (?, ?, ?, ?, ?, ?, ?, 'paid', 'Online', ?, ?, ?)""",
                (order_number, username, user.get('name', ''), user.get('address', ''), 
                 user.get('pincode', ''), user.get('phone', ''), amount, payment_id, otp, created_at)
            )
            order_id = cur.lastrowid
            
            # Load products.json for farmer lookup
            farmer_products = {}
            try:
                data_path = os.path.join(PROJECT_ROOT, 'products.json')
                with open(data_path, 'r', encoding='utf-8') as f:
                    json_data = json.load(f)
                    products_list = json_data.get('products', []) if isinstance(json_data, dict) else json_data
                    for p in products_list:
                        if p.get('seller_type') == 'farmer':
                            farmer_products[p['id']] = p['seller_username']
            except Exception as e:
                print(f"Error loading products.json for notifications: {e}")
            
            # Optimize: Batch insert order items and notifications
            order_items_to_insert = []
            notifications_to_insert = []
            
            for item in cart_items:
                product_id = item.get('id')
                product_name = item.get('name')
                quantity = int(item.get('qty', 1))
                price = float(item.get('price', 0))
                
                order_items_to_insert.append((
                    order_id,
                    product_id,
                    product_name,
                    quantity,
                    price
                ))
                
                # Check if this is a farmer product from JSON
                farmer_username = farmer_products.get(product_id)
                if farmer_username:
                    notifications_to_insert.append((
                        farmer_username, order_id, product_id, product_name, quantity, 
                        username, user.get('name', ''), 'paid', created_at, price
                    ))
            
            if order_items_to_insert:
                cur.executemany(
                    """INSERT INTO order_items (order_id, product_id, product_name, quantity, price)
                       VALUES (?, ?, ?, ?, ?)""",
                    order_items_to_insert
                )
            
            if notifications_to_insert:
                cur.executemany(
                    """INSERT INTO farmer_order_notifications 
                       (farmer_username, order_id, product_id, product_name, quantity, 
                        customer_username, customer_name, status, created_at, price)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    notifications_to_insert
                )
            
            conn.commit()
            conn.close()

        return jsonify({"success": True, "otp": otp, "order_number": order_number})

    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@bp.route('/api/place-order', methods=['POST'])
def place_order():
    try:
        if not session.get('username'):
            return jsonify({'success': False, 'message': 'Please login first'}), 401
        
        data = request.get_json()
        cart_items = data.get('cart', [])
        
        if not cart_items:
            return jsonify({'success': False, 'message': 'Cart is empty'}), 400
        
        username = session.get('username')
        user = get_user_details(username)
        
        if not user or not user.get('name') or not user.get('address') or not user.get('phone') or not user.get('pincode'):
            return jsonify({'success': False, 'message': 'Please complete your delivery details'}), 400
        
        # Calculate total
        total = sum((float(item.get('price', 0)) * int(item.get('qty', 1))) for item in cart_items)
        
        # Generate order number
        import random, string
        order_number = 'ORD' + ''.join(random.choices(string.digits, k=8))
        
        conn = sqlite3.connect(database_path())
        cur = conn.cursor()
        
        # Insert order
        cur.execute(
            """INSERT INTO orders (order_number, username, name, address, pincode, phone, total_amount, status) 
               VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')""",
            (order_number, username, user['name'], user['address'], user['pincode'], user['phone'], total)
        )
        order_id = cur.lastrowid
        
        # Insert order items and notify farmers
        date_str, time_str = get_current_time()
        created_at = f"{date_str} {time_str}"
        
        # Load products.json for farmer lookup
        farmer_products = {}
        try:
            data_path = os.path.join(PROJECT_ROOT, 'products.json')
            with open(data_path, 'r', encoding='utf-8') as f:
                json_data = json.load(f)
                products_list = json_data.get('products', []) if isinstance(json_data, dict) else json_data
                for p in products_list:
                    if p.get('seller_type') == 'farmer':
                        farmer_products[p['id']] = p['seller_username']
        except Exception as e:
            print(f"Error loading products.json for notifications: {e}")
        
        # Optimize: Batch insert order items and notifications
        order_items_to_insert = []
        notifications_to_insert = []
        
        for item in cart_items:
            product_id = item.get('id')
            product_name = item.get('name')
            quantity = item.get('qty', 1)
            price = item.get('price')
            
            order_items_to_insert.append((order_id, product_id, product_name, quantity, price))
            
            # Check if this is a farmer product from JSON
            farmer_username = farmer_products.get(product_id)
            if farmer_username:
                notifications_to_insert.append((
                    farmer_username, order_id, product_id, product_name, quantity, 
                    username, user['name'], 'pending', created_at, price
                ))
        
        # Batch insert order items
        if order_items_to_insert:
            cur.executemany(
                """INSERT INTO order_items (order_id, product_id, product_name, quantity, price)
                   VALUES (?, ?, ?, ?, ?)""",
                order_items_to_insert
            )
            
        # Batch insert notifications
        if notifications_to_insert:
            cur.executemany(
                """INSERT INTO farmer_order_notifications 
                   (farmer_username, order_id, product_id, product_name, quantity, 
                    customer_username, customer_name, status, created_at, price)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                notifications_to_insert
            )
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'success': True,
            'message': 'Order placed successfully!',
            'order_number': order_number
        })
        
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/api/download-invoice/<int:order_id>', methods=['GET'])
def download_invoice(order_id):
    """Generate and download invoice for an order"""
    if not session.get('username'):
        return jsonify({'success': False, 'message': 'Please login first'}), 401
    
    username = session.get('username')
    is_admin = username in ['admin', 'admin2']
    
    conn = sqlite3.connect(database_path())
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    
    # Get order details
    if is_admin:
        cur.execute('''
            SELECT id, order_number, username, name, address, pincode, phone, 
                   total_amount, status, created_at 
            FROM orders 
            WHERE id = ?
        ''', (order_id,))
    else:
        cur.execute('''
            SELECT id, order_number, username, name, address, pincode, phone, 
                   total_amount, status, created_at 
            FROM orders 
            WHERE id = ? AND username = ?
        ''', (order_id, username))
    
    order = cur.fetchone()
    
    if not order:
        conn.close()
        return jsonify({'success': False, 'message': 'Order not found'}), 404
    
    # Get order items
    cur.execute('''
        SELECT product_name, quantity, price 
        FROM order_items 
        WHERE order_id = ?
    ''', (order_id,))
    
    items = cur.fetchall()
    conn.close()
    
    # Render invoice template
    return render_template('orders/invoice.html',
                         order_number=order['order_number'],
                         created_at=order['created_at'],
                         status=order['status'],
                         name=order['name'],
                         phone=order['phone'],
                         username=order['username'],
                         address=order['address'],
                         pincode=order['pincode'],
                         items=items,
                         total_amount=order['total_amount'])
