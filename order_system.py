"""DineSync AI: kitchen, waiter and authenticated customer order tracking."""
import secrets
import time
from flask import abort, jsonify, redirect, render_template, request, session, url_for


def install_orders(app, get_db, role_required):
    # Add only a new column. Existing orders and menu items are preserved.
    with get_db() as conn:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(food_orders)")}
        if "estimated_ready_at" not in columns:
            conn.execute("ALTER TABLE food_orders ADD COLUMN estimated_ready_at INTEGER")

    def order_data(conn, where, params):
        rows = conn.execute(
            "SELECT id, table_number, total, status, instructions, created_at, "
            "estimated_ready_at FROM food_orders WHERE " + where +
            " ORDER BY id DESC LIMIT 100", params
        ).fetchall()
        result = []
        for row in rows:
            order = dict(row)
            items = conn.execute("""
                SELECT food_name, quantity, price,
                    COALESCE((SELECT MAX(prep_time) FROM food_menu
                              WHERE name = food_order_items.food_name), 15) AS prep
                FROM food_order_items WHERE order_id = ? ORDER BY id
            """, (row["id"],)).fetchall()
            order["items"] = [dict(item) for item in items]
            order["suggested_minutes"] = max(1, min(180, max(
                (item["prep"] for item in items), default=15)))
            result.append(order)
        return result

    def no_cache(data):
        response = jsonify(data)
        response.headers["Cache-Control"] = "no-store"
        return response

    def staff_board(mode):
        return render_template("live_orders.html", name=session["staff_name"], mode=mode)

    # Keep the existing routes, endpoint names and sidebar links intact.
    @role_required("admin", "kitchen")
    def kitchen_board():
        return staff_board("kitchen")

    @role_required("admin", "waiter")
    def waiter_board():
        return staff_board("waiter")

    app.view_functions["kitchen_dashboard"] = kitchen_board
    app.view_functions["waiter_dashboard"] = waiter_board

    @app.get("/api/staff/live-orders/<mode>")
    @role_required("admin", "kitchen", "waiter")
    def live_staff_orders(mode):
        if mode not in ("kitchen", "waiter"):
            abort(404)
        if session["staff_role"] not in ("admin", mode):
            abort(403)
        with get_db() as conn:
            if mode == "kitchen":
                data = order_data(conn, "status IN ('Pending','Preparing','Ready')", ())
            else:
                data = order_data(conn, "status IN ('Ready','Served')", ())
        return no_cache(data)

    @app.post("/api/staff/order/<int:order_id>/status")
    @role_required("admin", "kitchen", "waiter")
    def change_order_status(order_id):
        supplied = request.headers.get("X-CSRF-Token", "")
        token = session.get("staff_csrf", "")
        if not token or not secrets.compare_digest(token, supplied):
            abort(403)
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify(error="Invalid request."), 400
        target = payload.get("status")
        transitions = {
            "Preparing": ("Pending", "kitchen"),
            "Ready": ("Preparing", "kitchen"),
            "Served": ("Ready", "waiter"),
        }
        if not isinstance(target, str) or target not in transitions:
            return jsonify(error="Invalid status."), 400
        previous, required = transitions[target]
        if session["staff_role"] not in ("admin", required):
            abort(403)

        minutes = payload.get("minutes")
        if target == "Preparing":
            if type(minutes) is not int or not 1 <= minutes <= 180:
                return jsonify(error="Enter preparation time between 1 and 180 minutes."), 400
        with get_db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if target == "Preparing":
                cursor = conn.execute("""
                    UPDATE food_orders SET status=?, estimated_ready_at=?
                    WHERE id=? AND status=?
                """, (target, int(time.time()) + minutes * 60, order_id, previous))
            else:
                cursor = conn.execute("""
                    UPDATE food_orders SET status=? WHERE id=? AND status=?
                """, (target, order_id, previous))
            if cursor.rowcount != 1:
                return jsonify(error="Order changed. Please refresh and try again."), 409
        return no_cache({"ok": True, "status": target})

    def valid_customer(conn):
        if session.get("auth_type") != "email" or not session.get("dining_session"):
            return False
        row = conn.execute("""
            SELECT number FROM dining_tables WHERE number=? AND active_session=?
        """, (session.get("dining_table"), session.get("dining_session"))).fetchone()
        user = conn.execute("SELECT id FROM users WHERE id=?",
                            (session.get("user_id"),)).fetchone()
        return bool(row and user)

    @app.get("/customer/track-orders")
    def track_orders():
        with get_db() as conn:
            if not valid_customer(conn):
                return redirect(url_for("table_login"))
        return render_template("track_orders.html", name=session["name"],
                               avatar=session.get("avatar", "male"),
                               table=session["dining_table"])

    @app.get("/api/customer/live-orders")
    def live_customer_orders():
        with get_db() as conn:
            if not valid_customer(conn):
                abort(403)
            data = order_data(conn, "customer_id=? AND table_number=? AND dining_session=?",
                              (session["user_id"], session["dining_table"],
                               session["dining_session"]))
        return no_cache(data)
