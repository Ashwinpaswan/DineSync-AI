"""DineSync AI: admin ingredient inventory and atomic order-time deduction."""
import json
import secrets
import sqlite3
import time
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timedelta, timezone

from flask import abort, redirect, render_template, request, session, url_for
from menu_system import CATEGORIES

UNITS = ("g", "ml", "pcs")
MAX_STOCK = 1_000_000_000
IST = timezone(timedelta(hours=5, minutes=30))


def stock_snapshot(conn):
    """Read stock and recipe quantities; all values are integer base units."""
    stock = {
        r["id"]: dict(r) for r in conn.execute(
            "SELECT id,name,unit,stock,low_threshold FROM inventory_ingredients"
        )
    }
    recipe = defaultdict(dict)
    for r in conn.execute("SELECT menu_id,ingredient_id,quantity FROM inventory_recipes"):
        recipe[r["menu_id"]][r["ingredient_id"]] = r["quantity"]
    return stock, dict(recipe)


def required_stock(snapshot, cart):
    """cart maps menu IDs to requested quantities. Aggregate shared ingredients."""
    _, recipes = snapshot
    needs = defaultdict(int)
    for menu_id, count in cart.items():
        for ingredient_id, qty in recipes.get(menu_id, {}).items():
            needs[ingredient_id] += qty * count
    return dict(needs)


def shortages(snapshot, cart):
    stock, _ = snapshot
    needs = required_stock(snapshot, cart)
    missing = []
    for item_id, qty in needs.items():
        ingredient = stock.get(item_id)
        if ingredient is None:
            missing.append("Unknown ingredient; check the recipe.")
        elif ingredient["stock"] < qty:
            missing.append(f"{ingredient['name']} ({ingredient['stock']} {ingredient['unit']} left, {qty} {ingredient['unit']} needed)")
    return missing


def stock_fits(snapshot, cart):
    return not shortages(snapshot, cart)


def food_status(snapshot, menu_id):
    stock, recipes = snapshot
    recipe = recipes.get(menu_id, {})
    if not recipe:
        return None  # Untracked dishes preserve existing menu behaviour.
    return min(stock[item_id]["stock"] // qty if item_id in stock else 0
               for item_id,qty in recipe.items())


def read_int(key, low, high):
    try:
        n = int(request.form.get(key, ""))
    except (ValueError, TypeError):
        raise ValueError("Enter a valid whole number.")
    if n < low or n > high:
        raise ValueError(f"Enter a whole number between {low:,} and {high:,}.")
    return n


def write_movement(conn, ingredient_id, delta, after, reason, note="", order_id=None, staff_id=None):
    conn.execute("""
        INSERT INTO inventory_movements
        (ingredient_id,delta,stock_after,reason,note,order_id,staff_id,created_at)
        VALUES (?,?,?,?,?,?,?,?)
    """, (ingredient_id,delta,after,reason,note,order_id,staff_id,int(time.time())))


def apply_adjustment(conn, ingredient_id, delta, reason, note, staff_id):
    row = conn.execute("SELECT stock FROM inventory_ingredients WHERE id=?",
                       (ingredient_id,)).fetchone()
    if row is None:
        raise ValueError("Ingredient not found.")
    after = row["stock"] + delta
    if not 0 <= after <= MAX_STOCK:
        raise ValueError("Adjustment would make stock negative or exceed the allowed limit.")
    conn.execute("UPDATE inventory_ingredients SET stock=? WHERE id=?", (after,ingredient_id))
    write_movement(conn,ingredient_id,delta,after,reason,note,staff_id=staff_id)


def commit_order(conn, customer, dining_table, dining_session, cart, instructions):
    """Caller must hold a SQLite write transaction. All changes commit together."""
    snapshot = stock_snapshot(conn)
    total = 0
    lines = []
    for menu_id, quantity in cart.items():
        food = conn.execute("SELECT * FROM food_menu WHERE id=? AND available=1",
                            (menu_id,)).fetchone()
        if food is None:
            raise ValueError("A selected dish is unavailable. Please review your cart.")
        total += food["price"] * quantity
        lines.append((food["name"], quantity, food["price"]))
    missing = shortages(snapshot,cart)
    if missing:
        raise ValueError("Not enough ingredient stock for your selected quantities. Please reduce the quantity or choose another dish.")
    cursor = conn.execute("""
        INSERT INTO food_orders(customer_id,table_number,dining_session,instructions,total)
        VALUES (?,?,?,?,?)
    """, (customer,dining_table,dining_session,instructions,total))
    order_id = cursor.lastrowid
    conn.executemany("""
        INSERT INTO food_order_items(order_id,food_name,quantity,price)
        VALUES (?,?,?,?)
    """, [(order_id,name,quantity,price) for name,quantity,price in lines])
    for ingredient_id,qty in required_stock(snapshot,cart).items():
        changed = conn.execute("""
            UPDATE inventory_ingredients SET stock=stock-?
            WHERE id=? AND stock>=?
        """, (qty,ingredient_id,qty))
        if changed.rowcount != 1:
            raise ValueError("Stock changed. Please refresh and try again.")
        after = conn.execute("SELECT stock FROM inventory_ingredients WHERE id=?",
                             (ingredient_id,)).fetchone()[0]
        write_movement(conn,ingredient_id,-qty,after,"Order used stock",
                       f"Order #{order_id}",order_id=order_id)
    return order_id


