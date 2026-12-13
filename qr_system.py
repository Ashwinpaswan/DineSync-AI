"""Table QR module for DineSync AI (local development)."""
import os
import re
import secrets
from io import BytesIO
from urllib.parse import urlsplit

import qrcode
from flask import abort, redirect, render_template, request, send_file, session, url_for
from werkzeug.security import check_password_hash


def install_qr(app, get_db, role_required):
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS dining_tables (
                number INTEGER PRIMARY KEY CHECK(number BETWEEN 1 AND 8),
                qr_token TEXT NOT NULL UNIQUE,
                active_session TEXT
            )
        """)
        for number in range(1, 9):
            conn.execute(
                "INSERT OR IGNORE INTO dining_tables(number, qr_token) VALUES (?, ?)",
                (number, secrets.token_urlsafe(24)),
            )

    def get_table(number):
        with get_db() as conn:
            return conn.execute(
                "SELECT * FROM dining_tables WHERE number = ?", (number,)
            ).fetchone()

    def current_table():
        table = get_table(session.get("dining_table"))
        active = session.get("dining_session")
        if table and active and table["active_session"] == active:
            return table
        return None

    def base_url():
        raw = os.getenv("QR_BASE_URL", "").strip().rstrip("/")
        try:
            parsed = urlsplit(raw)
            if (parsed.scheme not in ("http", "https") or not parsed.hostname
                    or parsed.username or parsed.password or parsed.path
                    or parsed.query or parsed.fragment):
                return None
            return raw
        except ValueError:
            return None

    def valid_csrf(key):
        token = session.get(key, "")
        return bool(token) and secrets.compare_digest(
            token, request.form.get("csrf_token", "")
        )

    @app.route("/admin/tables")
    @role_required("admin")
    def admin_tables():
        with get_db() as conn:
            tables = conn.execute(
                "SELECT * FROM dining_tables ORDER BY number"
            ).fetchall()
        return render_template("admin/tables.html", name=session["staff_name"],
                               tables=tables, base_url=base_url())

    @app.route("/admin/tables/<int:number>/session", methods=["POST"])
    @role_required("admin")
    def change_table_session(number):
        if not valid_csrf("staff_csrf"):
            abort(403)
        action = request.form.get("action")
        if action not in ("open", "close"):
            abort(400)
        if get_table(number) is None:
            abort(404)
        with get_db() as conn:
            if action == "open":
                # Do not reset customers already seated at an active table.
                conn.execute("""
                    UPDATE dining_tables SET active_session=?
                    WHERE number=? AND active_session IS NULL
                """, (secrets.token_urlsafe(24), number))
            else:
                conn.execute(
                    "UPDATE dining_tables SET active_session=NULL WHERE number=?",
                    (number,),
                )
        return redirect(url_for("admin_tables"))

    @app.route("/admin/tables/<int:number>/qr")
    @role_required("admin")
    def table_qr(number):
        table = get_table(number)
        if table is None:
            abort(404)
        base = base_url()
        if not base:
            abort(400, "Set QR_BASE_URL in .env first.")
        link = base + url_for("scan_table", token=table["qr_token"])
        qr = qrcode.QRCode(box_size=8, border=4)
        qr.add_data(link)
        qr.make(fit=True)
        buffer = BytesIO()
        qr.make_image(fill_color="black", back_color="white").save(buffer, format="PNG")
        buffer.seek(0)
        response = send_file(buffer, mimetype="image/png",
                             as_attachment=request.args.get("download") == "1",
                             download_name=f"DineSync-Table-{number}.png")
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.route("/table/<token>")
    def scan_table(token):
        with get_db() as conn:
            table = conn.execute(
                "SELECT * FROM dining_tables WHERE qr_token=?", (token,)
            ).fetchone()
        if table is None:
            abort(404)
        if not table["active_session"]:
            return render_template("table_login.html", mode="closed",
                                   table=table["number"]), 403
        session.clear()
        session["dining_table"] = table["number"]
        session["dining_session"] = table["active_session"]
        session["table_csrf"] = secrets.token_urlsafe(32)
        return redirect(url_for("table_login"))

    @app.route("/table-login", methods=["GET", "POST"])
    def table_login():
        table = current_table()
        if table is None:
            return render_template("table_login.html", mode="scan"), 403
        if session.get("auth_type") == "email" and session.get("user_id"):
            return redirect(url_for("customer_table"))
        error = None
        if request.method == "POST":
            if not valid_csrf("table_csrf"):
                abort(403)
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            with get_db() as conn:
                user = conn.execute(
                    "SELECT * FROM users WHERE email=?", (email,)
                ).fetchone()
            if user and check_password_hash(user["password"], password):
                session.clear()
                session.update(user_id=user["id"], name=user["name"],
                               avatar=user["avatar"], auth_type="email",
                               dining_table=table["number"],
                               dining_session=table["active_session"],
                               table_csrf=secrets.token_urlsafe(32))
                return redirect(url_for("customer_table"))
            error = "Email or password is incorrect."
        return render_template("table_login.html", mode="login",
                               table=table["number"], error=error)

    @app.route("/customer/table")
    def customer_table():
        table = current_table()
        if table is None:
            return render_template("table_login.html", mode="scan"), 403
        if session.get("auth_type") != "email" or not session.get("user_id"):
            return redirect(url_for("table_login"))
        with get_db() as conn:
            user = conn.execute("SELECT name, avatar FROM users WHERE id=?",
                                (session["user_id"],)).fetchone()
        if user is None:
            session.clear()
            return redirect(url_for("table_login"))
        return render_template("table_login.html", mode="welcome",
                               table=table["number"], name=user["name"],
                               avatar=user["avatar"])

    @app.route("/customer/table/logout", methods=["POST"])
    def table_logout():
        if not valid_csrf("table_csrf"):
            abort(403)
        session.clear()
        return render_template("table_login.html", mode="scan")

    @app.before_request
    def keep_table_login_separate():
        # Existing email registration is reused, but its success redirect
        # to /login must return to the table-specific sign-in.
        if request.endpoint == "login" and session.get("dining_table"):
            return redirect(url_for("table_login"))
        if request.endpoint == "dashboard" and session.get("dining_table"):
            return redirect(url_for("customer_table"))
