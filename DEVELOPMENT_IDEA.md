# MediStock – Development Idea & Guidelines

**Project:** MediStock – Smart Medical Inventory Management System  
**Version:** 1.0  
**Development Approach:** Modular and Collaborative Development  
**Team Size:** 4 Members  
**Status:** Under Development

---

# 1. Project Vision

MediStock is a medical inventory management application designed to simplify medicine stock management, batch tracking, expiry monitoring, sales management, credit tracking and business analytics.

The application supports two independent operating modes:

- **Offline Mode:** Uses a local SQLite database without requiring internet connectivity or authentication.
- **Online Mode:** Uses Firebase Authentication and Cloud Firestore with Google Sign-In.

Both modes maintain independent inventories. Automatic synchronization is not supported. Manual data transfer may be considered as a future enhancement.

# 2. Core Development Objectives

1. Maintain accurate medicine inventory.
2. Track multiple batches of the same medicine.
3. Prevent expired medicines from being sold.
4. Generate low-stock and expiry alerts.
5. Maintain individual sales transactions.
6. Calculate revenue, cost and profit accurately.
7. Track customer credit and pending payments.
8. Provide inventory and sales analytics.
9. Support independent Offline and Online operation.
10. Maintain a modular and maintainable codebase.

# 3. Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python 3.10+ |
| Desktop GUI | PyQt5 |
| Local Database | SQLite |
| Cloud Database | Firebase Cloud Firestore |
| Authentication | Firebase Authentication |
| Data Analysis | Pandas |
| Charts | Matplotlib |
| Barcode Scanning | OpenCV (optional) |
| Version Control | Git and GitHub |

# 4. Application Operating Modes

## 4.1 Offline Mode

- Uses SQLite.
- Does not require internet connectivity.
- Does not require Google authentication.
- Stores inventory and transaction records locally.
- Uses the local database exclusively.

## 4.2 Online Mode

- Uses Firebase Authentication.
- Supports Google Sign-In.
- Uses Cloud Firestore for inventory and transaction storage.
- Requires an internet connection.
- Maintains user-specific cloud data.
- Uses a persistent authentication session so users do not need to sign in every time.

## 4.3 Mode Switching Rules

- A visible toggle allows users to select Offline or Online mode.
- Switching modes must not automatically copy or synchronize data.
- Offline and Online inventories remain independent.
- Online mode requires a valid authenticated session.
- Cloud connection failures must be displayed clearly.
- Switching modes must not silently overwrite existing records.
- Manual data transfer is a possible future feature and is not part of the initial implementation.

# 5. Core Functional Modules

## 5.1 Medicine Inventory

- Add medicine.
- Update medicine details.
- Delete medicine.
- Search medicines.
- View complete inventory.
- Categorize medicines.
- Track minimum stock thresholds.

## 5.2 Batch Management

- Maintain multiple batches for one medicine.
- Record batch number.
- Record manufacturing date.
- Record expiry date.
- Track quantity separately for each batch.
- Exclude expired batches from sellable stock.

## 5.3 Sales Management

- Record medicine sales.
- Select the medicine and batch.
- Record quantity sold.
- Calculate total selling amount.
- Deduct sold quantity from the selected batch.
- Maintain separate sales transaction records.

## 5.4 Credit Management

- Record customer information.
- Maintain credit sales.
- Track pending amounts.
- Record payment dates.
- Support partial payments.
- Mark fully paid credit transactions.
- Maintain separate payment records.

## 5.5 Expiry Management

- Identify expired medicines.
- Identify medicines expiring within 30 days.
- Generate expiry alerts.
- Exclude expired stock from available-to-sell quantities.

## 5.6 Stock Alerts

- Low-stock alerts.
- Critical-stock alerts.
- Out-of-stock alerts.
- Restock recommendations.

## 5.7 Dashboard and Analytics

- Total medicines.
- Total batches.
- Available stock units.
- Low-stock medicines.
- Expired and near-expiry medicines.
- Total sales.
- Revenue.
- Cost.
- Profit and loss.
- Top-selling medicines.
- Sales charts.

