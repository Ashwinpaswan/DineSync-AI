"""DineSync AI Phase 9: table-session billing and manual payment recording."""
import secrets
import time
from datetime import datetime, timedelta, timezone
from flask import abort, redirect, render_template, request, session, url_for

IST = timezone(timedelta(hours=5, minutes=30))
METHODS = ("Cash", "UPI", "Card")


def install_billing(app, get_db, role_required):
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS restaurant_bills (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                table_number INTEGER NOT NULL,
                dining_session TEXT NOT NULL,
                total INTEGER NOT NULL,
                payment_method TEXT NOT NULL,
                split_count INTEGER NOT NULL DEFAULT 1,
                paid_at INTEGER NOT NULL,
                cashier_id INTEGER NOT NULL,
                cashier_name TEXT NOT NULL,
                UNIQUE(table_number, dining_session)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS restaurant_bill_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                bill_id INTEGER NOT NULL,
                order_id INTEGER NOT NULL,
                food_name TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                price INTEGER NOT NULL
            )
        """)

    def format_time(timestamp):
        return datetime.fromtimestamp(timestamp, IST).strftime("%d %b %Y, %I:%M %p")

    def bill_items(conn, table, dining_session):
        return conn.execute("""
            SELECT i.order_id,i.food_name,i.quantity,i.price
            FROM food_order_items i
            JOIN food_orders o ON o.id=i.order_id
            WHERE o.table_number=? AND o.dining_session=?
            ORDER BY i.order_id,i.id
        """, (table, dining_session)).fetchall()

    @role_required("admin", "cashier")
    def billing_board():
        now = datetime.now(IST)
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
        with get_db() as conn:
            groups = conn.execute("""
                SELECT o.table_number, o.dining_session, COUNT(*) AS order_count,
                    SUM(o.total) AS total,
                    SUM(CASE WHEN o.status='Served' THEN 0 ELSE 1 END) AS remaining,
                    MAX(CASE WHEN t.active_session=o.dining_session THEN 1 ELSE 0 END) AS is_active
                FROM food_orders o
                LEFT JOIN dining_tables t ON t.number=o.table_number
                LEFT JOIN restaurant_bills b ON b.table_number=o.table_number
                    AND b.dining_session=o.dining_session
                WHERE b.id IS NULL
                GROUP BY o.table_number,o.dining_session
                ORDER BY remaining ASC, o.table_number ASC
            """).fetchall()
            bills = []
            for row in groups:
                data = dict(row)
                data["items"] = bill_items(conn, row["table_number"], row["dining_session"])
                bills.append(data)
            stats = conn.execute("""
                SELECT COUNT(*) AS count, COALESCE(SUM(total),0) AS revenue
                FROM restaurant_bills WHERE paid_at>=? AND paid_at<?
            """, (int(start.timestamp()), int(end.timestamp()))).fetchone()
            recent = []
            for row in conn.execute("SELECT * FROM restaurant_bills ORDER BY id DESC LIMIT 30"):
                r = dict(row)
                r["time_label"] = format_time(r["paid_at"])
                recent.append(r)
        return render_template("billing_dashboard.html", name=session["staff_name"],
                               bills=bills, stats=stats, recent=recent,
                               message=session.pop("bill_message", None))

    # Keep the existing cashier link and URL.
    app.view_functions["cashier_dashboard"] = billing_board

    def back(message):
        session["bill_message"] = message
        return redirect(url_for("cashier_dashboard"))

    @app.post("/cashier/settle")
    @role_required("admin", "cashier")
    def settle_bill():
        csrf = session.get("staff_csrf", "")
        if not csrf or not secrets.compare_digest(csrf, request.form.get("csrf_token", "")):
            abort(403)
        try:
            table = int(request.form.get("table_number", ""))
            expected_total = int(request.form.get("expected_total", ""))
            split = int(request.form.get("split_count", "1"))
        except (ValueError, TypeError):
            return back("Invalid billing details.")
        dining_session = request.form.get("dining_session", "")
        method = request.form.get("payment_method", "")
        if not (1 <= table <= 8 and 1 <= len(dining_session) <= 128
                and 1 <= split <= 20 and method in METHODS):
            return back("Invalid billing details.")
        if request.form.get("payment_confirmed") != "yes":
            return back("Confirm that payment has been received before settling.")

        with get_db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            old = conn.execute("""
                SELECT id FROM restaurant_bills WHERE table_number=? AND dining_session=?
            """, (table, dining_session)).fetchone()
            if old:
                return redirect(url_for("bill_receipt", bill_id=old["id"]))
            orders = conn.execute("""
                SELECT id,total,status FROM food_orders
                WHERE table_number=? AND dining_session=? ORDER BY id
            """, (table, dining_session)).fetchall()
            if not orders:
                return back("No orders found.")
            if any(o["status"] != "Served" for o in orders):
                return back("All orders must be served before settling the bill.")
            total = sum(o["total"] for o in orders)
            if total <= 0 or total != expected_total:
                return back("Bill amount changed. Review the latest bill and confirm again.")
            items = bill_items(conn, table, dining_session)
            if not items or sum(i["quantity"] * i["price"] for i in items) != total:
                return back("Order totals do not match. Check the order records.")
            cursor = conn.execute("""
                INSERT INTO restaurant_bills
                    (table_number,dining_session,total,payment_method,split_count,
                     paid_at,cashier_id,cashier_name)
                VALUES (?,?,?,?,?,?,?,?)
            """, (table, dining_session, total, method, split, int(time.time()),
                  session["staff_id"], session["staff_name"]))
            bill_id = cursor.lastrowid
            conn.executemany("""
                INSERT INTO restaurant_bill_items
                    (bill_id,order_id,food_name,quantity,price) VALUES (?,?,?,?,?)
            """, [(bill_id, i["order_id"], i["food_name"], i["quantity"], i["price"])
                  for i in items])
            # Release only this paid session, never a newer session on the same table.
            conn.execute("""
                UPDATE dining_tables SET active_session=NULL
                WHERE number=? AND active_session=?
            """, (table, dining_session))
        return redirect(url_for("bill_receipt", bill_id=bill_id))

    @app.get("/cashier/receipt/<int:bill_id>")
    @role_required("admin", "cashier")
    def bill_receipt(bill_id):
        with get_db() as conn:
            bill = conn.execute("SELECT * FROM restaurant_bills WHERE id=?", (bill_id,)).fetchone()
            if bill is None:
                abort(404)
            items = conn.execute("""
                SELECT * FROM restaurant_bill_items WHERE bill_id=? ORDER BY id
            """, (bill_id,)).fetchall()
        # Divide in paise so the displayed shares always add up to the exact bill.
        base, extra = divmod(bill["total"] * 100, bill["split_count"])
        shares = [f"{(base + (i < extra)) // 100}.{(base + (i < extra)) % 100:02d}"
                  for i in range(bill["split_count"])]
        return render_template("bill_receipt.html", bill=bill, items=items,
                               shares=shares, time_label=format_time(bill["paid_at"]))
