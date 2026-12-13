# DineSync AI — Project Documentation

**Project:** AI-assisted Smart Restaurant Management System  
**Developer:** Ashwin Paswan (MCA)  
**Version:** Phase 18 deployment baseline  
**Documentation basis:** deployment package source and development/hosted screenshots, December 2026.

## 1. Abstract

DineSync AI is a browser-based restaurant management application designed to organize the complete dine-in workflow from table allocation to bill settlement. A customer scans an active table's QR code, authenticates, browses a digital menu, submits an order and tracks its progress. Kitchen and waiter staff work from separate role-based boards, while the cashier records payment and frees the table. The admin manages staff, the food catalog, table sessions, inventory and business reporting. Data-driven food recommendations and statistical sales/demand forecasting provide decision support without relying on an external AI API. The system is built with Python Flask, HTML, CSS, JavaScript and SQLite, with a hosted demonstration on PythonAnywhere.

## 2. Problem statement

Manual order taking, disconnected kitchen communication and paper-based billing can make table status, order history and sales reporting difficult to maintain. Menu stock may be out of date, and owners may have limited information when planning ingredient purchases. DineSync AI combines these tasks in one application with role-specific views and stored transaction history.

### Existing vs proposed system

| Existing manual workflow | DineSync AI workflow |
| --- | --- |
| Printed menu and handwritten order | QR-linked digital menu and database-backed orders |
| Staff verbally relay each status | Kitchen/waiter dashboards and live customer tracking |
| Manual billing calculations | Server-calculated table-session totals and receipt snapshots |
| Separate stock notebooks | Ingredients, recipes, stock deductions and movement history |
| Sales summaries prepared manually | Date-filtered analytics and CSV bill export |
| Decisions based on intuition alone | Explainable recommendations and historical forecasts |

The intended benefits are improved visibility, fewer repeated data-entry steps and better planning. No measured claim about time savings, cost reduction or forecast accuracy is made.

## 3. Objectives and scope

- Digitize table-based ordering and make menu availability manageable by an admin.
- Provide role-based staff access and consistent order-state transitions.
- Calculate order/bill totals on the server and preserve paid receipt records.
- Track stock by ingredient, mapped recipes and movement history.
- Use recorded sales and optional order history to support recommendations.
- Provide daily estimates for the next seven days and demand-based stock planning when adequate history exists.
- Collect ratings linked to served orders, and provide backup and security controls.

**Included:** one restaurant, eight tables, customer email authentication, admin/kitchen/waiter/cashier roles, manual settlement, menu photos, reporting and forecasts. **Excluded:** payment gateway processing, production SMS OTP, a dedicated waiter-call request feature, multi-restaurant tenancy, automatic purchasing, automatic backup scheduling, and production high-availability architecture.

## 4. Technology and requirements

| Component | Implementation |
| --- | --- |
| Application | Flask routes, Python modules and Jinja2 templates |
| Client | Responsive HTML, CSS, JavaScript; authenticated JSON polling |
| Persistence | SQLite database, parameterized queries and explicit write transactions for critical updates |
| Authentication | Separate customer and staff accounts; Werkzeug password hashing |
| QR and photos | qrcode with Pillow; uploaded menu photo handling |
| Configuration | python-dotenv, persistent session signing key |
| Forecasting | Python statistics and math, rolling validation and deterministic models |
| Development | VS Code, Python, Git |
| Deployment | PythonAnywhere WSGI web app with HTTPS |

Runtime dependencies are listed in `requirements.txt`. The hosted configuration uses Python 3.13. The local development server is for testing on a trusted machine/network only. A browser is required, and scanning the table QR from a phone requires a reachable base URL.

## 5. System architecture

![Layered architecture](diagrams/system-architecture.png)

### Architecture description

1. **Presentation layer:** Customer and staff browsers render server-generated pages and static assets. JavaScript polls order/table status endpoints and submits controlled changes.
2. **Application layer:** `app.py` initializes Flask, accounts and role checks, then registers modular features. The security module applies request/response checks around routes.
3. **Business logic layer:** QR sessions, menu/cart, orders, bills, inventory, feedback, recommendations, analytics and forecasts operate through their Python modules. Transactions coordinate stock and order writes as well as payment settlement.
4. **Data layer:** SQLite stores accounts, menu, dining sessions, orders, billing, stock, feedback and login-rate state. Menu imagery is stored in static assets. Manual backups are separate private files.
5. **Hosting layer:** PythonAnywhere's WSGI entry wraps the Flask app and loads hosted settings. Hosted records are independent of the original laptop database.

### Module map

