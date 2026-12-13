# DineSync AI — Database Design

**Database engine:** SQLite 3  
**Database file:** `restaurant.db` (created at runtime; never committed to GitHub)

This document reflects the Phase 18 deployment source. It contains schema metadata only, not any actual restaurant, account, password, order or payment records.

## Entity relationship diagrams

### 1. Accounts, orders, billing and feedback

![Ordering, billing and feedback ER diagram](diagrams/ordering-erd.png)

The customer email-account ID and table number are stored with each order. Multiple orders can belong to a table's dining session. The current `dining_tables.active_session` is cleared when a session's bill is paid or the table is closed, while historical order and bill session identifiers remain. Order and receipt item tables store name and price snapshots, not a direct menu-item foreign key. One bill is allowed per table-number/dining-session pair. An order may receive at most one overall feedback record.

### 2. Inventory and security

![Inventory and security ER diagram](diagrams/inventory-erd.png)

A dish may use multiple ingredients and an ingredient may occur in multiple dish recipes. A movement logs a change to one ingredient; an order or staff account may be associated with the movement. Security rate-limit records and mobile development accounts have no declared relation to the recipe or ordering records.

**Diagram notation:** PK = primary key; UQ = unique constraint; FK = SQL-declared reference. Dashed connectors are logical links used by queries/application code; solid green connectors represent explicitly declared SQL references. Cardinalities show intended business relationships rather than a guarantee that SQLite enforces them. The general database connection does not enable `PRAGMA foreign_keys`; the app relies on its validations and transactional operations.

## Data dictionary

Types below reflect declared SQLite column affinity/types. `INTEGER PK` is an integer identity in the relevant tables, usually auto-incremented; composite keys and non-integer keys are indicated. Fields marked nullable can be empty. Timestamps are either Unix seconds or the explicitly indicated SQLite datetime.

### 1. `users` — email-based customer accounts

| Column | Type | Key / purpose |
| --- | --- | --- |
| id | INTEGER | PK |
| name | TEXT | Display name |
| email | TEXT | UQ, login identity |
| password | TEXT | Password hash |
| avatar | TEXT | Selected avatar reference |

### 2. `mobile_users` — local development mobile-account records

| Column | Type | Key / purpose |
| --- | --- | --- |
| id | INTEGER | PK |
| phone | TEXT | UQ, phone identity |
| name | TEXT | Display name |
| avatar | TEXT | Avatar reference |

The development OTP challenge exists in memory, not a SQLite table. Hosted deployment disables development OTP. Table-order authentication uses `users`, not `mobile_users`.

### 3. `staff` — role-based employee accounts

| Column | Type | Key / purpose |
| --- | --- | --- |
| id | INTEGER | PK |
| name | TEXT | Display name |
| email | TEXT | UQ, staff login |
| password | TEXT | Password hash |
| role | TEXT | CHECK: admin, kitchen, waiter, cashier |

### 4. `dining_tables` — physical tables and current session

| Column | Type | Key / purpose |
| --- | --- | --- |
| number | INTEGER | PK, CHECK: 1–8 |
| qr_token | TEXT | UQ, table QR token |
| active_session | TEXT | Nullable current session identifier |

### 5. `food_menu` — dynamic menu catalog

| Column | Type | Key / purpose |
| --- | --- | --- |
| id | INTEGER | PK |
| name | TEXT | Dish name |
| category | TEXT | Food category |
| price | INTEGER | Unit price in INR |
| food_type | TEXT | Veg or Non-Veg |
| prep_time | INTEGER | Listed minutes |
| image | TEXT | Nullable static menu-photo reference |
| available | INTEGER | Availability flag, default 1 |

### 6. `food_orders` — submitted order headers

| Column | Type | Key / purpose |
| --- | --- | --- |
| id | INTEGER | PK |
| customer_id | INTEGER | Logical reference to users.id |
| table_number | INTEGER | Logical reference to dining_tables.number |
| dining_session | TEXT | Session identifier snapshot |
| instructions | TEXT | Nullable special instructions |
| total | INTEGER | Total INR |
| status | TEXT | Default Pending; app allows Preparing, Ready, Served transitions |
| created_at | DATETIME | Defaults to SQLite CURRENT_TIMESTAMP |
| estimated_ready_at | INTEGER | Nullable Unix timestamp; added by order module migration |

### 7. `food_order_items` — ordered dish snapshots

| Column | Type | Key / purpose |
| --- | --- | --- |
| id | INTEGER | PK |
| order_id | INTEGER | Logical reference to food_orders.id |
| food_name | TEXT | Dish-name snapshot |
| quantity | INTEGER | Number of units ordered |
| price | INTEGER | Unit price snapshot in INR |

### 8. `restaurant_bills` — manual payment records

