"""Read-only live table status for the DineSync admin overview."""
from contextlib import closing
from flask import jsonify, request, session


def overview_table_snapshot(conn):
    rows = conn.execute(
        "SELECT number, active_session IS NOT NULL AND active_session != '' AS active "
        "FROM dining_tables ORDER BY number"
    ).fetchall()
    tables = [{"number": row["number"], "active": bool(row["active"])} for row in rows]
    active = sum(t["active"] for t in tables)
    return {"tables": tables, "active": active, "available": len(tables)-active,
            "total": len(tables)}


def install_overview(app, get_db, role_required):
    @app.context_processor
    def live_overview_context():
        if request.endpoint != "admin_dashboard" or session.get("staff_role") != "admin":
            return {}
        with closing(get_db()) as conn:
            return {"overview_tables": overview_table_snapshot(conn)}

    @app.get("/api/admin/overview-tables")
    @role_required("admin")
    def overview_table_status():
        with closing(get_db()) as conn:
            response = jsonify(overview_table_snapshot(conn))
        response.headers["Cache-Control"] = "no-store"
        return response
