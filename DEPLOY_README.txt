DineSync AI - Phase 18: free college-demo hosting on PythonAnywhere
================================================================
This archive contains source files, public static assets and menu catalog ONLY.
It does NOT contain local restaurant.db, customer/staff accounts, passwords,
bills, order history, feedback, stock balances, private backup files or keys.
Online data is independent of the laptop, and forecast starts with no sales.
Do not use the free demo plan for a real production restaurant.

1. Open https://www.pythonanywhere.com/ and create a free Beginner account.
2. Files tab: upload dinesync_deploy.zip to your HOME directory.
3. Consoles tab: open Bash, run:
   cd ~
   unzip -n dinesync_deploy.zip
   cd ~/dinesync
   mkvirtualenv --python=/usr/bin/python3.13 dinesync-env
   pip install --no-cache-dir -r requirements.txt
4. Replace YOURUSERNAME with your actual username:
   python setup_host.py YOURUSERNAME.pythonanywhere.com
   python -m flask --app app create-admin
   Set a new, strong, unique admin password (do not share it).
5. Web tab: Add a new web app -> Manual configuration -> Python 3.13.
   Source code: /home/YOURUSERNAME/dinesync
   Working directory: /home/YOURUSERNAME/dinesync
   Virtualenv: /home/YOURUSERNAME/.virtualenvs/dinesync-env
   In the WSGI configuration file, replace the starter content with:
       import sys
       project = "/home/YOURUSERNAME/dinesync"
       if project not in sys.path:
           sys.path.insert(0, project)
       from wsgi_entry import application
   Static files mapping: URL /static/ -> /home/YOURUSERNAME/dinesync/static/
   NOT the entire project directory, backups or database.
   Enable Force HTTPS in Web -> Security and click Reload.
6. Open https://YOURUSERNAME.pythonanywhere.com/staff/login.
   Use the new admin account. Create separate demo kitchen/waiter/cashier
   staff. Create a separate demo customer email login.
7. Open Tables & QR and activate a fresh table. Scan the NEW QR on phone,
   using mobile data if desired. Test order -> kitchen -> waiter -> cashier.
   Test inventory after configuring demo stock/recipes; test feedback.
   Only simulated payments; no real customer or payment information.
   Forecast stays blank in Actual mode until sufficient real recorded history.
8. Download separate hosted backups privately. Do not upload your local
   customer database, .env, session key or backups to public storage.

Free plan: one worker, 512 MiB storage, monthly app expiry/renewal; modest
traffic only. SQLite is suitable here for a small demo, not production on
PythonAnywhere's network filesystem. Monitor storage and performance.
Do not rerun setup_host.py against an existing hosted installation.
To update the hosted application later, preserve .env, database, images and
session key; update source files deliberately, not by overwriting the whole app.

If something fails, send the terminal or Web error-log traceback (hide any 
secrets, credentials, tokens, or customer records).
