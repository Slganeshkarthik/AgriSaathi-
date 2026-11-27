"""HTTP routes for seller."""


import json
import os
import sqlite3

from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for

from agriconnect.settings import PROJECT_ROOT, database_path
from agriconnect.features.accounts.repository import get_user_details
from agriconnect.features.storefront.catalog import catalog_products


bp = Blueprint("seller", __name__)


@bp.route('/farmer_products.html')
def farmer_products():
    # Check if user is logged in as farmer
    if not session.get('username'):
        return redirect(url_for('accounts.login'))
    
    user = get_user_details(session.get('username'))
    if not user or user.get('login_type', '').lower() != 'farmer':
        return redirect(url_for('storefront.home'))
    
    return render_template('seller/farmer_products.html', user=user)


@bp.route('/api/farmer/add-product', methods=['POST'])
def farmer_add_product():
    """Farmer adds a new product"""
    if not session.get('username'):
        return jsonify({'success': False, 'message': 'Please login first'}), 401
    
    user = get_user_details(session.get('username'))
    if not user or user.get('login_type', '').lower() != 'farmer':
        return jsonify({'success': False, 'message': 'Only farmers can add products'}), 403
    
    try:
        data = request.get_json()
        name = data.get('name', '').strip()
        category = data.get('category', '').strip()
        price = data.get('price')
        stock = data.get('stock')
        unit = data.get('unit', '').strip()
        image = data.get('image', '').strip()
        description = data.get('description', '').strip()
        
        if not all([name, category, price, stock]):
            return jsonify({'success': False, 'message': 'Name, category, price, and stock are required'}), 400
        
        # Generate product ID
        import random, string
        product_id = 'FP' + ''.join(random.choices(string.digits, k=8))
        
        farmer_username = session.get('username')
        
        conn = sqlite3.connect(database_path())
        cur = conn.cursor()
        
        cur.execute(
            """INSERT INTO farmer_products 
               (product_id, farmer_username, name, category, price, stock, unit, image, description) 
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (product_id, farmer_username, name, category, price, stock, unit, image, description)
        )
        
        conn.commit()
        conn.close()
        
        # Add to products.json
        try:
            json_path = os.path.join(PROJECT_ROOT, 'products.json')
            if os.path.exists(json_path):
                with open(json_path, 'r', encoding='utf-8') as f:
                    json_data = json.load(f)
                
                products_list = json_data.get('products', []) if isinstance(json_data, dict) else json_data
                if isinstance(json_data, list):
                    json_data = {'products': products_list}
                
                new_product_json = {
                    "id": product_id,
                    "name": name,
                    "category": category,
                    "price": float(price),
                    "unit": unit,
                    "stock": int(stock),
                    "description": description,
                    "image": image or "https://via.placeholder.com/150",
                    "seller_username": farmer_username,
                    "seller_type": "farmer",
                    "location": "Local Farm"
                }
                
                products_list.append(new_product_json)
                
                with open(json_path, 'w', encoding='utf-8') as f:
                    json.dump(json_data, f, indent=2)
        except Exception as e:
            print(f"Error writing to products.json: {e}")
        
        return jsonify({
            'success': True,
            'message': 'Product added successfully',
            'product_id': product_id
        })
        
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/api/farmer/products', methods=['GET'])
def get_farmer_products():
    """Get all products for the logged-in farmer"""
    if not session.get('username'):
        return jsonify({'success': False, 'message': 'Please login first'}), 401
    
    user = get_user_details(session.get('username'))
    if not user or user.get('login_type', '').lower() != 'farmer':
        return jsonify({'success': False, 'message': 'Only farmers can access this'}), 403
    
    farmer_username = session.get('username')
    
    # Load products from JSON file
    try:
        products_list = catalog_products('products.json')
            
        products = []
        for p in products_list:
            if p.get('seller_username') == farmer_username and p.get('seller_type') == 'farmer':
                products.append({
                    'product_id': p['id'],
                    'name': p['name'],
                    'category': p['category'],
                    'price': p['price'],
                    'stock': p['stock'],
                    'unit': p.get('unit', ''),
                    'image': p.get('image', ''),
                    'description': p.get('description', ''),
                    'created_at': p.get('created_at', '')
                })
        
        return jsonify({
            'success': True,
            'products': products
        })
        
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error loading products: {str(e)}'}), 500


@bp.route('/api/farmer/update-product/<product_id>', methods=['PUT'])
def farmer_update_product(product_id):
    """Update farmer's product"""
    if not session.get('username'):
        return jsonify({'success': False, 'message': 'Please login first'}), 401
    
    user = get_user_details(session.get('username'))
    if not user or user.get('login_type', '').lower() != 'farmer':
        return jsonify({'success': False, 'message': 'Only farmers can update products'}), 403
    
    try:
        data = request.get_json()
        farmer_username = session.get('username')
        
        # Update product in products.json
        json_path = os.path.join(PROJECT_ROOT, 'products.json')
        with open(json_path, 'r', encoding='utf-8') as f:
            json_data = json.load(f)
        
        products_list = json_data.get('products', []) if isinstance(json_data, dict) else json_data
        
        # Find and update the product
        product_found = False
        for p in products_list:
            if p.get('id') == product_id and p.get('seller_username') == farmer_username and p.get('seller_type') == 'farmer':
                if 'name' in data:
                    p['name'] = data['name']
                if 'category' in data:
                    p['category'] = data['category']
                if 'price' in data:
                    p['price'] = float(data['price'])
                if 'stock' in data:
                    p['stock'] = int(data['stock'])
                if 'unit' in data:
                    p['unit'] = data['unit']
                if 'image' in data:
                    p['image'] = data['image']
                if 'description' in data:
                    p['description'] = data['description']
                product_found = True
                break
        
        if not product_found:
            return jsonify({'success': False, 'message': 'Product not found or unauthorized'}), 404
        
        # Write back to file
        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump(json_data, f, indent=2)
        
        return jsonify({'success': True, 'message': 'Product updated successfully'})
        
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/api/farmer/delete-product/<product_id>', methods=['DELETE'])
def farmer_delete_product(product_id):
    """Delete farmer's product"""
    if not session.get('username'):
        return jsonify({'success': False, 'message': 'Please login first'}), 401
    
    user = get_user_details(session.get('username'))
    if not user or user.get('login_type', '').lower() != 'farmer':
        return jsonify({'success': False, 'message': 'Only farmers can delete products'}), 403
    
    try:
        farmer_username = session.get('username')
        
        # Delete product from products.json
        json_path = os.path.join(PROJECT_ROOT, 'products.json')
        with open(json_path, 'r', encoding='utf-8') as f:
            json_data = json.load(f)
        
        products_list = json_data.get('products', []) if isinstance(json_data, dict) else json_data
        
        # Find and remove the product
        product_found = False
        for i, p in enumerate(products_list):
            if p.get('id') == product_id and p.get('seller_username') == farmer_username and p.get('seller_type') == 'farmer':
                products_list.pop(i)
                product_found = True
                break
        
        if not product_found:
            return jsonify({'success': False, 'message': 'Product not found or unauthorized'}), 404
        
        # Write back to file
        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump(json_data, f, indent=2)
        
        return jsonify({'success': True, 'message': 'Product deleted successfully'})
        
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/api/products-by-category', methods=['GET'])
def get_products_by_category():
    """Get all farmer products grouped by category"""
    try:
        products_by_category = {}
        seller_names = {}
        for p in catalog_products('products.json'):
            if p.get('seller_type') == 'farmer' and p.get('stock', 0) > 0:
                category = p['category']
                seller = p.get('seller_username')
                if seller not in seller_names:
                    try:
                        user = get_user_details(seller)
                        seller_names[seller] = (user and user.get('name')) or seller
                    except Exception:
                        seller_names[seller] = seller

                products_by_category.setdefault(category, []).append({
                    'product_id': p['id'],
                    'name': p['name'],
                    'price': p['price'],
                    'stock': p['stock'],
                    'unit': p.get('unit', ''),
                    'image': p.get('image', ''),
                    'description': p.get('description', ''),
                    'farmer_username': seller,
                    'farmer_name': seller_names[seller]
                })
        
        return jsonify({
            'success': True,
            'products_by_category': products_by_category
        })
        
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error loading products: {str(e)}'}), 500


@bp.route('/api/farmer/notifications', methods=['GET'])
def get_farmer_notifications():
    """Get notifications for farmer about orders"""
    if not session.get('username'):
        return jsonify({'success': False, 'message': 'Please login first'}), 401
    
    user = get_user_details(session.get('username'))
    if not user or user.get('login_type', '').lower() != 'farmer':
        return jsonify({'success': False, 'message': 'Only farmers can access this'}), 403
    
    farmer_username = session.get('username')
    
    conn = sqlite3.connect(database_path())
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    
    # Add index on farmer_username for faster lookups if not exists
    try:
        cur.execute("CREATE INDEX IF NOT EXISTS idx_farmer_notifications ON farmer_order_notifications(farmer_username)")
    except:
        pass
    
    cur.execute(
        """SELECT id, order_id, product_id, product_name, quantity, customer_username, 
                  customer_name, status, read_status, created_at, price
           FROM farmer_order_notifications
           WHERE farmer_username = ?
           ORDER BY created_at DESC""",
        (farmer_username,)
    )
    
    notifications = []
    for row in cur.fetchall():
        notifications.append({
            'id': row['id'],
            'order_id': row['order_id'],
            'product_id': row['product_id'],
            'product_name': row['product_name'],
            'quantity': row['quantity'],
            'customer_username': row['customer_username'],
            'customer_name': row['customer_name'],
            'status': row['status'],
            'read_status': row['read_status'],
            'created_at': row['created_at'],
            'price': row['price'] or 0
        })
    
    conn.close()
    
    return jsonify({
        'success': True,
        'notifications': notifications
    })


@bp.route('/api/farmer/mark-notification-read/<int:notification_id>', methods=['PUT'])
def mark_notification_read(notification_id):
    """Mark farmer notification as read"""
    if not session.get('username'):
        return jsonify({'success': False, 'message': 'Please login first'}), 401
    
    user = get_user_details(session.get('username'))
    if not user or user.get('login_type', '').lower() != 'farmer':
        return jsonify({'success': False, 'message': 'Only farmers can access this'}), 403
    
    try:
        farmer_username = session.get('username')
        
        conn = sqlite3.connect(database_path())
        cur = conn.cursor()
        
        cur.execute(
            'UPDATE farmer_order_notifications SET read_status = 1 WHERE id = ? AND farmer_username = ?',
            (notification_id, farmer_username)
        )
        
        conn.commit()
        conn.close()
        
        return jsonify({'success': True})
        
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/api/farmer/clear-notifications', methods=['DELETE'])
def clear_farmer_notifications():
    """Delete all notifications for the logged-in farmer"""
    if not session.get('username'):
        return jsonify({'success': False, 'message': 'Please login first'}), 401
    
    user = get_user_details(session.get('username'))
    if not user or user.get('login_type', '').lower() != 'farmer':
        return jsonify({'success': False, 'message': 'Only farmers can access this'}), 403
    
    try:
        farmer_username = session.get('username')
        conn = sqlite3.connect(database_path())
        cur = conn.cursor()
        cur.execute('DELETE FROM farmer_order_notifications WHERE farmer_username = ?', (farmer_username,))
        deleted = cur.rowcount or 0
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'deleted': deleted})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500