| Source file | Responsibility |
| --- | --- |
| `app.py` | Flask initialization, account registration/login, role protection, staff creation, route registration |
| `qr_system.py` | Eight dining tables, per-table QR token, activation/closure, customer table sign-in |
| `menu_system.py` | Menu catalog and photo handling, base order/cart handlers |
| `order_system.py` | Live order boards, estimates, allowed kitchen/waiter state changes |
| `billing_system.py` | Table-session bill calculation, payment confirmation, receipt, table release |
| `inventory_system.py` | Recipe/ingredient quantities, stock validation and atomic deduction; overrides customer menu and order handlers |
| `analytics_system.py` | Paid sales, placed orders, reporting periods, CSV |
| `recommendation_system.py` | Menu filtering, weighted ranking, optional history, group-plan search |
| `feedback_system.py` | Served-order eligibility, rating capture and admin feedback metrics |
| `overview_system.py` | Live admin table counts and status JSON |
| `forecast_system.py` | Historical revenue, dish demand, seven-day estimates, inventory projection, synthetic demo |
| `security_system.py` | Persistent signing key, session controls, rate limits, private backups and offline maintenance |
| `setup_host.py` | First-time hosted bootstrap with public menu catalog and fresh local secrets |
| `wsgi_entry.py` | PythonAnywhere application entry and hosted configuration |

## 6. Actors and functional requirements

| Actor | Permissions / use cases |
| --- | --- |
| Customer | Register/login, scan active QR, view menu, choose quantities, place/track order, see recommendations, submit eligible feedback |
| Admin | Manage staff, menu, tables and stock; access order boards, billing, analytics, forecasts, feedback and security |
| Kitchen | View orders, move Pending → Preparing with time estimate, then Ready |
| Waiter | View ready/served orders and mark Ready → Served |
| Cashier | Review table-session orders, confirm receipt of payment, settle and view receipt |

The customer may enter the basic welcome dashboard before scanning. Dining-specific operations require a valid active table session and an email-authenticated customer. Administrator and staff authorization is checked server-side.

## 7. End-to-end workflow

~~~mermaid
flowchart TD
    A[Admin opens table session] --> B[Customer scans active QR]
    B --> C[Customer signs in with email]
    C --> D[Browse menu / recommendations]
    D --> E[Review cart and submit]
    E --> F{Available items and sufficient mapped stock?}
    F -- No --> D
    F -- Yes --> G[Create order and deduct mapped stock in one transaction]
    G --> H[Pending]
    H --> I[Kitchen: Preparing + estimate]
    I --> J[Kitchen: Ready]
    J --> K[Waiter: Served]
    K --> L[Cashier checks all session orders]
    L --> M{All served and payment confirmed?}
    M -- No --> L
    M -- Yes --> N[Save bill and receipt / release table]
    K --> O[Customer may submit eligible feedback]
    N --> P[Analytics and historical forecasting]
~~~

Order snapshots retain food names, quantities and unit prices even if menu entries change later. Billing records each table/dining-session combination only once. Settlement releases the matching active session and does not release a newly opened session accidentally. Feedback is tied to a served order belonging to the signed-in customer; payment is not required to make a served order eligible.

## 8. Data design

See the complete [database design and data dictionary](DATABASE_DESIGN.md).

The database schema has 15 application tables. Most business relationships are represented by identifiers and application logic, not declared foreign-key constraints. Inventory recipe and ingredient references are explicitly declared in SQL, but the shared connection does not enable foreign-key enforcement; integrity therefore depends substantially on application validations and transactions. No separate training-model table is used: the forecast is generated on request from recorded billing history.

## 9. Intelligence and analytical methods

### 9.1 Explainable food recommendations

**Inputs:** current enabled menu, budget, dietary type (Any/Veg/Non-Veg), maximum listed preparation time, group size (1–8), stock and optional personal purchase history.

1. Filter out unavailable dishes, items outside the budget/type/time constraints, and dishes blocked by insufficient mapped stock.
2. Calculate normalized popularity from paid dish quantities in the last 30 days and optional personal purchases in the last 90 days.
3. For each eligible dish, compute `speed = 1 − prep_time/max_minutes` and `value = 1 − price/budget`. Popularity and personal scores use log-scaled counts relative to the eligible group maximum.
4. Assign weights of 0.20 (speed), 0.20 (value), 0.40 (popularity if present) and 0.35 (personal history if present); divide weighted sum by total included weight. Sort by descending score, then price and ID. Return up to eight suggestions with reasons.
5. Search a bounded set of main dishes for one listed main per guest, using one or two different dishes; ensure group budget and shared mapped stock fit. Add optional extras where affordable.

**Example:** For a ₹600 budget, two guests and vegetarian food, the application considers enabled vegetarian mains and extras that fit the budget and selected preparation limit. Actual recommendations depend on menu and history. The system does not assume medically safe food choices or verified serving sizes.

### 9.2 Paid sales reporting

