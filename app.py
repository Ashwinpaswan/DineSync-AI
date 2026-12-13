from flask import Flask, render_template, request, redirect, url_for, session
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv
from pathlib import Path

import sqlite3
import secrets
import os
import re
import time


# =====================================
# APPLICATION CONFIGURATION
# =====================================

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")

app = Flask(__name__)

app.secret_key = os.getenv("SECRET_KEY") or secrets.token_hex(32)

DB = BASE_DIR / "restaurant.db"


# =====================================
# DATABASE CONNECTION
# =====================================

def get_db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():

    with get_db() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                avatar TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS mobile_users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phone TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                avatar TEXT NOT NULL
            )
        """)


init_db()


# Temporary OTP storage

otp_store = {}


# =====================================
# HOME PAGE
# =====================================

@app.route("/")
def home():

    return render_template("index.html")


# =====================================
# EMAIL REGISTRATION
# =====================================

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        avatar = request.form.get("avatar", "")

        if not name or not email or len(password) < 8:

            return render_template(
                "register.html",
                error="Enter valid details and an 8-character password."
            )

        if avatar not in ["male", "female"]:

            return render_template(
                "register.html",
                error="Please select an avatar."
            )

        try:

            with get_db() as conn:

                conn.execute("""
                    INSERT INTO users
                    (name, email, password, avatar)
                    VALUES (?, ?, ?, ?)
                """, (
                    name,
                    email,
                    generate_password_hash(password),
                    avatar
                ))

            return redirect(url_for("login"))

        except sqlite3.IntegrityError:

            return render_template(
                "register.html",
                error="Email already registered!"
            )

    return render_template("register.html")


# =====================================
# EMAIL LOGIN
# =====================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        with get_db() as conn:

            user = conn.execute(
                "SELECT * FROM users WHERE email = ?",
                (email,)
            ).fetchone()

        if user and check_password_hash(user["password"], password):

            session.clear()

            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["avatar"] = user["avatar"]
            session["auth_type"] = "email"

            return redirect(url_for("dashboard"))

        return render_template(
            "login.html",
            error="Invalid email or password!"
        )

    return render_template("login.html")


# =====================================
# MOBILE NUMBER LOGIN
# =====================================

@app.route("/mobile-login", methods=["GET", "POST"])
def mobile_login():

    if request.method == "POST":

        phone = request.form.get("phone", "").strip()

        # Validate Indian mobile number

        if not re.fullmatch(r"[6-9][0-9]{9}", phone):

            return render_template(
                "otp.html",
                step="phone",
                error="Enter a valid 10-digit mobile number."
            )

        # Check development mode

        if os.getenv("OTP_MODE") != "development":

            return "SMS service is not configured.", 503

        # Check resend limit

        old_otp = otp_store.get(phone)

        if old_otp and time.time() - old_otp["created"] < 60:

            return render_template(
                "otp.html",
                step="phone",
                error="Please wait 60 seconds before requesting another OTP."
            )

        # Generate random 6-digit OTP

        otp = str(secrets.randbelow(900000) + 100000)

        challenge = secrets.token_hex(32)

        otp_store[phone] = {
            "otp": otp,
            "challenge": challenge,
            "created": time.time(),
            "expires": time.time() + 300,
            "attempts": 0
        }

        session.clear()

        session["pending_phone"] = phone
        session["otp_challenge"] = challenge

        # Display OTP in VS Code terminal

        print("\n==========================", flush=True)
        print("DINESYNC AI - TEST OTP", flush=True)
        print("Mobile:", phone, flush=True)
        print("OTP:", otp, flush=True)
        print("==========================\n", flush=True)

        return redirect(url_for("verify_otp"))

    return render_template(
        "otp.html",
        step="phone"
    )


# =====================================
# OTP VERIFICATION
# =====================================

@app.route("/verify-otp", methods=["GET", "POST"])
def verify_otp():

    phone = session.get("pending_phone")

    if not phone:

        return redirect(url_for("mobile_login"))

    if request.method == "POST":

        entered_otp = request.form.get("otp", "").strip()

        record = otp_store.get(phone)

        # Check OTP expiration

        if not record or time.time() > record["expires"]:

            otp_store.pop(phone, None)

            return render_template(
                "otp.html",
                step="verify",
                phone=phone,
                error="OTP expired. Request a new OTP."
            )

        # Check OTP belongs to current login session

        if not secrets.compare_digest(
            session.get("otp_challenge", ""),
            record["challenge"]
        ):

            return redirect(url_for("mobile_login"))

        # Maximum 5 verification attempts

        if record["attempts"] >= 5:

            return render_template(
                "otp.html",
                step="verify",
                phone=phone,
                error="Too many attempts. Request a new OTP."
            )

        record["attempts"] += 1

        # Validate OTP

        if not re.fullmatch(r"[0-9]{6}", entered_otp) or not secrets.compare_digest(
            entered_otp, record["otp"]
        ):

            return render_template(
                "otp.html",
                step="verify",
                phone=phone,
                error="Incorrect OTP. Please try again."
            )

        # Remove OTP after successful verification

        otp_store.pop(phone, None)

        # Check existing mobile user

        with get_db() as conn:

            user = conn.execute(
                "SELECT * FROM mobile_users WHERE phone = ?",
                (phone,)
            ).fetchone()

        session.clear()

        # Existing user: Direct dashboard

        if user:

            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["avatar"] = user["avatar"]
            session["auth_type"] = "mobile"

            return redirect(url_for("dashboard"))

        # New user: Complete profile

        session["verified_phone"] = phone
        session["verified_at"] = time.time()

        return redirect(url_for("complete_profile"))

    return render_template(
        "otp.html",
        step="verify",
        phone=phone
    )


# =====================================
# NEW MOBILE USER PROFILE
# =====================================

@app.route("/complete-profile", methods=["GET", "POST"])
def complete_profile():

    phone = session.get("verified_phone")
    verified_at = session.get("verified_at", 0)

    if not phone or time.time() - verified_at > 600:

        return redirect(url_for("mobile_login"))

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        avatar = request.form.get("avatar", "")

        if not name or len(name) > 100:

            return render_template(
                "profile.html",
                error="Enter a valid name."
            )

        if avatar not in ["male", "female"]:

            return render_template(
                "profile.html",
                error="Select your character."
            )

        try:

            with get_db() as conn:

                cursor = conn.execute("""
                    INSERT INTO mobile_users
                    (phone, name, avatar)
                    VALUES (?, ?, ?)
                """, (
                    phone,
                    name,
                    avatar
                ))

                user_id = cursor.lastrowid

        except sqlite3.IntegrityError:

            session.clear()

            return redirect(url_for("mobile_login"))

        session.clear()

        session["user_id"] = user_id
        session["name"] = name
        session["avatar"] = avatar
        session["auth_type"] = "mobile"

        return redirect(url_for("dashboard"))

    return render_template("profile.html")


# =====================================
# PERSONALIZED DASHBOARD
# =====================================

@app.route("/dashboard")
def dashboard():

    if "user_id" not in session:

        return redirect(url_for("mobile_login"))

    return render_template(
        "dashboard.html",
        name=session["name"],
        avatar=session["avatar"]
    )


# =====================================
# LOGOUT
# =====================================

@app.route("/logout", methods=["POST"])
def logout():

    auth_type = session.get("auth_type")

    session.clear()

    if auth_type == "email":

        return redirect(url_for("login"))

    return redirect(url_for("mobile_login"))


# =====================================
# STAFF AND ADMIN MANAGEMENT
# =====================================

from functools import wraps
from flask import abort
import click


# =====================================
# STAFF DATABASE
# =====================================

def init_staff_db():

    with get_db() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS staff (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                role TEXT NOT NULL CHECK (
                    role IN ('admin', 'kitchen', 'waiter', 'cashier')
                )
            )
        """)


