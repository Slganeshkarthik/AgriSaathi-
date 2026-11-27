"""Initialize the SQLite schema and apply service migrations."""

import sqlite3

from agriconnect.features.community.repository import migrate_community
from farm_ai.decision_market import create_market_table
from farm_ai.service_records import create_agent_receipt_table
from farm_ai.site_memory import create_conversation_table
from iot.db import migrate as migrate_iot


def initialize_database(path):
    conn = sqlite3.connect(path)
    cursor = conn.cursor()

    # coustomer login info
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    ''')

    # coustomer's form details
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_details (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE,
            name TEXT,
            address TEXT,
            phone TEXT,
            login_type TEXT       
        )
    ''')
    
    # Add pincode column if it doesn't exist (migration)
    try:
        cursor.execute("ALTER TABLE user_details ADD COLUMN pincode TEXT")
        conn.commit()
    except sqlite3.OperationalError:
        # Column already exists, ignore
        pass

    # Farmers table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS Farmers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            contact TEXT,
            address TEXT,
            pincode TEXT,
            prod_type TEXT NOT NULL
        )
    ''')

    # Ratings table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS Farmer_ratings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            Farmers_username TEXT NOT NULL,
            coustomer_username TEXT NOT NULL,
            rating INTEGER NOT NULL CHECK(rating >= 1 AND rating <= 5),
            comment TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (Farmers_username) REFERENCES Farmers(username),
            FOREIGN KEY (coustomer_username) REFERENCES users(username),
            UNIQUE(Farmers_username, coustomer_username)
        )
    ''')

    # Orders table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_number TEXT UNIQUE NOT NULL,
            username TEXT NOT NULL,
            name TEXT,
            address TEXT,
            pincode TEXT,
            phone TEXT,
            total_amount REAL,
            status TEXT DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (username) REFERENCES users(username)
        )
    ''')
    
    # Add payment_method column if it doesn't exist (migration)
    try:
        cursor.execute("ALTER TABLE orders ADD COLUMN payment_method TEXT")
        conn.commit()
    except sqlite3.OperationalError:
        # Column already exists, ignore
        pass
    
    # Add payment_id column if it doesn't exist (migration)
    try:
        cursor.execute("ALTER TABLE orders ADD COLUMN payment_id TEXT")
        conn.commit()
    except sqlite3.OperationalError:
        # Column already exists, ignore
        pass
    
    # Add otp column if it doesn't exist (migration)
    try:
        cursor.execute("ALTER TABLE orders ADD COLUMN otp TEXT")
        conn.commit()
    except sqlite3.OperationalError:
        # Column already exists, ignore
        pass

    # Order items table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            product_id TEXT,
            product_name TEXT,
            quantity INTEGER,
            price REAL,
            FOREIGN KEY (order_id) REFERENCES orders(id)
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS order_items_order ON order_items (order_id)')

    # Product ratings table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS product_ratings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id TEXT NOT NULL,
            username TEXT NOT NULL,
            rating INTEGER NOT NULL CHECK(rating >= 1 AND rating <= 5),
            comment TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (username) REFERENCES users(username),
            UNIQUE(product_id, username)
        )
    ''')

    # Farmer order notifications table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS farmer_order_notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            farmer_username TEXT NOT NULL,
            order_id INTEGER NOT NULL,
            product_id TEXT NOT NULL,
            product_name TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            customer_username TEXT NOT NULL,
            customer_name TEXT,
            status TEXT DEFAULT 'pending',
            read_status INTEGER DEFAULT 0,
            created_at TEXT,
            FOREIGN KEY (farmer_username) REFERENCES users(username),
            FOREIGN KEY (order_id) REFERENCES orders(id)
        )
    ''')
    
    # Add price column to farmer_order_notifications if it doesn't exist (migration)
    try:
        cursor.execute("ALTER TABLE farmer_order_notifications ADD COLUMN price REAL DEFAULT 0")
        conn.commit()
    except sqlite3.OperationalError:
        # Column already exists, ignore
        pass
    
    # Soil test bookings table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS soil_test_bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            booking_id TEXT UNIQUE NOT NULL,
            username TEXT NOT NULL,
            farm_location TEXT NOT NULL,
            farm_size REAL NOT NULL,
            contact_number TEXT NOT NULL,
            preferred_date TEXT NOT NULL,
            test_type TEXT NOT NULL,
            status TEXT DEFAULT 'pending',
            created_at TEXT,
            FOREIGN KEY (username) REFERENCES users(username)
        )
    ''')
    
    # Customer feedback table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS customer_feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL,
            phone TEXT,
            rating INTEGER NOT NULL CHECK(rating >= 1 AND rating <= 5),
            message TEXT,
            page_source TEXT,
            created_at TEXT
        )
    ''')
    
    # Add phone column to customer_feedback if it doesn't exist (migration)
    try:
        cursor.execute("ALTER TABLE customer_feedback ADD COLUMN phone TEXT")
        conn.commit()
    except sqlite3.OperationalError:
        # Column already exists, ignore
        pass
    
    # Community posts table for farmer social media
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS community_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            image_path TEXT,
            created_at TEXT,
            FOREIGN KEY (username) REFERENCES users(username)
        )
    ''')
    
    # Community replies table for solutions/comments
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS community_replies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL,
            username TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT,
            FOREIGN KEY (post_id) REFERENCES community_posts(id),
            FOREIGN KEY (username) REFERENCES users(username)
        )
    ''')

    migrate_community(conn)
    create_agent_receipt_table(conn)
    create_conversation_table(conn)
    create_market_table(conn)
    conn.commit() # save changes 
    conn.close()
    migrate_iot(path)
