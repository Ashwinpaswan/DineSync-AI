"""DineSync AI: verified served-order feedback, dish ratings and admin reports."""
import secrets
from contextlib import closing
from datetime import datetime, timezone, timedelta

from flask import abort, redirect, render_template, request, session, url_for

IST = timezone(timedelta(hours=5, minutes=30))


def initialize_feedback(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS order_feedback (
            order_id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL,
            food_rating INTEGER NOT NULL CHECK(food_rating BETWEEN 1 AND 5),
            service_rating INTEGER NOT NULL CHECK(service_rating BETWEEN 1 AND 5),
            comment TEXT NOT NULL DEFAULT '',
            submitted_at INTEGER NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS dish_feedback (
            order_id INTEGER NOT NULL,
            order_item_id INTEGER NOT NULL,
            dish_name TEXT NOT NULL,
            rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
            PRIMARY KEY(order_id, order_item_id)
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS feedback_customer ON order_feedback(customer_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS feedback_dish ON dish_feedback(dish_name)")


def ordered_dishes(conn, order_id):
    # Use the order snapshot, including renamed or removed menu items.
    return conn.execute("""
        SELECT MIN(id) AS id, food_name, SUM(quantity) AS quantity
        FROM food_order_items WHERE order_id=?
        GROUP BY food_name ORDER BY MIN(id)
    """, (order_id,)).fetchall()


def star(value):
    try:
        result = int(value)
    except (ValueError, TypeError):
        raise ValueError("Choose a rating between 1 and 5 stars.")
    if not 1 <= result <= 5:
        raise ValueError("Choose a rating between 1 and 5 stars.")
    return result


def record_feedback(conn, customer_id, order_id, form):
    order = conn.execute("""
        SELECT id FROM food_orders
        WHERE id=? AND customer_id=? AND status='Served'
    """, (order_id, customer_id)).fetchone()
    if not order:
        return "ineligible"
    if conn.execute("SELECT 1 FROM order_feedback WHERE order_id=?", (order_id,)).fetchone():
        return "duplicate"
    dishes = ordered_dishes(conn, order_id)
    food_rating = star(form.get("food_rating"))
    service_rating = star(form.get("service_rating"))
    comment = form.get("comment", "").strip()
    if len(comment) > 500:
        raise ValueError("Please keep your review under 500 characters.")
    dish_scores = [(order_id, d["id"], d["food_name"], star(form.get(f"dish_{d['id']}")))
                   for d in dishes]
    conn.execute("""
        INSERT INTO order_feedback(order_id,customer_id,food_rating,service_rating,comment,submitted_at)
        VALUES(?,?,?,?,?,?)
    """, (order_id, customer_id, food_rating, service_rating, comment,
          int(datetime.now(timezone.utc).timestamp())))
    conn.executemany("INSERT INTO dish_feedback VALUES(?,?,?,?)", dish_scores)
    return "saved"


def feedback_report(conn):
    summary = dict(conn.execute("""
        SELECT COUNT(*) AS count, AVG(food_rating) AS food, AVG(service_rating) AS service
        FROM order_feedback
    """).fetchone())
    dishes = [dict(r) for r in conn.execute("""
        SELECT d.dish_name, COUNT(*) AS count, AVG(d.rating) AS average
        FROM dish_feedback d JOIN order_feedback f ON f.order_id=d.order_id
        GROUP BY d.dish_name ORDER BY average DESC, count DESC, d.dish_name LIMIT 20
    """)]
    reviews = [dict(r) for r in conn.execute("""
        SELECT f.*, o.table_number FROM order_feedback f JOIN food_orders o ON o.id=f.order_id
        ORDER BY f.submitted_at DESC, f.order_id DESC LIMIT 100
    """)]
    for r in reviews:
        r["time"] = datetime.fromtimestamp(r["submitted_at"], IST).strftime("%d %b %Y, %I:%M %p")
        r["dishes"] = [dict(d) for d in conn.execute("""
            SELECT dish_name,rating FROM dish_feedback WHERE order_id=? ORDER BY order_item_id
        """, (r["order_id"],))]
    return summary, dishes, reviews


def install_feedback(app, get_db, role_required):
    with closing(get_db()) as conn, conn:
        initialize_feedback(conn)

    @app.route("/customer/feedback", methods=["GET", "POST"])
    def customer_feedback():
        # Must be an actual email-authenticated customer, not a staff session.
        # A closed dining session is allowed so guests can review after paying.
        uid = session.get("user_id")
        if session.get("auth_type") != "email" or not uid:
            return redirect(url_for("login"))
        error = ""
        with closing(get_db()) as conn:
            user = conn.execute("SELECT id FROM users WHERE id=?", (uid,)).fetchone()
            if not user:
                return redirect(url_for("login"))
            if request.method == "POST":
                token = session.get("feedback_csrf")
                if not token or not secrets.compare_digest(token, request.form.get("csrf_token", "")):
                    abort(403)
                order_id = request.form.get("order_id", type=int)
                if not order_id or order_id < 1:
                    abort(400)
                try:
                    with conn:
                        conn.execute("BEGIN IMMEDIATE")
                        result = record_feedback(conn, uid, order_id, request.form)
                        if result == "ineligible":
                            abort(403)
                    if result == "duplicate":
                        return redirect(url_for("customer_feedback", already=1))
                    return redirect(url_for("customer_feedback", saved=1))
                except ValueError as exc:
                    error = str(exc)
            session.setdefault("feedback_csrf", secrets.token_urlsafe(32))
            orders = [dict(r) for r in conn.execute("""
                SELECT o.id, o.table_number, o.created_at, o.total,
                       f.food_rating, f.service_rating, f.comment
                FROM food_orders o LEFT JOIN order_feedback f ON f.order_id=o.id
                WHERE o.customer_id=? AND o.status='Served'
                ORDER BY (f.order_id IS NOT NULL), o.id DESC LIMIT 100
            """, (uid,))]
            for order in orders:
                order["dishes"] = [dict(d) for d in ordered_dishes(conn, order["id"])]
                if order["food_rating"] is not None:
                    order["ratings"] = {d["order_item_id"]: d["rating"] for d in conn.execute(
                        "SELECT order_item_id,rating FROM dish_feedback WHERE order_id=?", (order["id"],))}
        return render_template("customer_feedback.html", name=session.get("name", "Guest"),
                               avatar=session.get("avatar", "male"), orders=orders, error=error,
                               saved=request.args.get("saved") == "1",
                               already=request.args.get("already") == "1"), 200, {"Cache-Control": "no-store"}

    @app.get("/admin/feedback")
    @role_required("admin")
    def admin_feedback():
        with closing(get_db()) as conn:
            summary, dishes, reviews = feedback_report(conn)
        return render_template("feedback_dashboard.html", name=session["staff_name"],
                               summary=summary, dishes=dishes, reviews=reviews), 200, {"Cache-Control": "no-store"}