## 5.8 Reports

- Inventory report.
- Sales report.
- Expiry report.
- CSV export.
- PDF export.

# 6. Shared Naming Conventions

Every developer must follow these naming conventions.

| Type | Convention | Example |
|---|---|---|
| Variables | snake_case | `medicine_name` |
| Functions | snake_case | `add_medicine()` |
| Classes | PascalCase | `MedicineRepository` |
| Constants | UPPER_SNAKE_CASE | `LOW_STOCK_THRESHOLD` |
| Database tables | snake_case | `medicine_batches` |
| Database columns | snake_case | `expiry_date` |
| Files | snake_case | `inventory_service.py` |

Avoid creating multiple names for the same functionality.

# 7. Common Variable Names

The following names should be used consistently wherever applicable.

| Variable | Purpose |
|---|---|
| `medicine_id` | Unique medicine identifier |
| `medicine_name` | Medicine name |
| `batch_id` | Unique batch identifier |
| `batch_number` | Batch identification number |
| `category` | Medicine category |
| `manufacturer` | Manufacturer name |
| `manufacturing_date` | Manufacturing date |
| `expiry_date` | Expiry date |
| `quantity` | Medicine quantity |
| `available_quantity` | Sellable quantity |
| `minimum_stock` | Minimum stock threshold |
| `cost_price` | Purchase cost per unit |
| `selling_price` | Selling price per unit |
| `sale_id` | Unique sale identifier |
| `customer_id` | Customer identifier |
| `customer_name` | Customer name |
| `total_amount` | Total transaction amount |
| `paid_amount` | Amount received |
| `pending_amount` | Outstanding amount |
| `payment_id` | Unique payment identifier |
| `payment_date` | Payment date |
| `created_at` | Record creation timestamp |
| `updated_at` | Last update timestamp |
| `user_id` | Authenticated Firebase user ID |
| `current_mode` | Selected application mode |

# 8. Standard Function Names

These are the agreed initial function names. Developers should not rename shared functions without team agreement.

## 8.1 Inventory Functions

File: `services/inventory_service.py`

```python
add_medicine(medicine_data)
update_medicine(medicine_id, medicine_data)
delete_medicine(medicine_id)
get_medicine_by_id(medicine_id)
get_all_medicines()
search_medicines(search_query)
get_total_medicine_count()
```

## 8.2 Batch Functions

File: `database/repositories/batch_repository.py`

```python
add_batch(batch_data)
update_batch(batch_id, batch_data)
delete_batch(batch_id)
get_batch_by_id(batch_id)
get_batches_by_medicine(medicine_id)
get_available_batches(medicine_id)
get_total_stock(medicine_id)
```

## 8.3 Sales Functions

File: `services/sales_service.py`

```python
record_sale(sale_data)
get_sale_by_id(sale_id)
get_all_sales()
get_sales_by_date(start_date, end_date)
calculate_sale_total(sale_items)
calculate_sale_profit(sale_items)
```

## 8.4 Credit Functions

File: `services/credit_service.py`

```python
create_credit_sale(credit_data)
record_credit_payment(credit_id, payment_data)
get_credit_by_id(credit_id)
get_all_credit_records()
get_pending_credits()
get_overdue_credits()
calculate_pending_amount(credit_id)
```

## 8.5 Expiry Functions

File: `services/expiry_service.py`

```python
get_expired_batches()
get_near_expiry_batches(days=30)
get_expiry_alerts()
is_batch_expired(expiry_date)
get_days_until_expiry(expiry_date)
```

## 8.6 Alert Functions

File: `services/alert_service.py`

```python
get_low_stock_medicines()
get_critical_stock_medicines()
get_out_of_stock_medicines()
generate_stock_alerts()
clear_stock_alert(alert_id)
```

## 8.7 Restock Functions

File: `services/restock_service.py`