init_staff_db()


# =====================================
# CREATE FIRST ADMIN ACCOUNT
# =====================================

@app.cli.command("create-admin")
def create_admin():

    name = click.prompt("Admin name")
    email = click.prompt("Admin email").strip().lower()

    password = click.prompt(
        "Admin password",
        hide_input=True,
        confirmation_prompt=True
    )

    if len(password) < 8:
        click.echo("Password must contain at least 8 characters.")
        return

    try:

        with get_db() as conn:

            conn.execute("""
                INSERT INTO staff
                (name, email, password, role)
                VALUES (?, ?, ?, ?)
            """, (
                name,
                email,
                generate_password_hash(password),
                "admin"
            ))

        click.echo("Admin account created successfully!")

    except sqlite3.IntegrityError:

        click.echo("Email already exists.")


# =====================================
# ROLE BASED SECURITY
# =====================================

def role_required(*roles):

    def decorator(function):

        @wraps(function)
        def wrapper(*args, **kwargs):

            staff_id = session.get("staff_id")

            if not staff_id:
                return redirect(url_for("staff_login"))

            with get_db() as conn:

                staff = conn.execute(
                    "SELECT * FROM staff WHERE id = ?",
                    (staff_id,)
                ).fetchone()

            if not staff:

                session.clear()

                return redirect(url_for("staff_login"))

            if staff["role"] not in roles:

                abort(403)

            session["staff_name"] = staff["name"]
            session["staff_role"] = staff["role"]

            return function(*args, **kwargs)

        return wrapper

    return decorator


# =====================================
# STAFF LOGIN
# =====================================

