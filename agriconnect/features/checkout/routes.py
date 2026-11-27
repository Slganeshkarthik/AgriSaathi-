"""HTTP routes for checkout."""


from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for

from agriconnect.features.accounts.repository import get_user_details


bp = Blueprint("checkout", __name__)


@bp.route('/cart.html')
def cart():
    user = get_user_details(session.get('username')) if session.get('username') else None
    return render_template('checkout/cart.html', user=user)


@bp.route('/checkout')
def checkout():
    # Check if user is logged in
    if not session.get('username'):
        # Store the intended destination in session
        session['checkout_redirect'] = True
        return redirect(url_for('accounts.login'))
    
    # Get user details for address confirmation
    user = get_user_details(session.get('username'))
    if not user:
        return redirect(url_for('accounts.login'))
    
    return render_template('checkout/proceedToCheckOutCart.html', user=user)


@bp.route('/create-razorpay-order', methods=['POST'])
def create_razorpay_order():
    """Dummy payment order creation - simulates payment gateway"""
    data = request.json
    amount = int(data['amount']) * 100  # convert ₹ to paise

    # Simulate order creation with dummy data
    import random, string
    dummy_order = {
        "id": "order_" + ''.join(random.choices(string.ascii_uppercase + string.digits, k=14)),
        "amount": amount,
        "currency": "INR",
        "status": "created"
    }

    return jsonify(dummy_order)


@bp.route('/payment.html')
def payment():
    # Check if user is logged in
    if not session.get('username'):
        return redirect(url_for('accounts.login'))
    
    # Get user details for payment page
    user = get_user_details(session.get('username'))
    if not user:
        return redirect(url_for('accounts.login'))
    
    return render_template('checkout/payment.html', user=user)
