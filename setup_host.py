"""First-time setup on PythonAnywhere. This creates a fresh demo database."""
import argparse
import os
import re
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parent

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("domain", help="Your actual username.pythonanywhere.com")
    args = parser.parse_args()
    domain = args.domain.lower().strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.pythonanywhere\.com", domain):
        raise SystemExit("Use your actual PythonAnywhere subdomain, without https:// or a slash.")
    if os.name == "nt" or ROOT.name != "dinesync" or not (ROOT / ".deployment_package").is_file():
        raise SystemExit("Run this only in the extracted ~/dinesync directory on PythonAnywhere.")
    db = ROOT / "restaurant.db"
    if db.exists() or (ROOT / ".env").exists() or (ROOT / ".dinesync_session_key").exists():
        raise SystemExit("Existing setup detected. Nothing changed. Do not overwrite an existing hosted database.")
    from security_system import write_key, validate_db
    config = {
        "QR_BASE_URL": "https://" + domain,
        "DINESYNC_HTTPS": "1",
        "OTP_MODE": "disabled",
    }
    # Do not copy the local signing key or local environment configuration.
    fd = os.open(str(ROOT / ".env"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write("\n".join(f"{k}={v}" for k, v in config.items()) + "\n")
    os.environ.update(config)
    write_key(ROOT / ".dinesync_session_key")
    import app  # initializes the existing schema, including security
    catalog = json.loads((ROOT / "menu_catalog.json").read_text(encoding="utf-8"))
    with closing(sqlite3.connect(db)) as conn, conn:
        validate_db(conn)
        # Only the newly initialized sample menu is replaced. No customer, order or payment data was uploaded.
        if any(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
               for table in ("users", "mobile_users", "staff", "food_orders", "restaurant_bills")):
            raise RuntimeError("Unexpected account or order data. Stopped without changing menu.")
        conn.execute("DELETE FROM food_menu")
        conn.executemany("""INSERT INTO food_menu
            (name,category,price,food_type,prep_time,image,available)
            VALUES (:name,:category,:price,:food_type,:prep_time,:image,:available)""", catalog)
    # Restrict the hosted database file permissions.
    db.chmod(0o600)
    print("HOST SETUP COMPLETE")
    print(f"Imported {len(catalog)} public menu items. Fresh accounts, orders, bills and stock.")
    print("Next: python -m flask --app app create-admin")
    print("Then configure the Web tab WSGI file and enable Force HTTPS.")

if __name__ == "__main__":
    main()
