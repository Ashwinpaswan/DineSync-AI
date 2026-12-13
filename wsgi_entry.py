"""PythonAnywhere-hosted entry point (not for the local development server)."""
import ipaddress
import os
import re
from pathlib import Path
from urllib.parse import urlsplit
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent
config = dotenv_values(ROOT / ".env")
base_url = config.get("QR_BASE_URL", "")
host = urlsplit(base_url).hostname
if not host or not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.pythonanywhere\.com", host) or base_url != "https://" + host:
    raise RuntimeError("First run setup_host.py with your PythonAnywhere domain.")
os.environ.update(QR_BASE_URL=base_url, DINESYNC_HTTPS="1", OTP_MODE="disabled")

from app import app as flask_app
flask_app.config.update(TRUSTED_HOSTS=[host], DEBUG=False)

@flask_app.after_request
def hosted_headers(response):
    from flask import request
    if request.is_secure:
        response.headers["Strict-Transport-Security"] = "max-age=86400"
    return response

def application(environ, start_response):
    # PythonAnywhere's own load balancer sets X-Real-IP.
    # This wrapper is ONLY for PythonAnywhere; do not use on an untrusted direct server.
    try:
        client = ipaddress.ip_address(environ.get("HTTP_X_REAL_IP", ""))
        environ["REMOTE_ADDR"] = str(client)
    except ValueError:
        pass
    # PythonAnywhere provides the correct WSGI scheme; Force HTTPS is enabled in its Web tab.
    return flask_app(environ, start_response)
