"""DineSync AI Phase 10: read-only admin analytics and CSV bill reports."""
import csv
from contextlib import closing
from datetime import datetime, timedelta, timezone
from io import StringIO

from flask import Response, render_template, request, session

IST = timezone(timedelta(hours=5, minutes=30))
PERIODS = (1, 7, 30)


def reporting_window(days, now=None):
    if days not in PERIODS:
        days = 7
    now = (now or datetime.now(IST)).astimezone(IST)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start = today - timedelta(days=days - 1)
    return start, today + timedelta(days=1)


def money(value):
    return f"₹{int(value):,}"


def get_report(conn, days, now=None):
    """Report paid revenue by payment time, and orders by placement time."""
    if days not in PERIODS:
        days = 7
    start, end = reporting_window(days, now)
    paid_range = (int(start.timestamp()), int(end.timestamp()))
    order_range = tuple(
        d.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        for d in (start, end)
    )
    bills = [dict(row) for row in conn.execute("""
        SELECT id, table_number, total, payment_method, paid_at
        FROM restaurant_bills WHERE paid_at>=? AND paid_at<?
        ORDER BY paid_at DESC, id DESC
    """, paid_range)]
    order_rows = conn.execute("""
        SELECT status, COUNT(*) AS count
        FROM food_orders WHERE created_at>=? AND created_at<?
        GROUP BY status
    """, order_range).fetchall()
    orders = sum(row["count"] for row in order_rows)
    status_map = {row["status"]: row["count"] for row in order_rows}
    statuses = [
        {"name": label, "count": status_map.pop(label, 0)}
        for label in ("Pending", "Preparing", "Ready", "Served")
    ]
    if status_map:
        statuses.append({"name": "Other", "count": sum(status_map.values())})

    dishes = [dict(row) for row in conn.execute("""
        SELECT i.food_name, SUM(i.quantity) AS quantity,
               SUM(i.quantity*i.price) AS revenue
        FROM restaurant_bill_items i JOIN restaurant_bills b ON b.id=i.bill_id
        WHERE b.paid_at>=? AND b.paid_at<?
        GROUP BY i.food_name
        ORDER BY quantity DESC, revenue DESC, i.food_name ASC
        LIMIT 8
    """, paid_range)]
    peak_qty = max((d["quantity"] for d in dishes), default=0)
    for dish in dishes:
        dish["percent"] = round(dish["quantity"] * 100 / peak_qty, 1) if peak_qty else 0

    # Current table occupancy is independent of selected report period.
    tables = [
        {"number": row["number"], "active": bool(row["active_session"]),
         "bills": 0, "revenue": 0}
        for row in conn.execute("SELECT number,active_session FROM dining_tables ORDER BY number")
    ]
    table_map = {t["number"]: t for t in tables}
    revenue = sum(b["total"] for b in bills)
    unpaid = conn.execute("""
        SELECT COALESCE(SUM(o.total),0) AS amount, COUNT(*) AS count
        FROM food_orders o
        WHERE NOT EXISTS (
            SELECT 1 FROM restaurant_bills b
            WHERE b.table_number=o.table_number AND b.dining_session=o.dining_session
        )
    """).fetchone()

    hourly = days == 1
    count = 24 if hourly else days
    buckets = [{
        "label": (start + (timedelta(hours=i) if hourly else timedelta(days=i))).strftime(
            "%I %p" if hourly else "%d %b"),
        "amount": 0
    } for i in range(count)]
    methods = {name: {"name": name, "amount": 0, "count": 0}
               for name in ("Cash", "UPI", "Card", "Other")}
    for b in bills:
        local = datetime.fromtimestamp(b["paid_at"], IST)
        idx = local.hour if hourly else (local.date() - start.date()).days
        buckets[idx]["amount"] += b["total"]
        method = methods.get(b["payment_method"], methods["Other"])
        method["count"] += 1
        method["amount"] += b["total"]
        table = table_map.get(b["table_number"])
        if table is not None:
            table["bills"] += 1
            table["revenue"] += b["total"]
        b["time_label"] = local.strftime("%d %b %Y, %I:%M %p")

    peak = max((b["amount"] for b in buckets), default=0)
    for bucket in buckets:
        bucket["percent"] = round(bucket["amount"] * 100 / peak, 1) if peak else 0
    payment_mix = [m for name, m in methods.items() if name != "Other" or m["count"]]
    for m in payment_mix:
        m["percent"] = round(m["amount"] * 100 / revenue, 1) if revenue else 0

    return {
        "days": days, "range_label": f"{start:%d %b %Y} – {end-timedelta(days=1):%d %b %Y}",
        "revenue": revenue, "bill_count": len(bills),
        "average_bill": round(revenue / len(bills)) if bills else 0,
        "orders": orders, "statuses": statuses,
        "unpaid_amount": unpaid["amount"], "unpaid_orders": unpaid["count"],
        "tables": tables, "active_tables": sum(t["active"] for t in tables),
        "dishes": dishes, "buckets": buckets, "hourly": hourly,
        "payments": payment_mix, "bills": bills,
    }


def install_analytics(app, get_db, role_required):
    """Register endpoints after install_billing. No database migrations or writes."""
    def selected_days():
        days = request.args.get("days", default=7, type=int)
        return days if days in PERIODS else 7

    @app.get("/admin/analytics")
    @role_required("admin")
    def admin_analytics():
        with closing(get_db()) as conn:
            conn.execute("BEGIN")
            report = get_report(conn, selected_days())
        return Response(
            render_template("analytics_dashboard.html", name=session["staff_name"],
                            r=report, money=money),
            headers={"Cache-Control": "no-store"},
            mimetype="text/html",
        )

    @app.get("/admin/analytics/export")
    @role_required("admin")
    def export_analytics():
        days = selected_days()
        start, end = reporting_window(days)
        with closing(get_db()) as conn:
            rows = conn.execute("""
                SELECT id, table_number, total, payment_method, paid_at
                FROM restaurant_bills WHERE paid_at>=? AND paid_at<?
                ORDER BY paid_at DESC, id DESC
            """, (int(start.timestamp()), int(end.timestamp()))).fetchall()
        buffer = StringIO(newline="")
        writer = csv.writer(buffer)
        writer.writerow(["Receipt ID", "Table", "Recorded revenue (INR)",
                         "Payment method", "Payment time (IST)"])
        for row in rows:
            method = row["payment_method"]
            if method not in ("Cash", "UPI", "Card"):
                method = "Other"
            writer.writerow([
                row["id"], row["table_number"], row["total"], method,
                datetime.fromtimestamp(row["paid_at"], IST).strftime("%Y-%m-%d %H:%M:%S"),
            ])
        return Response("\ufeff" + buffer.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="DineSync_Bills_{days}days.csv"',
                                 "Cache-Control": "no-store"})

    @app.context_processor
    def overview_analytics():
        # Only populate totals on the authenticated admin overview. Keep the
        # existing admin_dashboard route, staff management and template intact.
        if request.endpoint != "admin_dashboard" or session.get("staff_role") != "admin":
            return {}
        with closing(get_db()) as conn:
            total_revenue = conn.execute(
                "SELECT COALESCE(SUM(total),0) FROM restaurant_bills"
            ).fetchone()[0]
            total_orders = conn.execute("SELECT COUNT(*) FROM food_orders").fetchone()[0]
        return {"analytics_revenue": money(total_revenue),
                "analytics_orders": total_orders}
