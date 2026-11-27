"""HTTP routes for storefront."""


import sqlite3

from flask import Blueprint, abort, jsonify, redirect, render_template, request, send_from_directory, session, url_for

from agriconnect.settings import PROJECT_ROOT, database_path
from agriconnect.features.accounts.repository import get_user_details
from agriconnect.features.storefront.catalog import catalog_products, read_catalog


bp = Blueprint("storefront", __name__)


@bp.route('/')
@bp.route('/home.html')
def home():
    force_home = (request.args.get('force') or '').lower() in {'1', 'true', 'yes'}
    user = get_user_details(session.get('username'))
    if user and not force_home and user['login_type'].lower() == 'farmer':
        return redirect(url_for('storefront.load_products'))

    try:
        products = list(catalog_products('products.json'))
    except (OSError, ValueError, TypeError):
        products = []
    return render_template('storefront/home.html', products=products, user=user)


@bp.route('/products.xlsx')
def products_xlsx():
    # Serve the products.xlsx file from project root so the client can fetch it
    root = PROJECT_ROOT
    return send_from_directory(root, 'products.xlsx')


@bp.route('/farmers2.html')
def load_products():
    try:
        products = catalog_products('farm_product.json')
    except Exception:
        products = []

    user = get_user_details(session.get('username')) if session.get('username') else None
    return render_template('storefront/farmers2.html', products=products, user=user)


@bp.route('/contact.html')
def contact():
    user = get_user_details(session.get('username')) if session.get('username') else None
    
    # Load dealers data from JSON file
    try:
        dealers = read_catalog('dealers.json')
    except Exception as e:
        print(f"Error loading dealers.json: {e}")
        dealers = {}
    
    return render_template('storefront/contact.html', user=user, dealers=dealers)


@bp.route('/30-min.html')
def fast_delivery():
    # Show products available for 30-minute delivery based on pincode match
    # Get source parameter to determine which JSON to use
    source = request.args.get('source', 'home')  # 'home' for products.json, 'farmers' for farm_product.json
    user = get_user_details(session.get('username')) if session.get('username') else None
    return render_template('storefront/30-min.html', user=user, source=source)


@bp.route('/api/products')
def api_products():
    # Return products from farm_product.json
    try:
        products = read_catalog('farm_product.json')
    except Exception as e:
        # If file missing or invalid, return empty list with error info
        return jsonify({"error": str(e), "products": []}), 500

    return jsonify(products)


@bp.route('/api/home-products')
def api_home_products():
    all_products = []
    seller_cache = {}
    try:
        for product in catalog_products('products.json'):
            enriched = dict(product)
            seller_username = enriched.get('seller_username')
            if seller_username:
                if seller_username not in seller_cache:
                    seller_cache[seller_username] = get_user_details(seller_username)
                seller_info = seller_cache[seller_username]
                if seller_info:
                    if not enriched.get('farmer'):
                        enriched['farmer'] = seller_info.get('name', seller_username)
                    enriched['pincode'] = seller_info.get('pincode', '')
                    if seller_info.get('address') and not enriched.get('location'):
                        enriched['location'] = seller_info['address']
            all_products.append(enriched)
    except Exception as e:
        print(f"Error loading products.json: {e}")

    return jsonify(all_products)


@bp.route('/api/products/<product_id>')
def api_product(product_id):
    try:
        products = read_catalog('farm_product.json')
    except Exception as e:
        return jsonify({"error": str(e)}), 500

    product = next((p for p in products if str(p.get('id')) == str(product_id)), None)
    if not product:
        return jsonify({"error": "Product not found"}), 404
    return jsonify(product)


@bp.route('/product/<product_id>')
def product_page(product_id):
    product = None
    for filename in ('products.json', 'farm_product.json'):
        try:
            products = catalog_products(filename)
            product = next((p for p in products if str(p.get('id')) == str(product_id)), None)
        except Exception:
            continue
        if product:
            break
    
    if not product:
        abort(404)
    
    user = get_user_details(session.get('username')) if session.get('username') else None
    username = session.get('username')
    
    # Get product ratings
    conn = sqlite3.connect(database_path())
    cur = conn.cursor()
    
    # Calculate average rating
    cur.execute('SELECT AVG(rating), COUNT(*) FROM product_ratings WHERE product_id = ?', (product_id,))
    rating_data = cur.fetchone()
    avg_rating = round(rating_data[0], 1) if rating_data and rating_data[0] else 0
    total_ratings = rating_data[1] if rating_data else 0
    
    # Get all ratings with user details
    cur.execute('''
        SELECT pr.rating, pr.comment, pr.created_at, pr.username
        FROM product_ratings pr
        WHERE pr.product_id = ?
        ORDER BY pr.created_at DESC
    ''', (product_id,))
    ratings = cur.fetchall()
    
    # Check if user has purchased this product (completed orders only)
    has_purchased = False
    user_rating = None
    if username:
        cur.execute('''
            SELECT COUNT(*) FROM order_items oi
            JOIN orders o ON oi.order_id = o.id
            WHERE o.username = ? AND oi.product_id = ? AND o.status = 'completed'
        ''', (username, product_id))
        has_purchased = cur.fetchone()[0] > 0
        
        # Get user's existing rating
        cur.execute('SELECT rating, comment FROM product_ratings WHERE product_id = ? AND username = ?', 
                   (product_id, username))
        user_rating_data = cur.fetchone()
        if user_rating_data:
            user_rating = {'rating': user_rating_data[0], 'comment': user_rating_data[1]}
    
    conn.close()
    
    return render_template('storefront/product.html', 
                         product=product, 
                         user=user,
                         avg_rating=avg_rating,
                         total_ratings=total_ratings,
                         ratings=ratings,
                         has_purchased=has_purchased,
                         user_rating=user_rating)


@bp.route('/api/submit-rating', methods=['POST'])
def submit_rating():
    """Submit product rating"""
    if not session.get('username'):
        return jsonify({'success': False, 'message': 'Please login first'}), 401
    
    try:
        data = request.get_json()
        product_id = data.get('product_id')
        rating = data.get('rating')
        comment = data.get('comment', '').strip()
        
        if not product_id or not rating:
            return jsonify({'success': False, 'message': 'Product ID and rating required'}), 400
        
        rating = int(rating)
        if rating < 1 or rating > 5:
            return jsonify({'success': False, 'message': 'Rating must be between 1 and 5'}), 400
        
        username = session.get('username')
        
        conn = sqlite3.connect(database_path())
        cur = conn.cursor()
        
        # Check if user has purchased this product
        cur.execute('''
            SELECT COUNT(*) FROM order_items oi
            JOIN orders o ON oi.order_id = o.id
            WHERE o.username = ? AND oi.product_id = ? AND o.status = 'completed'
        ''', (username, product_id))
        
        has_purchased = cur.fetchone()[0] > 0
        
        if not has_purchased:
            conn.close()
            return jsonify({'success': False, 'message': 'You can only rate products you have purchased'}), 403
        
        # Insert or update rating
        cur.execute('''
            INSERT INTO product_ratings (product_id, username, rating, comment)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(product_id, username) 
            DO UPDATE SET rating = ?, comment = ?, created_at = CURRENT_TIMESTAMP
        ''', (product_id, username, rating, comment, rating, comment))
        
        conn.commit()
        conn.close()
        
        return jsonify({'success': True, 'message': 'Rating submitted successfully'})
        
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500
