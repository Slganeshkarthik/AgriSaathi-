"""HTTP routes for accounts."""


import sqlite3

from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for

from agriconnect.settings import database_path
from agriconnect.features.accounts.navigation import LOGIN_DESTINATIONS, login_view
from agriconnect.features.accounts.repository import get_user_details
from agriconnect.features.admin.notifications import notify_admin_new_farmer


bp = Blueprint("accounts", __name__)


@bp.route('/login.html')
def login():
    return render_login(request.args)


def render_login(parameters, **context):
    destination = parameters.get('next')
    return render_template('accounts/login.html', return_to=destination if destination in LOGIN_DESTINATIONS else None,
                           return_view=login_view(destination, parameters), **context)


@bp.route('/signup.html')
def signup():
    return render_template('accounts/signup.html')


@bp.route('/signup', methods=['POST'])
def signup_post():
    try:
        name = (request.form.get('name') or '').strip()
        username = (request.form.get('username') or '').strip()
        password = (request.form.get('password') or '').strip()
        address = (request.form.get('address') or '').strip()
        phone = (request.form.get('phone') or '').strip()
        pincode = (request.form.get('pincode') or '').strip()
        login_type = (request.form.get('login_type') or '').strip()

        if not username or not password:
            return render_template('accounts/signup.html', form_error='Enter a username and password.'), 400

        conn = sqlite3.connect(database_path())
        cur = conn.cursor()

        # Check duplicate username
        cur.execute("SELECT * FROM users WHERE username=?", (username,))
        exists = cur.fetchone()

        if exists:
            conn.close()
            return render_template('accounts/signup.html', form_error='That username is taken. Choose another one.',
                                   entered_values=dict(name=name, username=username, address=address,
                                                       pincode=pincode, phone=phone, login_type=login_type))

        # Insert into users table (only username, password - no login_type column)
        cur.execute("INSERT INTO users (username, password) VALUES (?, ?)", (username, password))

        # Insert user details with pincode and phone
        cur.execute(
            "INSERT INTO user_details (username, name, address, pincode, phone, login_type) VALUES (?, ?, ?, ?, ?, ?)",
            (username, name, address, pincode, phone, login_type)
        )

        conn.commit()
        conn.close()

        # Auto login after signup
        session.pop('is_admin', None)
        session['username'] = username
        session['login_type'] = login_type
        
        # Redirect based on user type
        if login_type.lower() == 'farmer':
            # Notify admin about new farmer registration
            notify_admin_new_farmer(username, name)
            return redirect(url_for('storefront.load_products'))
        else:
            return redirect(url_for('storefront.home'))

    except Exception as e:
        return f"Signup error: {str(e)}", 500


@bp.route('/login', methods=['POST'])
def login_post():
    try:
        username = (request.form.get('username') or '').strip()
        password = (request.form.get('password') or '').strip()

        if not username or not password:
            return render_login(request.form, form_error='Enter a username and password.', entered_username=username), 400

        # Hardcoded admin login
        if username == 'admin' and password == 'admin123':
            session['username'] = 'admin'
            session['is_admin'] = True
            session['login_type'] = 'admin'
            return redirect(url_for('admin.admin_panel'))
        
        # Hardcoded second admin login
        if username == 'admin2' and password == 'admin123':
            session['username'] = 'admin2'
            session['is_admin'] = True
            session['login_type'] = 'admin'
            return redirect(url_for('admin.admin_panel'))

        conn = sqlite3.connect(database_path())
        cur = conn.cursor()

        # Check credentials (users table only has username and password)
        cur.execute("SELECT * FROM users WHERE username=? AND password=?", (username, password))
        user = cur.fetchone()
        
        if not user:
            conn.close()
            return render_login(request.form, form_error='Invalid username or password.', entered_username=username), 401
        
        # Get user type from user_details
        cur.execute("SELECT login_type FROM user_details WHERE username=?", (username,))
        user_type_row = cur.fetchone()
        user_type = (user_type_row[0] if user_type_row else None) or 'customer'
        conn.close()

        # Save login session
        session['username'] = username
        session['is_admin'] = False
        session['login_type'] = user_type

        next_page = request.form.get('next')
        destination = LOGIN_DESTINATIONS.get(next_page)
        if destination:
            return redirect(url_for(destination, **login_view(next_page, request.form)))
        
        # Check if user was trying to checkout
        if session.get('checkout_redirect'):
            session.pop('checkout_redirect')
            return redirect(url_for('checkout.checkout'))
        
        # Redirect based on user type
        if user_type.lower() == 'farmer':
            return redirect(url_for('storefront.load_products'))
        else:
            return redirect(url_for('storefront.home'))

    except Exception as e:
        return f"Login error: {str(e)}", 500