Revenue is the sum of manually settled bill totals, grouped by payment time in Indian Standard Time. Order counts are grouped by order placement date. Reports show Today, 7-day or 30-day windows, payment-method shares, top sold dishes, average paid bill, table performance and unsettled orders. CSV export contains matched settled bills for the reporting period. Placing or serving an order alone does not record paid revenue.

### 9.3 Sales and demand forecasting

**Input:** up to the last 60 days of bill totals and dish quantities. Completed historical days begin with the first recorded bill; intermediate days without bills are zero, not the unknown days preceding the first bill.

**Minimum history:** at least 7 completed days and at least 3 days with positive paid revenue. Dish-level predictions also need at least 3 positive-sales days and enough completed observations. Today's partial sales are displayed separately.

**Models:**

- Recent average: mean of the last seven observations.
- Linear regression: fit a least-squares line to the historical sequence; extrapolate nonnegative values.
- Rolling validation: predict held-out next observations using only preceding days, compare mean absolute error (MAE), and select the lower-error method.

`MAE = sum(abs(actual − predicted)) / number_of_validation_observations`

The output starts tomorrow and covers seven calendar days; today's partial day is skipped. The largest estimated daily revenue is highlighted. The total of daily estimates forms the seven-day sales projection. Dish-level demand sums estimates and rounds quantities up. When an enabled dish name maps uniquely to a current recipe, the application estimates required ingredients as forecast plates × recipe amount and compares the result with available stock.

The separate Demo Preview generates synthetic history in memory; no demo sales or stock changes are written to SQLite. The model does not explicitly learn holiday effects, promotions, weather or day-of-week seasonality. There is no guaranteed accuracy, and forecasts can be unavailable or unreliable with sparse history.

## 10. Routes and interfaces

| Method | Route | Access / purpose |
| --- | --- | --- |
| GET | `/` | Landing page |
| GET/POST | `/register`, `/login` | Customer account |
| GET | `/dashboard` | Customer dashboard |
| GET/POST | `/staff/login` | Staff login |
| GET | `/admin/dashboard` | Admin overview |
| POST | `/admin/add-staff` | Admin creates staff |
| GET | `/admin/tables` | Table management |
| POST | `/admin/tables/<number>/session` | Open/close table |
| GET | `/admin/tables/<number>/qr` | Generate QR image |
| GET | `/table/<token>` | Validate scanned QR |
| GET/POST | `/table-login` | Table sign-in |
| GET | `/customer/table` | Active customer table |
| GET/POST | `/admin/menu` | Menu management |
| GET | `/customer/menu` | Active table menu |
| POST | `/customer/place-order` | Validated order and inventory deduction |
| GET | `/customer/track-orders`, `/api/customer/live-orders` | Authenticated order tracking |
| GET | `/kitchen/dashboard`, `/waiter/dashboard` | Staff role boards |
| GET | `/api/staff/live-orders/<mode>` | Staff queues |
| POST | `/api/staff/order/<order_id>/status` | Allowed status transition |
| GET | `/cashier/dashboard` | Cashier / admin billing board |
| POST | `/cashier/settle` | Confirm and record payment |
| GET | `/cashier/receipt/<bill_id>` | Paid receipt |
| GET | `/admin/analytics`, `/admin/analytics/export` | Analytics / CSV |
| GET | `/customer/recommendations` | Smart recommendations |
| GET/POST | `/admin/inventory` | Ingredient/recipe/stock management |
| GET/POST | `/customer/feedback` | Verified customer feedback |
| GET | `/admin/feedback` | Feedback report |
| GET | `/api/admin/overview-tables` | Read-only live status |
| GET | `/admin/forecast` | Actual forecast (query `demo=1` for preview) |
| GET | `/admin/security` | Security and backup dashboard |
| POST | `/admin/security/backup` | Create a database snapshot |
| GET | `/admin/security/download/<name>` | Authorized backup download |

Routes also include logout, mobile development sign-in and profile completion; they are not part of the standard hosted email/QR ordering workflow.

## 11. Security, backup and privacy

| Control | Implementation |
| --- | --- |
| Password handling | Werkzeug password hashes; no plaintext password is intentionally stored in the database |
| Access control | Staff role checks, customer session ownership, valid table-session checks |
| Session protection | Persistent private signing key, HttpOnly, SameSite=Lax, Secure cookie on HTTPS, eight-hour session age check |
| State-changing requests | Same-origin validation and per-feature CSRF tokens where implemented |
| Login protection | Ten-minute rate-limit window by hashed identity and IP |
| Input and data integrity | Parameterized queries, server-side prices, validated state transitions and SQLite transactions |
| Hosting | HTTPS settings and trusted host configuration in WSGI entry; development OTP disabled |
| Backup | Consistent SQLite snapshot, integrity/schema verification and admin-only download |