def install_inventory(app, get_db, role_required):
    # Create new tables only. Historical orders and existing menu flags stay intact.
    with closing(get_db()) as conn, conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS inventory_ingredients (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                unit TEXT NOT NULL CHECK(unit IN ('g','ml','pcs')),
                stock INTEGER NOT NULL CHECK(stock>=0 AND stock<=1000000000),
                low_threshold INTEGER NOT NULL CHECK(low_threshold>=0 AND low_threshold<=1000000000)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS inventory_recipes (
                menu_id INTEGER NOT NULL REFERENCES food_menu(id),
                ingredient_id INTEGER NOT NULL REFERENCES inventory_ingredients(id),
                quantity INTEGER NOT NULL CHECK(quantity>0 AND quantity<=1000000000),
                PRIMARY KEY(menu_id,ingredient_id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS inventory_movements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ingredient_id INTEGER NOT NULL REFERENCES inventory_ingredients(id),
                delta INTEGER NOT NULL,
                stock_after INTEGER NOT NULL,
                reason TEXT NOT NULL,
                note TEXT,
                order_id INTEGER,
                staff_id INTEGER,
                created_at INTEGER NOT NULL
            )
        """)

    def csrf_ok(key):
        token = session.get(key,"")
        supplied = request.form.get("csrf_token","")
        return isinstance(token,str) and bool(token) and secrets.compare_digest(token.encode(),supplied.encode())

    def valid_customer(conn):
        if session.get("auth_type") != "email" or not session.get("dining_session"):
            return None
        return conn.execute("""
            SELECT u.id,u.name,u.avatar,t.number AS table_number,t.active_session
            FROM users u CROSS JOIN dining_tables t
            WHERE u.id=? AND t.number=? AND t.active_session=?
        """, (session.get("user_id"),session.get("dining_table"),
              session.get("dining_session"))).fetchone()

    @app.route("/admin/inventory", methods=["GET","POST"])
    @role_required("admin")
    def admin_inventory():
        if request.method == "POST":
            if not csrf_ok("staff_csrf"):
                abort(403)
            try:
                with closing(get_db()) as conn, conn:
                    conn.execute("BEGIN IMMEDIATE")
                    action = request.form.get("action","")
                    staff_id = session["staff_id"]
                    if action == "ingredient":
                        label = request.form.get("name","").strip()
                        unit = request.form.get("unit","")
                        if not label or len(label)>80 or unit not in UNITS:
                            raise ValueError("Enter an ingredient name and valid unit.")
                        initial = read_int("initial",0,MAX_STOCK)
                        threshold = read_int("threshold",0,MAX_STOCK)
                        cursor = conn.execute("""
                            INSERT INTO inventory_ingredients(name,unit,stock,low_threshold)
                            VALUES (?,?,?,?)
                        """, (label,unit,initial,threshold))
                        if initial:
                            write_movement(conn,cursor.lastrowid,initial,initial,"Opening stock",
                                           "Physical stock at setup",staff_id=staff_id)
                        message = "Ingredient added."
                    elif action in ("receive","adjust_out"):
                        ingredient_id = read_int("ingredient_id",1,2**63-1)
                        amount = read_int("amount",1,MAX_STOCK)
                        note = request.form.get("note","").strip()
                        if not note or len(note)>150:
                            raise ValueError("Enter a short reason/reference for this adjustment.")
                        delta = amount if action=="receive" else -amount
                        apply_adjustment(conn,ingredient_id,delta,
                                         "Stock received" if delta>0 else "Waste / correction out",
                                         note,staff_id)
                        message = "Stock updated."
                    elif action == "threshold":
                        ingredient_id = read_int("ingredient_id",1,2**63-1)
                        threshold = read_int("threshold",0,MAX_STOCK)
                        cursor = conn.execute("UPDATE inventory_ingredients SET low_threshold=? WHERE id=?",
                                              (threshold,ingredient_id))
                        if cursor.rowcount!=1:
                            raise ValueError("Ingredient not found.")
                        message = "Low-stock threshold updated."
                    elif action in ("recipe","remove_recipe"):
                        menu_id = read_int("menu_id",1,2**63-1)
                        ingredient_id = read_int("ingredient_id",1,2**63-1)
                        if not conn.execute("SELECT id FROM food_menu WHERE id=?", (menu_id,)).fetchone():
                            raise ValueError("Dish not found.")
                        if not conn.execute("SELECT id FROM inventory_ingredients WHERE id=?", (ingredient_id,)).fetchone():
                            raise ValueError("Ingredient not found.")
                        if action == "recipe":
                            qty = read_int("quantity",1,MAX_STOCK)
                            conn.execute("""
                                INSERT INTO inventory_recipes(menu_id,ingredient_id,quantity)
                                VALUES (?,?,?) ON CONFLICT(menu_id,ingredient_id)
                                DO UPDATE SET quantity=excluded.quantity
                            """, (menu_id,ingredient_id,qty))
                            message = "Recipe ingredient saved for future orders."
                        else:
                            conn.execute("DELETE FROM inventory_recipes WHERE menu_id=? AND ingredient_id=?",
                                         (menu_id,ingredient_id))
                            message = "Recipe ingredient removed for future orders."
                    else:
                        raise ValueError("Unknown inventory action.")
                session["inventory_message"] = message
            except ValueError as e:
                session["inventory_message"] = str(e)
            except sqlite3.IntegrityError:
                session["inventory_message"] = "Ingredient name already exists or a database constraint was not met."
            return redirect(url_for("admin_inventory"))

        with closing(get_db()) as conn:
            conn.execute("BEGIN")
            snapshot = stock_snapshot(conn)
            stock, recipes = snapshot
            ingredients = sorted(stock.values(),key=lambda i:i["name"].lower())
            foods = []
            for row in conn.execute("SELECT id,name,category,available FROM food_menu ORDER BY category,name"):
                f = dict(row)
                f["portions"] = food_status(snapshot,f["id"])
                f["recipe"] = [
                    {"id": i, "name": stock[i]["name"], "unit": stock[i]["unit"], "quantity": q}
                    for i,q in recipes.get(f["id"],{}).items() if i in stock
                ]
                foods.append(f)
            moves = []
            for row in conn.execute("""
                SELECT m.id,m.delta,m.stock_after,m.reason,m.note,m.order_id,m.created_at,
                       i.name,i.unit
                FROM inventory_movements m JOIN inventory_ingredients i ON i.id=m.ingredient_id
                ORDER BY m.id DESC LIMIT 50
            """):
                item = dict(row)
                item["time_label"] = datetime.fromtimestamp(item["created_at"],IST).strftime("%d %b, %I:%M %p")
                moves.append(item)
        stats = {
            "ingredients":len(ingredients),
            "low":sum(i["stock"]<=i["low_threshold"] for i in ingredients),
            "tracked":sum(f["portions"] is not None for f in foods),
            "blocked":sum(f["available"]==1 and f["portions"]==0 for f in foods)
        }
        return render_template("inventory_dashboard.html",name=session["staff_name"],
                               ingredients=ingredients,foods=foods,moves=moves,units=UNITS,
                               stats=stats,message=session.pop("inventory_message",None))

    def stock_customer_menu():
        with closing(get_db()) as conn:
            conn.execute("BEGIN")
            user = valid_customer(conn)
            if user is None:
                return redirect(url_for("table_login"))
            snapshot = stock_snapshot(conn)
            foods = [f for f in conn.execute("""
                SELECT * FROM food_menu WHERE available=1 ORDER BY category,name
            """) if stock_fits(snapshot,{f["id"]:1})]
            orders = conn.execute("""
                SELECT * FROM food_orders WHERE customer_id=? AND table_number=? AND dining_session=?
                ORDER BY id DESC
            """, (user["id"],user["table_number"],user["active_session"])).fetchall()
        return render_template("food_menu.html",foods=foods,categories=CATEGORIES,
            name=user["name"],avatar=user["avatar"],table=user["table_number"],
            orders=orders,message=session.pop("order_message",None))

    def stock_place_order():
        if not csrf_ok("table_csrf"):
            abort(403)
        try:
            raw = json.loads(request.form.get("cart","{}"))
            if not isinstance(raw,dict) or not raw or len(raw)>50:
                raise ValueError("Please select food items.")
            cart = {}
            for key,quantity in raw.items():
                menu_id = int(key)
                if not 1<=menu_id<=2**63-1 or menu_id in cart:
                    raise ValueError("Invalid menu item.")
                if type(quantity) is not int or not 1<=quantity<=20:
                    raise ValueError("Invalid quantity.")
                cart[menu_id]=quantity
            instructions = request.form.get("instructions","").strip()[:500]
            with closing(get_db()) as conn, conn:
                conn.execute("BEGIN IMMEDIATE")
                user = valid_customer(conn)
                if user is None:
                    abort(403)
                commit_order(conn,user["id"],user["table_number"],user["active_session"],cart,instructions)
        except (ValueError,TypeError,OverflowError) as e:
            session["order_message"] = str(e)
            return redirect(url_for("customer_menu"))
        # Keep Phase 8's existing automatic order tracking redirect.
        return redirect(url_for("track_orders"))

    # Reuse the existing routes (no duplicate URLs or changes to QR and billing).
    app.view_functions["customer_menu"] = stock_customer_menu
    app.view_functions["place_order"] = stock_place_order
