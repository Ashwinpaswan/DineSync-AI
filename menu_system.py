import json
import secrets
from pathlib import Path
from io import BytesIO

from PIL import Image
from flask import render_template, request, redirect, url_for, session, abort

CATEGORIES = [
    "Starters", "Main Course", "Pizza", "Burgers",
    "Momos", "Pasta", "Beverages", "Desserts"
]


def install_menu(app, get_db, role_required):
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS food_menu (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                price INTEGER NOT NULL,
                food_type TEXT NOT NULL,
                prep_time INTEGER NOT NULL,
                image TEXT,
                available INTEGER DEFAULT 1
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS food_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER NOT NULL,
                table_number INTEGER NOT NULL,
                dining_session TEXT NOT NULL,
                instructions TEXT,
                total INTEGER NOT NULL,
                status TEXT DEFAULT 'Pending',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS food_order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                food_name TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                price INTEGER NOT NULL
            )
        """)
        if conn.execute("SELECT COUNT(*) FROM food_menu").fetchone()[0] == 0:
            conn.executemany("""
                INSERT INTO food_menu
                (name, category, price, food_type, prep_time)
                VALUES (?, ?, ?, ?, ?)
            """, [
                ("Paneer Tikka", "Starters", 180, "Veg", 15),
                ("Chicken Tikka", "Starters", 250, "Non-Veg", 20),
                ("Dal Tadka", "Main Course", 160, "Veg", 15),
                ("Chicken Biryani", "Main Course", 260, "Non-Veg", 25),
                ("Margherita Pizza", "Pizza", 199, "Veg", 20),
                ("Farmhouse Pizza", "Pizza", 299, "Veg", 25),
                ("Veg Burger", "Burgers", 120, "Veg", 10),
                ("Chicken Burger", "Burgers", 179, "Non-Veg", 15),
                ("Veg Momos", "Momos", 120, "Veg", 15),
                ("White Sauce Pasta", "Pasta", 220, "Veg", 20),
                ("Cold Coffee", "Beverages", 110, "Veg", 5),
                ("Gulab Jamun", "Desserts", 80, "Veg", 5)
            ])

    def valid_customer(conn):
        if session.get("auth_type") != "email":
            return False
        user = conn.execute(
            "SELECT id FROM users WHERE id=?", (session.get("user_id"),)
        ).fetchone()
        dining = conn.execute(
            "SELECT active_session FROM dining_tables WHERE number=?",
            (session.get("dining_table"),)
        ).fetchone()
        return bool(user and dining and dining["active_session"]
                    and dining["active_session"] == session.get("dining_session"))

    def check_csrf(key):
        token = session.get(key, "")
        if not token or not secrets.compare_digest(
            token, request.form.get("csrf_token", "")
        ):
            abort(403)

    def save_photo(photo):
        if not photo or not photo.filename:
            return None
        data = photo.stream.read(5 * 1024 * 1024 + 1)
        if len(data) > 5 * 1024 * 1024:
            raise ValueError("Image must be smaller than 5 MB.")
        try:
            with Image.open(BytesIO(data)) as image:
                if image.width * image.height > 20000000:
                    raise ValueError("Image resolution is too large.")
                image.thumbnail((1200, 900))
                image = image.convert("RGB")
                folder = Path(app.static_folder) / "images" / "menu"
                folder.mkdir(parents=True, exist_ok=True)
                filename = secrets.token_hex(12) + ".jpg"
                image.save(folder / filename, "JPEG", quality=88)
                return "images/menu/" + filename
        except Exception:
            raise ValueError("Please upload a valid food image.")

    @app.route("/admin/menu", methods=["GET", "POST"])
    @role_required("admin")
    def admin_menu():
        if request.method == "POST":
            check_csrf("staff_csrf")
            name = request.form.get("name", "").strip()
            category = request.form.get("category", "")
            food_type = request.form.get("food_type", "")
            item_id = request.form.get("item_id", "")
            try:
                price = int(request.form.get("price", "0"))
                prep_time = int(request.form.get("prep_time", "0"))
                if (not name or len(name) > 100
                    or category not in CATEGORIES
                    or food_type not in ["Veg", "Non-Veg"]
                    or not 1 <= price <= 100000
                    or not 1 <= prep_time <= 180):
                    raise ValueError("Enter valid food details.")
                available = int(request.form.get("available") == "on")
                with get_db() as conn:
                    if item_id:
                        existing = conn.execute(
                            "SELECT * FROM food_menu WHERE id=?", (int(item_id),)
                        ).fetchone()
                        if existing is None:
                            abort(404)
                        image = save_photo(request.files.get("image")) or existing["image"]
                        conn.execute("""
                            UPDATE food_menu SET name=?, category=?, price=?,
                            food_type=?, prep_time=?, available=?, image=? WHERE id=?
                        """, (name, category, price, food_type, prep_time,
                              available, image, int(item_id)))
                    else:
                        image = save_photo(request.files.get("image"))
                        conn.execute("""
                            INSERT INTO food_menu
                            (name, category, price, food_type, prep_time, available, image)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                        """, (name, category, price, food_type, prep_time, available, image))
                session["menu_message"] = "Food item saved!"
            except (ValueError, TypeError) as error:
                session["menu_message"] = str(error)
            return redirect(url_for("admin_menu"))

        with get_db() as conn:
            foods = conn.execute(
                "SELECT * FROM food_menu ORDER BY category, name"
            ).fetchall()
            orders = conn.execute(
                "SELECT * FROM food_orders ORDER BY id DESC LIMIT 20"
            ).fetchall()
        return render_template(
            "admin/menu.html", name=session["staff_name"], foods=foods,
            categories=CATEGORIES, orders=orders,
            message=session.pop("menu_message", None)
        )

    @app.before_request
    def open_food_menu():
        if request.endpoint == "customer_table":
            with get_db() as conn:
                if valid_customer(conn):
                    return redirect(url_for("customer_menu"))

    @app.route("/customer/menu")
    def customer_menu():
        with get_db() as conn:
            if not valid_customer(conn):
                return redirect(url_for("table_login"))
            foods = conn.execute("""
                SELECT * FROM food_menu WHERE available=1
                ORDER BY category, name
            """).fetchall()
            orders = conn.execute("""
                SELECT * FROM food_orders WHERE customer_id=?
                AND dining_session=? ORDER BY id DESC
            """, (session["user_id"], session["dining_session"])).fetchall()
        return render_template(
            "food_menu.html", foods=foods, categories=CATEGORIES,
            name=session["name"], avatar=session["avatar"],
            table=session["dining_table"], orders=orders,
            message=session.pop("order_message", None)
        )

    @app.route("/customer/place-order", methods=["POST"])
    def place_order():
        check_csrf("table_csrf")
        try:
            cart = json.loads(request.form.get("cart", "{}"))
            if not isinstance(cart, dict) or not cart or len(cart) > 50:
                raise ValueError("Please select food items.")
            instructions = request.form.get("instructions", "").strip()[:500]
            with get_db() as conn:
                conn.execute("BEGIN IMMEDIATE")
                if not valid_customer(conn):
                    abort(403)
                total = 0
                order_items = []
                for item_id, quantity in cart.items():
                    if type(quantity) is not int or not 1 <= quantity <= 20:
                        raise ValueError("Invalid quantity.")
                    food = conn.execute("""
                        SELECT * FROM food_menu WHERE id=? AND available=1
                    """, (int(item_id),)).fetchone()
                    if food is None:
                        raise ValueError("A selected dish is unavailable.")
                    total += food["price"] * quantity
                    order_items.append((food["name"], quantity, food["price"]))
                cursor = conn.execute("""
                    INSERT INTO food_orders
                    (customer_id, table_number, dining_session, instructions, total)
                    VALUES (?, ?, ?, ?, ?)
                """, (session["user_id"], session["dining_table"],
                      session["dining_session"], instructions, total))
                order_id = cursor.lastrowid
                conn.executemany("""
                    INSERT INTO food_order_items (order_id, food_name, quantity, price)
                    VALUES (?, ?, ?, ?)
                """, [(order_id, name, qty, price) for name, qty, price in order_items])
                return redirect(url_for("track_orders"))
           
        except (ValueError, TypeError) as error:
            session["order_message"] = str(error)
        return redirect(url_for("customer_menu"))