| Column | Type | Key / purpose |
| --- | --- | --- |
| id | INTEGER | PK |
| table_number | INTEGER | Logical reference to physical table |
| dining_session | TEXT | Together with table_number, UQ |
| total | INTEGER | Paid/recorded total INR |
| payment_method | TEXT | Cash, UPI or Card as validated by app |
| split_count | INTEGER | Number of shares, default 1 |
| paid_at | INTEGER | Unix timestamp of manual settlement |
| cashier_id | INTEGER | Logical reference to staff.id (admin or cashier) |
| cashier_name | TEXT | Staff display-name snapshot |

### 9. `restaurant_bill_items` — receipt snapshots

| Column | Type | Key / purpose |
| --- | --- | --- |
| id | INTEGER | PK |
| bill_id | INTEGER | Logical reference to restaurant_bills.id |
| order_id | INTEGER | Logical reference to food_orders.id |
| food_name | TEXT | Dish name snapshot |
| quantity | INTEGER | Quantity billed |
| price | INTEGER | Unit price snapshot in INR |

### 10. `inventory_ingredients` — current stock

| Column | Type | Key / purpose |
| --- | --- | --- |
| id | INTEGER | PK |
| name | TEXT | Case-insensitive UQ |
| unit | TEXT | CHECK: g, ml, pcs |
| stock | INTEGER | Nonnegative units on hand |
| low_threshold | INTEGER | Nonnegative low-stock threshold |

### 11. `inventory_recipes` — dish-to-ingredient mapping

| Column | Type | Key / purpose |
| --- | --- | --- |
| menu_id | INTEGER | Composite PK, FK to food_menu.id |
| ingredient_id | INTEGER | Composite PK, FK to inventory_ingredients.id |
| quantity | INTEGER | Positive ingredient units per dish |

### 12. `inventory_movements` — stock adjustment log

| Column | Type | Key / purpose |
| --- | --- | --- |
| id | INTEGER | PK |
| ingredient_id | INTEGER | FK to inventory_ingredients.id |
| delta | INTEGER | Signed stock change |
| stock_after | INTEGER | Balance after movement |
| reason | TEXT | Opening stock, receive, waste/correction, or order deduction |
| note | TEXT | Nullable reference or explanation |
| order_id | INTEGER | Nullable logical reference to food_orders.id |
| staff_id | INTEGER | Nullable logical reference to staff.id |
| created_at | INTEGER | Unix timestamp |

### 13. `order_feedback` — overall served-order rating

| Column | Type | Key / purpose |
| --- | --- | --- |
| order_id | INTEGER | PK, logical reference to food_orders.id |
| customer_id | INTEGER | Logical reference to users.id |
| food_rating | INTEGER | CHECK: 1–5 |
| service_rating | INTEGER | CHECK: 1–5 |
| comment | TEXT | Default empty string |
| submitted_at | INTEGER | Unix timestamp |

### 14. `dish_feedback` — ratings of individual ordered dishes

| Column | Type | Key / purpose |
| --- | --- | --- |
| order_id | INTEGER | Composite PK; logical reference to order_feedback.order_id |
| order_item_id | INTEGER | Composite PK; representative order-item ID from same dish group |
| dish_name | TEXT | Dish name snapshot |
| rating | INTEGER | CHECK: 1–5 |

### 15. `security_login_limits` — rate-limit counters

| Column | Type | Key / purpose |
| --- | --- | --- |
| key | TEXT | PK; HMAC-derived rate-limit key |
| count | INTEGER | Attempt count |
| expires | INTEGER | Unix expiration timestamp |

## Design decisions and data integrity

- Account email and mobile phone values are unique within their respective account tables.
- Eight table records are initialized from table numbers 1 to 8. Session identifiers separate historical visits to the same physical table without a dedicated sessions table.
- A bill's unique combination of table and session reduces duplicate payment records.
- Historical prices/names are stored in order/receipt snapshots, so later menu edits do not alter previous totals.
- The inventory mapping uses a composite primary key to represent the many-to-many relationship. Ingredient amounts and stock movements use integer base units.
- Placing an order and deducting the required mapped ingredients occur within a single SQLite write transaction; unavailable items and insufficient stock are checked before committing.
- Feedback uses the order ID as its primary key and a composite key per dish rating. Indexes support feedback queries by customer and dish.
- Analytics and forecasts query settled bills and receipt items, not invented revenue or a persistent AI model table.
- SQLite's internal `sqlite_sequence` (used for auto-increment) is deliberately omitted from the application entity count.
- SQL-defined relationship enforcement, migration management, reconciliation and multi-user concurrency require additional evaluation before production deployment.

## Diagram sources

Editable Graphviz DOT versions are in [diagrams/](diagrams/). To regenerate PNGs in an environment with Graphviz installed:

~~~sh
dot -Tpng docs/diagrams/system-architecture.dot -o docs/diagrams/system-architecture.png
dot -Tpng docs/diagrams/ordering-erd.dot -o docs/diagrams/ordering-erd.png
dot -Tpng docs/diagrams/inventory-erd.dot -o docs/diagrams/inventory-erd.png
~~~

Return to [project documentation](PROJECT_DOCUMENTATION.md) or [README](../README.md).