```python
calculate_average_daily_sales(medicine_id)
estimate_stockout_date(medicine_id)
calculate_recommended_quantity(medicine_id)
get_restock_recommendations()
```

## 8.8 Mode Management Functions

File: `services/mode_manager.py`

```python
get_current_mode()
set_current_mode(mode)
is_offline_mode()
is_online_mode()
get_active_data_source()
```

## 8.9 Firebase Functions

File: `firebase/auth_service.py`

```python
sign_in_with_google()
sign_out()
get_current_user()
is_user_authenticated()
restore_auth_session()
```

File: `firebase/firestore_service.py`

```python
save_medicine_to_cloud(medicine_data)
update_medicine_in_cloud(medicine_id, medicine_data)
delete_medicine_from_cloud(medicine_id)
get_medicines_from_cloud()
save_sale_to_cloud(sale_data)
get_sales_from_cloud()
```

# 9. Database Design – SQLite

The initial database will contain the following tables.

## 9.1 medicines

| Column | Description |
|---|---|
| `medicine_id` | Primary key |
| `medicine_name` | Medicine name |
| `category` | Medicine category |
| `manufacturer` | Manufacturer |
| `minimum_stock` | Stock threshold |
| `created_at` | Creation timestamp |
| `updated_at` | Modification timestamp |

## 9.2 medicine_batches

| Column | Description |
|---|---|
| `batch_id` | Primary key |
| `medicine_id` | Foreign key |
| `batch_number` | Batch number |
| `manufacturing_date` | Manufacturing date |
| `expiry_date` | Expiry date |
| `quantity` | Current batch quantity |
| `cost_price` | Purchase cost per unit |
| `selling_price` | Selling price per unit |

## 9.3 sales

| Column | Description |
|---|---|
| `sale_id` | Primary key |
| `sale_date` | Transaction date |
| `total_amount` | Total selling amount |
| `total_cost` | Total cost |
| `total_profit` | Calculated profit |
| `payment_type` | Cash or credit |
| `customer_id` | Optional customer reference |

## 9.4 sale_items

| Column | Description |
|---|---|
| `sale_item_id` | Primary key |
| `sale_id` | Foreign key |
| `medicine_id` | Medicine reference |
| `batch_id` | Batch reference |
| `quantity` | Quantity sold |
| `cost_price_at_sale` | Historical unit cost |
| `selling_price_at_sale` | Historical unit selling price |
| `item_total` | Total selling amount |

## 9.5 customers

| Column | Description |
|---|---|
| `customer_id` | Primary key |
| `customer_name` | Customer name |
| `phone_number` | Contact number |

## 9.6 credits

| Column | Description |
|---|---|
| `credit_id` | Primary key |
| `sale_id` | Related sale |
| `customer_id` | Customer reference |
| `total_amount` | Original credit amount |
| `paid_amount` | Total payments received |
| `pending_amount` | Outstanding balance |
| `due_date` | Payment due date |
| `status` | Pending, partial or paid |

## 9.7 credit_payments

| Column | Description |
|---|---|
| `payment_id` | Primary key |
| `credit_id` | Related credit |
| `amount` | Payment received |
| `payment_date` | Payment date |
| `payment_method` | Payment method |

## 9.8 inventory_alerts

| Column | Description |
|---|---|
| `alert_id` | Primary key |
| `medicine_id` | Related medicine |
| `batch_id` | Optional batch reference |
| `alert_type` | Low stock, expiry, etc. |
| `message` | Alert message |
| `created_at` | Alert timestamp |
| `is_active` | Active status |

All tables must use appropriate foreign keys, constraints and indexes. The final schema will be implemented in `database/schema.py`.

# 10. Firebase Database Structure

Cloud data must be isolated by authenticated user.

```text
users/
    {user_id}/
        medicines/
            {medicine_id}

        medicine_batches/
            {batch_id}

        sales/
            {sale_id}

        sale_items/
            {sale_item_id}

        customers/
            {customer_id}

        credits/
            {credit_id}

        credit_payments/
            {payment_id}

        inventory_alerts/
            {alert_id}
```

