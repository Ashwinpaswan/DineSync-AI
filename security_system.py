"""DineSync AI Phase 17: local security hardening and SQLite snapshots."""
import argparse
import hashlib
import hmac
import os
import re
import secrets
import shutil
import sqlite3
import socket
import tempfile
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
DB = ROOT / "restaurant.db"
BACKUPS = ROOT / "backups"
KEY = ROOT / ".dinesync_session_key"
IST = timezone(timedelta(hours=5, minutes=30))
BACKUP_NAME = re.compile(r"restaurant_\d{8}_\d{6}_\d{6}_[a-f0-9]{8}\.db")
CORE = {"users", "mobile_users", "staff", "dining_tables", "food_menu", "food_orders",
        "food_order_items", "restaurant_bills", "restaurant_bill_items",
        "inventory_ingredients", "inventory_recipes", "inventory_movements",
        "order_feedback", "dish_feedback"}
WINDOW = 600
ACCOUNT_LIMIT = 10
IP_LIMIT = 60
SESSION_SECONDS = 8 * 3600


def private_dir(directory):
    if directory.is_symlink():
        raise ValueError("Backup directory cannot be a symbolic link.")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not directory.is_dir():
        raise ValueError("Backup directory is not a directory.")


def read_only(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Database file does not exist or is not a regular file.")
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)


def validate_db(conn, expected=None):
    results = conn.execute("PRAGMA quick_check").fetchall()
    if len(results) != 1 or results[0][0] != "ok":
        raise ValueError("SQLite integrity check failed.")
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not CORE <= names:
        raise ValueError("This is not a compatible DineSync restaurant database.")
    if expected:
        for table, columns in expected.items():
            if table not in names or not columns <= table_columns(conn, table):
                raise ValueError("Backup schema is older or incompatible: " + table)


def table_columns(conn, table):
    quoted = '"' + table.replace('"', '""') + '"'
    return {r[1] for r in conn.execute("PRAGMA table_info(" + quoted + ")")}


def required_schema(conn):
    return {r[0]: table_columns(conn, r[0]) for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        if r[0] != "security_login_limits"}


def copy_database(source, destination):
    deadline = time.monotonic() + 45

    def progress(status, remaining, total):
        if time.monotonic() > deadline and remaining:
            raise TimeoutError("Database snapshot timed out; try again when writes are quiet.")

    source.backup(destination, pages=128, progress=progress, sleep=0.1)


def require_server_stopped():
    # Safety check for this project's configured local development port.
    try:
        with socket.create_connection(("127.0.0.1", 5000), timeout=0.5):
            pass
    except OSError:
        return
    raise ValueError("Port 5000 is still listening. Stop Flask before continuing.")


def make_backup(database=None, directory=None):
    """SQLite online backup API includes committed WAL content, unlike file copying."""
    database = Path(DB if database is None else database)
    directory = Path(BACKUPS if directory is None else directory)
    private_dir(directory)
    stamp = datetime.now(IST).strftime("%Y%m%d_%H%M%S_%f")
    name = f"restaurant_{stamp}_{secrets.token_hex(4)}.db"
    fd, temp_name = tempfile.mkstemp(prefix=".snapshot_", suffix=".tmp", dir=directory)
    os.close(fd)
    temp = Path(temp_name)
    target = directory / name
    try:
        with closing(read_only(database)) as source, closing(sqlite3.connect(temp, timeout=15)) as dest:
            copy_database(source, dest)
            dest.execute("PRAGMA journal_mode=DELETE")
            validate_db(dest)
        os.replace(temp, target)
        return target
    finally:
        temp.unlink(missing_ok=True)


def backup_path(name, directory=None):
    if not BACKUP_NAME.fullmatch(name or ""):
        raise ValueError("Invalid backup filename.")
    directory = Path(BACKUPS if directory is None else directory)
    if directory.is_symlink():
        raise ValueError("Invalid backup directory.")
    path = directory / name
    if path.is_symlink() or not path.is_file():
        raise ValueError("Backup not found.")
    return path


def list_backups(directory=None):
    directory = Path(BACKUPS if directory is None else directory)
    private_dir(directory)
    rows = []
    for path in directory.iterdir():
        if path.is_symlink() or not path.is_file() or not BACKUP_NAME.fullmatch(path.name):
            continue
        try:
            stamp = datetime.strptime(path.name[11:33], "%Y%m%d_%H%M%S_%f").replace(tzinfo=IST)
        except ValueError:
            continue
        stat = path.stat()
        rows.append(dict(name=path.name, time=stamp.strftime("%d %b %Y, %I:%M:%S %p"),
                         size=f"{stat.st_size/1024:.1f} KB", stamp=stamp))
    return sorted(rows, key=lambda r: r["stamp"], reverse=True)


def current_schema():
    if DB.is_symlink():
        raise ValueError("Unsafe live database path.")
    try:
        with closing(read_only(DB)) as current:
            validate_db(current)
            return required_schema(current)
    except ValueError:
        # A lost or corrupt DB must not prevent verifying a known snapshot.
        return None
    except sqlite3.DatabaseError as exc:
        # Busy/locked/permission errors must stop recovery, not be mistaken for corruption.
        code = getattr(exc, "sqlite_errorcode", 0) & 0xff
        if code in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
            return None
        raise