@bp.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('storefront.home'))


@bp.route('/profile.html')
def profile():
    # Show user profile with order history
    if not session.get('username'):
        return redirect(url_for('accounts.login'))
    
    username = session.get('username')
    user = get_user_details(username)
    
    if not user:
        return redirect(url_for('accounts.login'))
    
    conn = sqlite3.connect(database_path())
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    
    # Get soil test bookings if user is a farmer
    soil_tests = []
    if user.get('login_type', '').lower() == 'farmer':
        cur.execute('''
            SELECT id, booking_id, farm_location, farm_size, contact_number, 
                   preferred_date, test_type, status, created_at
            FROM soil_test_bookings
            WHERE username = ?
            ORDER BY id DESC
        ''', (username,))
        
        soil_tests = [dict(booking) for booking in cur]
    
    # Get all orders for the user
    cur.execute('''
        SELECT id, order_number, username, name, address, pincode, phone, 
               total_amount, status, created_at, payment_method, otp,
               (SELECT COUNT(*) FROM order_items WHERE order_id = orders.id) AS item_count
        FROM orders
        WHERE username = ?
        ORDER BY id DESC
    ''', (username,))
    
    orders = []
    total_spent = 0
    pending_count = 0
    completed_count = 0
    
    for order in cur:
        orders.append(dict(order))
        total_spent += order['total_amount'] or 0

        if order['status'] == 'pending':
            pending_count += 1
        elif order['status'] == 'completed':
            completed_count += 1
    
    # Get member since date (first order date or account creation)
    cur.execute('SELECT MIN(created_at) FROM orders WHERE username = ?', (username,))
    first_order = cur.fetchone()
    member_since = first_order[0] if first_order and first_order[0] else 'Recent'
    
    conn.close()
    
    return render_template('accounts/profile.html', 
                         user=user, 
                         orders=orders,
                         total_orders=len(orders),
                         pending_orders=pending_count,
                         completed_orders=completed_count,
                         total_spent=total_spent,
                         member_since=member_since,
                         soil_tests=soil_tests)


@bp.route('/api/update-user-details', methods=['POST'])
def update_user_details():
    if not session.get('username'):
        return jsonify({'success': False, 'message': 'Please login first'}), 401
    
    try:
        data = request.get_json()
        name = data.get('name', '').strip()
        address = data.get('address', '').strip()
        pincode = data.get('pincode', '').strip()
        phone = data.get('phone', '').strip()
        
        if not name or not address or not pincode or not phone:
            return jsonify({'success': False, 'message': 'All fields are required'}), 400
        
        # Validate pincode (6 digits)
        if not pincode.isdigit() or len(pincode) != 6:
            return jsonify({'success': False, 'message': 'Pincode must be 6 digits'}), 400
        
        # Validate phone (10 digits)
        if not phone.isdigit() or len(phone) != 10:
            return jsonify({'success': False, 'message': 'Phone number must be 10 digits'}), 400
        
        username = session.get('username')
        conn = sqlite3.connect(database_path())
        cur = conn.cursor()
        
        # Update user details
        cur.execute(
            """UPDATE user_details 
               SET name = ?, address = ?, pincode = ?, phone = ? 
               WHERE username = ?""",
            (name, address, pincode, phone, username)
        )
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'success': True,
            'message': 'Details updated successfully'
        })
        
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/api/me', methods=['GET'])
def api_me():
    """Get current user info"""
    if not session.get('username'):
        return jsonify({'success': False}), 401
    
    user = get_user_details(session.get('username'))
    if user:
        return jsonify({
            'success': True,
            'user': {
                'username': user.get('username'),
                'name': user.get('name'),
                'address': user.get('address'),
                'pincode': user.get('pincode'),
                'phone': user.get('phone'),
                'login_type': user.get('login_type')
            }
        })
    return jsonify({'success': False}), 401