Database snapshots are manual and unencrypted; they may contain business and personal records. Source, uploaded images and environment settings are not part of the dashboard database backup. Store backup files privately; do not commit them. Offline restore exists in the maintenance CLI and must be conducted only after stopping all database writers and reviewing the selected snapshot. It replaces current records, so take a current private backup first.

Security controls reduce risk but are not a guarantee of production readiness. The repository has not been independently security-audited. Avoid real personal data and payments in the public demo.

## 12. Installation, deployment and maintenance

Follow the [README local development steps](../README.md#getting-started-fresh-local-copy) and [deployment guide](../DEPLOY_README.txt) already supplied with the app. First-time hosted setup initializes an independent database, imports the public menu catalog, generates a private signing key and configures HTTPS and OTP mode. Create a new hosted admin using the Flask `create-admin` command. Never copy the laptop database, session key, .env or account records into the online demo.

**Hosted paths used in this project:** `/home/ashwinpaswan/dinesync` source and working directory, `/home/ashwinpaswan/.virtualenvs/dinesync-env` virtual environment, and `/static/` mapped only to the project's static directory. WSGI imports `application` from `wsgi_entry.py`.

- Public landing page: https://ashwinpaswan.pythonanywhere.com/
- Staff entrance: https://ashwinpaswan.pythonanywhere.com/staff/login
- Source repository: https://github.com/Ashwinpaswan/DineSync-AI

Changes in the user's original local project, clean GitHub folder and PythonAnywhere application do not automatically sync. Deploy updates deliberately and preserve the hosted database, images and private configuration. README or diagram updates need only a Git commit/push; they do not require a Flask reload.

## 13. Test plan and expected outcomes

The following is a practical acceptance checklist, not a fabricated execution-results report. The source package and supplied screenshots were inspected while preparing this document; a new end-to-end live test run was not performed.

| ID | Scenario | Expected outcome |
| --- | --- | --- |
| T01 | Create demo customer and login | Valid credentials reach customer dashboard; invalid credentials do not authenticate |
| T02 | Attempt staff route with wrong role | Access is denied or redirected to staff login |
| T03 | Activate table, scan QR and sign in | Menu available for the active session; a closed table cannot accept new orders |
| T04 | Add or modify an enabled food item | Current catalog reflected in menu and eligible recommendations after refresh |
| T05 | Place order with sufficient recipe stock | Pending order, item snapshots and mapped stock deduction commit together |
| T06 | Order unavailable item or insufficient stock | Rejected without a completed order or partial stock deduction |
| T07 | Complete kitchen and waiter stages | Pending → Preparing → Ready → Served; invalid transition rejected |
| T08 | Settle all served orders | One receipt, payment method recorded, matching table becomes available |
| T09 | Attempt settle with unserved orders | Settlement rejected |
| T10 | Submit valid ratings for served own order | Rating recorded, admin report includes it; duplicate/ineligible feedback rejected |
| T11 | Change analytics date range, export CSV | Matching settled-bill revenue and export reflect date window |
| T12 | Open Actual forecast on insufficient history | Waiting message and no invented prediction |
| T13 | Open Demo Preview | Example seven-day plan and peak highlight; no new real sales records |
| T14 | Create private backup | Snapshot appears in admin list; valid download requires authorized admin |
| T15 | Use HTTPS hosted site | Customer and staff login work with hosted configuration; no terminal-only OTP |

## 14. Screenshots and observed outcomes

[Customer dashboard](screenshots/customer-dashboard.webp) demonstrates the hosted welcome page and navigation. [Live tables](screenshots/live-tables.webp) demonstrates active/available status in a development capture. [Forecast demo](screenshots/sales-forecast-demo.webp) shows illustrative revenue and dish preparation estimates. [Actual forecast](screenshots/sales-forecast-actual.webp) illustrates a waiting state when insufficient paid history exists. These are real screenshots supplied during development, not newly fabricated UI renders. Their numeric values and account name represent the captured demo session, not current restaurant performance.

## 15. Limitations and future enhancements

- Evaluate real historical data over a longer period, analyze forecast error, and add weekday or seasonal features when supported by data.
- Consider a production database, migrations, monitoring and load testing for larger deployments.
- Add secure production email/SMS verification, reset flows and formal account lifecycle administration.
- Add dedicated waiter-call requests, notifications and accessible multilingual interaction.
- Integrate a compliant payment provider only when genuine payment processing is needed.
- Review security, accessibility and all image licenses before a public distribution.
- Develop automated tests, CI deployment and encrypted offsite backups.

## 16. Conclusion

DineSync AI demonstrates full-stack integration of customer ordering, role-based operations, manual billing, inventory, reporting and practical data-driven decision support. Its differentiating feature is the connection between real transaction history and explainable planning tools. The project is best suited to an MCA portfolio or a controlled restaurant demonstration; production use requires further validation and hardening.