Each user's records must be protected using Firebase Security Rules.

The application must never allow one user to read or modify another user's inventory.

# 11. Important Business Logic Rules

## 11.1 Batch-Level Inventory

- A medicine may contain multiple batches.
- Each batch has its own expiry date and quantity.
- Batch quantities must be maintained independently.
- Sales must identify the batch from which stock is deducted.

## 11.2 Sales History

- Every sale must be stored as a separate transaction.
- Previous sales must never be overwritten.
- Stock changes and sale records must be committed together.

## 11.3 Profit Calculation

Profit must use the prices recorded at the time of sale.

```text
Revenue = Quantity Sold × Selling Price at Sale

Cost = Quantity Sold × Cost Price at Sale

Profit = Revenue - Cost
```

Later changes to medicine prices must not affect historical transactions.

## 11.4 Credit Tracking

- Credit sales must be linked to their original sales.
- Payments must be stored separately.
- Partial payments must be supported.
- Pending amounts must be calculated accurately.
- Revenue reporting must distinguish sales value from money actually received.

## 11.5 Expiry Management

- Expired batches must be flagged.
- Expired batches must not be available for sale.
- Near-expiry alerts must use a configurable 30-day threshold.
- Stock reports must distinguish physical stock from sellable stock.

# 12. Standard Return Values and Error Handling

Shared service functions should use consistent return formats.

For successful operations:

```python
{
    "success": True,
    "message": "Operation completed successfully",
    "data": {}
}
```

For failed operations:

```python
{
    "success": False,
    "message": "Operation failed",
    "data": None
}
```

Expected error categories:

- `ValidationError`
- `DatabaseError`
- `AuthenticationError`
- `CloudConnectionError`
- `InventoryError`
- `InsufficientStockError`

Use exceptions internally where appropriate. The UI must display understandable error messages instead of raw tracebacks.

# 13. Module Responsibilities

| Module | Responsibility |
|---|---|
| `main.py` | Application entry point |
| `config/` | Settings and constants |
| `ui/` | PyQt5 pages, components, and styles |
| `database/` | SQLite database and repositories |
| `firebase/` | Google authentication and Firestore |
| `services/` | Business logic |
| `analytics/` | Calculations and charts |
| `reports/` | CSV and PDF generation |
| `barcode/` | Barcode scanning |
| `tests/` | Automated tests |
| `data/` | Local runtime data |

The UI must not directly execute SQL or Firestore queries. It should communicate through service functions.

# 14. Coding Guidelines

1. Follow the shared function and variable naming conventions.
2. Do not rename agreed functions without discussion.
3. Do not duplicate existing functionality.
4. Keep UI, database and business logic separate.
5. Validate user input before database operations.
6. Use parameterized SQL queries.
7. Use database transactions for operations that modify multiple records.
8. Use `Decimal` for financial calculations.
9. Store dates consistently in `YYYY-MM-DD` format.
10. Store timestamps in ISO 8601 format.
11. Never hardcode Firebase credentials.
12. Never upload local database files or private credentials to GitHub.
13. Write tests for important business logic.

# 15. Development Guidelines

- Each module should follow its assigned responsibility.
- Shared interfaces must remain consistent.
- Integration changes should be communicated before modifying shared functions.
- Database schema changes must be documented.
- All completed functionality must be tested before integration.
- `main` must contain stable, integrated code.

# 16. Project Scope

The initial version focuses on:

- Medicine inventory.
- Batch management.
- Sales transactions.
- Credit tracking.
- Expiry alerts.
- Stock alerts.
- Dashboard analytics.
- CSV and PDF reports.
- Independent Offline and Online modes.

Automatic synchronization and manual inventory transfer are outside the initial implementation scope.

---

**Document:** MediStock Development Idea & Guidelines  
**Version:** 1.0  
**Status:** Initial development reference

All developers should refer to this document before implementing or modifying shared modules.