@bp.route('/api/login', methods=['POST'])
def api_login():
    """API endpoint for login"""
    data = request.get_json()
    username = data.get('username')
    password = data.get('password')
    
    if not username or not password:
        return jsonify({'success': False, 'message': 'Username and password required'}), 400
    
    conn = sqlite3.connect(database_path())
    cursor = conn.cursor()
    cursor.execute('SELECT password FROM users WHERE username = ?', (username,))
    result = cursor.fetchone()
    conn.close()
    
    if result and result[0] == password:
        session.pop('is_admin', None)
        session['username'] = username
        user = get_user_details(username)
        return jsonify({
            'success': True,
            'user': {
                'username': user.get('username'),
                'name': user.get('name'),
                'address': user.get('address'),
                'pincode': user.get('pincode'),
                'phone': user.get('phone'),
                'login_type': user.get('login_type')
            }
        })
    
    return jsonify({'success': False, 'message': 'Invalid credentials'}), 401


@bp.route('/api/signup', methods=['POST'])
def api_signup():
    """API endpoint for signup"""
    data = request.get_json()
    username = data.get('username')
    password = data.get('password')
    
    if not username or not password:
        return jsonify({'success': False, 'message': 'Username and password required'}), 400
    
    conn = sqlite3.connect(database_path())
    cursor = conn.cursor()
    
    try:
        cursor.execute('INSERT INTO users (username, password) VALUES (?, ?)', (username, password))
        cursor.execute('INSERT INTO user_details (username) VALUES (?)', (username,))
        conn.commit()
        
        session.pop('is_admin', None)
        session['username'] = username
        user = get_user_details(username)
        
        return jsonify({
            'success': True,
            'user': {
                'username': user.get('username'),
                'name': user.get('name'),
                'address': user.get('address'),
                'pincode': user.get('pincode'),
                'phone': user.get('phone')
            }
        })
    except sqlite3.IntegrityError:
        return jsonify({'success': False, 'message': 'Username already exists'}), 400
    finally:
        conn.close()


@bp.route('/api/logout', methods=['POST'])
def api_logout():
    """API endpoint for logout"""
    session.pop('username', None)
    return jsonify({'success': True})


@bp.route('/api/profile', methods=['GET'])
def api_profile():
    """Get user profile with order history"""
    if not session.get('username'):
        return jsonify({'success': False}), 401
    
    username = session.get('username')
    
    conn = sqlite3.connect(database_path())
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    
    # Get all orders for the user
    cur.execute('''
        SELECT id, order_number, username, name, address, pincode, phone, 
               total_amount, status, created_at,
               (SELECT COUNT(*) FROM order_items WHERE order_id = orders.id) AS item_count
        FROM orders 
        WHERE username = ?
        ORDER BY created_at DESC
    ''', (username,))
    
    orders = []
    total_spent = 0
    pending_count = 0
    completed_count = 0
    
    for order in cur:
        orders.append(dict(order))
        total_spent += order['total_amount']
        if order['status'] == 'pending':
            pending_count += 1
        elif order['status'] == 'completed':
            completed_count += 1
    
    conn.close()
    
    return jsonify({
        'success': True,
        'orders': orders,
        'total_orders': len(orders),
        'pending_orders': pending_count,
        'completed_orders': completed_count,
        'total_spent': total_spent
    })