@app.route("/staff/login", methods=["GET", "POST"])
def staff_login():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        with get_db() as conn:

            staff = conn.execute(
                "SELECT * FROM staff WHERE email = ?",
                (email,)
            ).fetchone()

        if staff and check_password_hash(
            staff["password"], password
        ):

            session.clear()

            session["staff_id"] = staff["id"]
            session["staff_name"] = staff["name"]
            session["staff_role"] = staff["role"]

            session["staff_csrf"] = secrets.token_hex(32)

            dashboards = {
                "admin": "admin_dashboard",
                "kitchen": "kitchen_dashboard",
                "waiter": "waiter_dashboard",
                "cashier": "cashier_dashboard"
            }

            return redirect(
                url_for(dashboards[staff["role"]])
            )

        return render_template(
            "staff/login.html",
            error="Invalid email or password."
        )

    return render_template("staff/login.html")


# =====================================
# ADMIN DASHBOARD
# =====================================

@app.route("/admin/dashboard")
@role_required("admin")
def admin_dashboard():

    with get_db() as conn:

        staff_members = conn.execute(
            "SELECT id, name, email, role FROM staff"
        ).fetchall()

        customer_count = conn.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]

        mobile_count = conn.execute(
            "SELECT COUNT(*) FROM mobile_users"
        ).fetchone()[0]

    return render_template(
        "admin/dashboard.html",
        name=session["staff_name"],
        staff_members=staff_members,
        staff_count=len(staff_members),
        customer_count=customer_count + mobile_count,
        message=session.pop("staff_message", None)
    )


# =====================================
# ADD STAFF ACCOUNT
# =====================================

@app.route("/admin/add-staff", methods=["POST"])
@role_required("admin")
def add_staff():

    token = request.form.get("csrf_token", "")

    if not session.get("staff_csrf") or not secrets.compare_digest(
        token, session["staff_csrf"]
    ):
        abort(403)

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    role = request.form.get("role", "")

    if (
        not name
        or len(name) > 100
        or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
        or len(password) < 8
        or role not in ["kitchen", "waiter", "cashier"]
    ):

        session["staff_message"] = "Please enter valid staff details."

        return redirect(url_for("admin_dashboard"))

    try:

        with get_db() as conn:

            conn.execute("""
                INSERT INTO staff
                (name, email, password, role)
                VALUES (?, ?, ?, ?)
            """, (
                name,
                email,
                generate_password_hash(password),
                role
            ))

        session["staff_message"] = "Staff account created successfully!"

    except sqlite3.IntegrityError:

        session["staff_message"] = "This email is already registered."

    return redirect(url_for("admin_dashboard"))


# =====================================
# KITCHEN DASHBOARD
# =====================================

@app.route("/kitchen/dashboard")
@role_required("admin", "kitchen")
def kitchen_dashboard():

    return render_template(
        "kitchen/dashboard.html",
        name=session["staff_name"]
    )


# =====================================
# WAITER DASHBOARD
# =====================================

@app.route("/waiter/dashboard")
@role_required("admin", "waiter")
def waiter_dashboard():

    return render_template(
        "waiter/dashboard.html",
        name=session["staff_name"]
    )


# =====================================
# CASHIER DASHBOARD
# =====================================

@app.route("/cashier/dashboard")
@role_required("admin", "cashier")
def cashier_dashboard():

    return render_template(
        "cashier/dashboard.html",
        name=session["staff_name"]
    )


# =====================================
# STAFF LOGOUT
# =====================================

@app.route("/staff/logout", methods=["POST"])
def staff_logout():

    token = request.form.get("csrf_token", "")

    if not session.get("staff_csrf") or not secrets.compare_digest(
        token, session["staff_csrf"]
    ):
        abort(403)

    session.clear()

    return redirect(url_for("staff_login"))


# =====================================
# ACCESS DENIED
# =====================================

@app.errorhandler(403)
def access_denied(error):

    return """
    <div style="font-family:Arial;text-align:center;padding:100px">
        <h1>403 - Access Denied</h1>
        <p>You do not have permission to access this panel.</p>
        <a href="/staff/login">Back to Staff Login</a>
    </div>
    """, 403


from qr_system import install_qr

install_qr(app, get_db, role_required)

from menu_system import install_menu

install_menu(app, get_db, role_required)

from order_system import install_orders

install_orders(app, get_db, role_required)

from billing_system import install_billing

install_billing(app, get_db, role_required)

from analytics_system import install_analytics

install_analytics(app, get_db, role_required)

from recommendation_system import install_recommendations

install_recommendations(app, get_db)

from inventory_system import install_inventory

install_inventory(app, get_db, role_required)



from feedback_system import install_feedback

install_feedback(app, get_db, role_required)


from overview_system import install_overview

install_overview(app, get_db, role_required)


from forecast_system import install_forecast

install_forecast(app, get_db, role_required)


from security_system import install_security
install_security(app, get_db, role_required)


if __name__ == "__main__":

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False
    )