# DineSync AI

**AI-assisted Smart Restaurant Management System**

A full-stack restaurant management web application that connects QR-based dining, order fulfilment, billing, inventory, customer feedback and data-driven decision support in one responsive interface.

**Developer:** Ashwin Paswan · MCA academic project

[Live website](https://ashwinpaswan.pythonanywhere.com/) · [Staff entrance](https://ashwinpaswan.pythonanywhere.com/staff/login) · [Project documentation](docs/PROJECT_DOCUMENTATION.md) · [Database design](docs/DATABASE_DESIGN.md)

> This is an educational demonstration. Customer registration and staff login are separate. Ordering requires an activated restaurant table QR and a customer email account. No real online payments are processed. Demo data is illustrative, and the hosted app has a separate database from the local installation.

## Project highlights

| Module | Functionality |
| --- | --- |
| Customer experience | Account registration, QR table sign-in, digital menu, cart, live order tracking and feedback |
| Admin management | Staff accounts, eight dining tables, QR codes, dynamic menu and live table overview |
| Kitchen & waiter | Order queues, preparation estimates and controlled order status transitions |
| Cashier & billing | Table-session bills, split amounts, manual Cash / UPI / Card payment records and receipts |
| Inventory | Ingredient stock, recipe mapping, automatic stock deductions and low-stock indicators |
| Analytics | Recorded revenue, orders, top dishes, payment methods, table performance and CSV export |
| Smart recommendations | Budget, veg/non-veg, preparation time, recent sales, optional purchase history and stock-aware group suggestions |
| Sales forecast | Seven-day revenue and dish-demand estimates, peak-day highlight and recipe-based ingredient planning |
| Feedback | Verified served-order and dish ratings with an admin report |
| Security & backup | Role-based access, password hashes, session protections, login throttling and manual SQLite backups |

## Screenshots

The following screenshots were captured during development and deployment. The forecast preview uses clearly labelled synthetic demo data, not actual restaurant revenue.

### Customer dashboard

<img src="docs/screenshots/customer-dashboard.webp" alt="DineSync AI customer dashboard with menu, tracking, QR tables and feedback" width="620">

### Live restaurant table status

![Restaurant tables with active and available states](docs/screenshots/live-tables.webp)

### Smart restaurant planner — Demo Preview

![Seven-day demo sales forecast, peak day, dish demand and stock planning](docs/screenshots/sales-forecast-demo.webp)

In **Actual Restaurant Data** mode, the planner waits for sufficient settled-bill history rather than inventing revenue. [See actual-data empty state](docs/screenshots/sales-forecast-actual.webp).

## System architecture

![DineSync layered architecture showing users, Flask modules, SQLite and hosting](docs/diagrams/system-architecture.png)

The system uses Flask routes and Jinja2 templates to render pages. Browser JavaScript requests authenticated JSON endpoints for live order and table updates. Application modules share one SQLite database; analytical reports and forecasts read historical records.

## Technology stack

| Layer | Technology |
| --- | --- |
| Language | Python 3.13 (hosted version) |
| Backend | Flask 3.1, Werkzeug, Jinja2 |
| Frontend | HTML5, CSS3, JavaScript |
| Database | SQLite 3 |
| QR and image processing | qrcode, Pillow |
| Configuration | python-dotenv |
| Intelligence | Explainable weighted recommendation scoring; linear regression and recent moving average |
| Hosting | PythonAnywhere, WSGI, HTTPS |
| Version control | Git / GitHub |

## Getting started (fresh local copy)

Requirements: Python 3.13 recommended, Git, and a terminal. Run the following in Windows PowerShell:

~~~powershell
git clone https://github.com/Ashwinpaswan/DineSync-AI.git
cd DineSync-AI
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
~~~

If using macOS or Linux, create a virtual environment with `python3 -m venv .venv` and activate it with `source .venv/bin/activate`.

Create a file named `.env` in the project root (local use only):

~~~dotenv
QR_BASE_URL=http://127.0.0.1:5000
DINESYNC_HTTPS=0
OTP_MODE=disabled
~~~

Initialize the session key **only if it does not already exist**. The command below does not print the key.

~~~powershell
python -c "from pathlib import Path; from security_system import write_key; p=Path('.dinesync_session_key'); write_key(p) if not p.exists() else None"
python -m flask --app app create-admin
python -m flask --app app run --host 127.0.0.1 --port 5000
~~~

The application creates its SQLite schema and starter menu on first import. The deployment package also contains the public menu catalog used by hosted setup; the default local starter menu may not have food images mapped.

- Customer: <http://127.0.0.1:5000/>
- Staff: <http://127.0.0.1:5000/staff/login>

Create staff and demo customer accounts, activate a table, scan/open its QR, and test an order through kitchen, waiter and cashier. The QR base URL must be reachable by the scanning device; localhost is only reachable from the computer running it.

For hosted installation, follow [DEPLOY_README.txt](DEPLOY_README.txt). Do not rerun first-time setup on an existing hosted database.

## AI-assisted features

**Food recommendations:** hard filtering by availability, budget, food type and listed preparation time, followed by a weighted, normalized ranking. Recent paid sales and optional customer order history improve personalization when available.

**Sales and demand forecast:** compares a seven-day moving average with a simple linear regression using rolling historical validation and mean absolute error. Forecasts cover tomorrow through the following seven-day window. Actual results require at least seven completed days and three days with positive recorded paid revenue. The separate demo mode uses synthetic examples without writing transaction records.

Neither feature requires a generative AI service or external model API. Predictions and stock projections are estimates, not guarantees.

## Project structure

~~~text
DineSync-AI/
├── app.py
├── qr_system.py
├── menu_system.py
├── order_system.py
├── billing_system.py
├── inventory_system.py
├── analytics_system.py
├── recommendation_system.py
├── feedback_system.py
├── overview_system.py
├── forecast_system.py
├── security_system.py
├── templates/                 # Jinja2 pages
├── static/                    # CSS, JavaScript and images
├── docs/
│   ├── PROJECT_DOCUMENTATION.md
│   ├── DATABASE_DESIGN.md
│   ├── diagrams/
│   └── screenshots/
├── menu_catalog.json
├── requirements.txt
├── setup_host.py
├── wsgi_entry.py
└── DEPLOY_README.txt
~~~

## Documentation

- [Complete project documentation](docs/PROJECT_DOCUMENTATION.md)
- [Database design, entity relationships and data dictionary](docs/DATABASE_DESIGN.md)
- [Architecture diagram](docs/diagrams/system-architecture.png)
- [Ordering, billing and feedback ER diagram](docs/diagrams/ordering-erd.png)
- [Inventory and security ER diagram](docs/diagrams/inventory-erd.png)

## Security and project scope

Passwords are hashed. Staff access is role-restricted, and important state-changing requests have CSRF checks. The hosted configuration enables secure cookies and disables terminal-only development OTP. Never commit `.env`, `.dinesync_session_key`, databases, customer/staff records, backup files or real payment information.

This is a small-scale academic demo, not a production point-of-sale system. Payment methods are recorded manually; no payment gateway, SMS provider, automatic purchasing or automatic backup scheduler is included. Dedicated customer-to-waiter call requests are outside the current deployed scope. The repository should remain private until source code and third-party image permissions/attribution have been reviewed.

## Author

**Ashwin Paswan** — MCA Student  
GitHub: [Ashwinpaswan](https://github.com/Ashwinpaswan)

Project source and screenshots are provided for the author's academic portfolio. No open-source license is implied.