def verify_backup(name):
    path = backup_path(name)
    with closing(read_only(path)) as src:
        validate_db(src, current_schema())
    return path


def write_key(path):
    path = Path(path)
    fd, temp_name = tempfile.mkstemp(prefix=".key_", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as handle:
            handle.write(secrets.token_hex(32) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    finally:
        Path(temp_name).unlink(missing_ok=True)


def restore_backup(name):
    """Offline only; caller must stop Flask and close any other SQLite writers."""
    require_server_stopped()
    src_path = verify_backup(name)
    healthy = current_schema() is not None
    if healthy:
        safety = make_backup()
        print("Pre-restore safety backup:", safety.name, flush=True)
        write_key(KEY)
        with closing(read_only(src_path)) as src, closing(sqlite3.connect(DB, timeout=15)) as dst:
            copy_database(src, dst)
            validate_db(dst)
    else:
        # Recover a missing/corrupt database through a clean, verified staged copy.
        # Preserve any damaged DB and sidecars before replacing them.
        files = [DB] + [Path(str(DB) + suffix) for suffix in ("-wal", "-shm", "-journal")]
        for path in files:
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise ValueError("Unsafe existing database or sidecar path.")
        existing = [path for path in files if path.exists()]
        archive = BACKUPS / ("recovery_original_" + datetime.now(IST).strftime("%Y%m%d_%H%M%S_%f"))
        if existing:
            archive.mkdir(mode=0o700)
            for path in existing:
                shutil.copy2(path, archive / path.name)
            print("Original damaged database files preserved:", archive.name, flush=True)
        staged = make_backup(src_path)
        removed = []
        try:
            write_key(KEY)
            for path in existing:
                if path != DB:
                    path.unlink()
                    removed.append(path)
            os.replace(staged, DB)
        except Exception:
            for path in removed:
                shutil.copy2(archive / path.name, path)
            raise
        finally:
            staged.unlink(missing_ok=True)
    print("RESTORE COMPLETE. Login again after starting Flask.")


def canonical_origin(value):
    try:
        url = urlsplit(value)
        if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password:
            return None
        return (url.scheme, url.hostname.lower(), url.port or (443 if url.scheme == "https" else 80))
    except (ValueError, TypeError):
        return None


def same_origin(headers, host_url):
    # Modern browser form/fetch requests provide Origin, Referer or Fetch Metadata.
    if headers.get("Sec-Fetch-Site") == "cross-site":
        return False
    target = canonical_origin(host_url)
    if not target:
        return False
    if headers.get("Origin"):
        return canonical_origin(headers["Origin"]) == target
    if headers.get("Referer"):
        return canonical_origin(headers["Referer"]) == target
    return headers.get("Sec-Fetch-Site") == "same-origin"


def reserve_attempt(conn, keys, now):
    """Atomic fixed-window limits for each account and source IP."""
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM security_login_limits WHERE expires <= ?", (now,))
        waits = []
        for key, limit in keys:
            row = conn.execute("SELECT count,expires FROM security_login_limits WHERE key=?", (key,)).fetchone()
            if row and row[0] >= limit:
                waits.append(row[1] - now)
        if waits:
            return max(waits)
        for key, _ in keys:
            conn.execute("""INSERT INTO security_login_limits(key,count,expires) VALUES(?,1,?)
                            ON CONFLICT(key) DO UPDATE SET count=count+1""", (key, now + WINDOW))
    return 0


def install_security(app, get_db, role_required):
    from flask import abort, g, make_response, redirect, render_template, request, send_file, session, url_for

    if KEY.is_symlink() or not KEY.is_file():
        raise RuntimeError("Phase 17 session key missing. Run the installer from the project directory.")
    secret = KEY.read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[a-f0-9]{64}", secret):
        raise RuntimeError("Invalid Phase 17 session key. Do not share the key.")
    app.secret_key = secret
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      SESSION_COOKIE_SECURE=os.getenv("DINESYNC_HTTPS") == "1",
                      SESSION_COOKIE_DOMAIN=None,
                      SESSION_COOKIE_NAME="dinesync_session",
                      PERMANENT_SESSION_LIFETIME=timedelta(seconds=SESSION_SECONDS),
                      SESSION_REFRESH_EACH_REQUEST=False)
    if app.config.get("MAX_CONTENT_LENGTH") is None:
        app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
    with closing(get_db()) as conn, conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS security_login_limits(
                    key TEXT PRIMARY KEY,count INTEGER NOT NULL,expires INTEGER NOT NULL)""")
    private_dir(BACKUPS)

    def digest(value):
        return hmac.new(secret.encode("ascii"), value.encode("utf-8"), hashlib.sha256).hexdigest()

    @app.before_request
    def protect_requests():
        if request.endpoint == "static":
            return None
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if not same_origin(request.headers, request.host_url):
                abort(403, "Cross-origin request blocked.")
        # Never permit the printed development OTP on the HTTPS deployment setting.
        if (app.config["SESSION_COOKIE_SECURE"] and os.getenv("OTP_MODE") == "development"
                and request.endpoint in ("mobile_login", "verify_otp", "complete_profile")):
            return "Mobile OTP service is not configured for production. Use email login.", 503
        is_staff = bool(session.get("staff_id"))
        authenticated = is_staff or bool(session.get("user_id"))
        now = int(time.time())
        if authenticated:
            issued = session.get("_security_issued")
            if not isinstance(issued, int) or now - issued >= SESSION_SECONDS or issued > now + 60:
                session.clear()
                if request.endpoint not in ("login", "staff_login", "mobile_login", "table_login", "scan_table"):
                    return redirect(url_for("staff_login" if is_staff else "login"))
        if request.method == "POST" and request.endpoint in ("login", "staff_login", "table_login",
                                                               "mobile_login", "verify_otp", "register"):
            endpoint = request.endpoint
            group = "staff" if endpoint == "staff_login" else "customer"
            identity = request.form.get("email", "").strip().lower()[:254]
            if endpoint in ("mobile_login", "verify_otp"):
                identity = (request.form.get("phone") or session.get("pending_phone") or "")[:32]
            ip = request.remote_addr or "unknown"  # Never trust unconfigured forwarding headers.
            account_key = digest(group + ":account:" + identity)
            ip_key = digest(group + ":ip:" + ip)
            with closing(get_db()) as conn:
                retry = reserve_attempt(conn, [(account_key, ACCOUNT_LIMIT), (ip_key, IP_LIMIT)], now)
            if retry:
                result = make_response("Too many attempts. Please try again in a few minutes.", 429)
                result.headers["Retry-After"] = str(retry)
                return result
            g.security_account_key = account_key
            g.security_login_attempt = endpoint
        return None

    @app.after_request
    def protect_response(response):
        authenticated = bool(session.get("staff_id") or session.get("user_id"))
        if authenticated and "_security_issued" not in session:
            session["_security_issued"] = int(time.time())
        endpoint = getattr(g, "security_login_attempt", None)
        # Successful sign-ins reset the per-account window, not the shared IP cap.
        if (endpoint in ("login", "staff_login", "table_login", "verify_otp") and
                response.status_code in (302, 303) and authenticated and
                ((endpoint == "staff_login" and session.get("staff_id")) or
                 (endpoint != "staff_login" and session.get("user_id")))):
            try:
                with closing(get_db()) as conn, conn:
                    conn.execute("DELETE FROM security_login_limits WHERE key=?",
                                 (g.security_account_key,))
            except sqlite3.Error:
                app.logger.exception("Could not reset login counter")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/admin/security")
    @role_required("admin")
    def admin_security():
        rows = list_backups()
        return render_template("security_dashboard.html", name=session["staff_name"],
                               rows=rows, saved=request.args.get("saved") == "1",
                               error=session.pop("_security_backup_error", ""),
                               https=app.config["SESSION_COOKIE_SECURE"])

    @app.post("/admin/security/backup")
    @role_required("admin")
    def security_backup():
        token = session.get("staff_csrf")
        if not token or not secrets.compare_digest(token, request.form.get("csrf_token", "")):
            abort(403)
        try:
            make_backup()
        except (OSError, sqlite3.Error, ValueError):
            app.logger.exception("Database snapshot failed")
            session["_security_backup_error"] = "Backup failed. Check disk space and the server terminal."
            return redirect(url_for("admin_security"))
        return redirect(url_for("admin_security", saved=1))

    @app.get("/admin/security/download/<name>")
    @role_required("admin")
    def download_backup(name):
        try:
            path = backup_path(name)
        except ValueError:
            abort(404)
        return send_file(path, as_attachment=True, download_name=path.name,
                         mimetype="application/octet-stream", max_age=0)


def main():
    parser = argparse.ArgumentParser(description="DineSync offline database maintenance")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("backup")
    sub.add_parser("list")
    for command in ("verify", "restore"):
        sub.add_parser(command).add_argument("filename")
    args = parser.parse_args()
    if args.command == "backup":
        print("BACKUP CREATED:", make_backup())
    elif args.command == "list":
        for row in list_backups():
            print(row["name"], row["time"], row["size"])
    elif args.command == "verify":
        print("INTEGRITY AND SCHEMA CHECK PASSED:", verify_backup(args.filename).name)
    else:
        require_server_stopped()
        verify_backup(args.filename)
        print("STOP Flask and all other database writers before restoring.")
        print("This will replace current restaurant records with the selected snapshot.")
        print("Existing data will be preserved first if present. Photos and settings are not restored.")
        if input("Type RESTORE to confirm the offline restore: ").strip() != "RESTORE":
            print("Cancelled. No database changes.")
            return
        restore_backup(args.filename)


if __name__ == "__main__":
    try:
        main()
    except (OSError, sqlite3.Error, ValueError) as exc:
        raise SystemExit("STOPPED: " + str(exc))
