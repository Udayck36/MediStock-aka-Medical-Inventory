# MediStock – System Architecture

**Version:** 1.0  
**Architecture:** Modular, Offline-First, Cloud-Enabled  
**Status:** Under Development

---

# 1. Architecture Overview

MediStock follows a modular architecture that separates the graphical interface, business logic, database operations, authentication and analytics.

The application supports two independent operating modes:

- Offline Mode – SQLite local database.
- Online Mode – Firebase Authentication and Cloud Firestore.

The selected mode determines which data source is accessed.

# 2. High-Level Architecture

```text
                   MEDISTOCK
                       |
                 PyQt5 GUI Layer
                       |
                 Service Layer
                       |
                  Mode Manager
                   /        \
                  /          \
           OFFLINE MODE    ONLINE MODE
                |               |
          SQLite Database   Firebase Auth
                                |
                          Cloud Firestore
```

# 3. Application Layers

## 3.1 Presentation Layer

Location: `ui/`

Responsible for:
- Dashboard display.
- Medicine inventory screens.
- Medicine entry forms.
- Sales screens.
- Credit management.
- Login interface.
- Offline/Online mode switch.
- Notifications and alerts.

The UI communicates with the service layer and must not directly execute database queries.

## 3.2 Business Logic Layer

Location: `services/`

Responsible for:
- Medicine management.
- Batch management.
- Sales processing.
- Credit calculations.
- Expiry checking.
- Stock alerts.
- Restock recommendations.
- Selecting the appropriate data source.

## 3.3 Data Access Layer

Locations:
- `database/`
- `firebase/`

Responsible for:
- SQLite database operations.
- Firebase authentication.
- Firestore data operations.
- Retrieving and saving inventory records.

## 3.4 Analytics Layer

Location: `analytics/`

Responsible for:
- Sales analysis.
- Inventory analysis.
- Profit calculations.
- Charts and visualizations.

## 3.5 Reporting Layer

Location: `reports/`

Responsible for:
- CSV exports.
- PDF exports.
- Inventory reports.
- Expiry reports.
- Sales reports.

# 4. Offline Mode Workflow

```text
User Launches Application
          |
     Select Offline
          |
     Mode Manager
          |
    SQLite Database
          |
     Service Layer
          |
       PyQt5 UI
          |
     Display Results
```

Rules:

1. No internet connection is required.
2. Google authentication is not required.
3. All inventory operations use SQLite.
4. Data remains stored locally.
5. Database transactions must protect critical operations.

# 5. Online Mode Workflow

```text
User Launches Application
          |
      Select Online
          |
    Check Saved Session
          |
     Authenticated?
       /       \
     Yes        No
      |          |
      |     Google Sign-In
      |          |
      |      Firebase Auth
      |          |
      +----------+
           |
     Mode Manager
           |
     Cloud Firestore
           |
      Service Layer
           |
         PyQt5
           |
      Display Results
```

Rules:

1. Internet connectivity is required.
2. Google authentication is required initially.
3. A valid saved session should be restored on subsequent launches.
4. Cloud data must be isolated by user ID.
5. Authentication failure must be handled safely.
6. Cloud connection failures must not silently switch to Offline Mode.

# 6. Mode Switching Architecture

A dedicated mode manager controls the selected operating mode.

File: `services/mode_manager.py`

Functions:

```python
get_current_mode()
set_current_mode(mode)
is_offline_mode()
is_online_mode()
get_active_data_source()
```

Possible mode values:

```python
OFFLINE_MODE = "offline"
ONLINE_MODE = "online"
```

Switching modes must:

- Update the active data source.
- Preserve the previous mode's data.
- Avoid automatic synchronization.
- Require authentication when entering Online Mode without a valid session.
- Prevent operations from accidentally writing to the wrong database.

# 7. Database Architecture

## 7.1 SQLite

Location: `data/inventory.db`

SQLite stores:

- Medicines.
- Medicine batches.
- Sales.
- Sale items.
- Customers.
- Credit records.
- Credit payments.
- Inventory alerts.

SQLite operations should use repositories.

## 7.2 Firebase Firestore

Cloud structure:

```text
users/
    {user_id}/
        medicines/
        medicine_batches/
        sales/
        sale_items/
        customers/
        credits/
        credit_payments/
        inventory_alerts/
```

Each authenticated user accesses only their own data.

Firebase Security Rules must enforce user-level isolation.

# 8. Important Transaction Workflows

## 8.1 Medicine Addition

```text
User Input
    |
Validate Medicine
    |
Validate Batch
    |
Active Repository
    |
Save Medicine and Batch
    |
Display Success
```

## 8.2 Sales Processing

```text
Select Medicine
      |
Select Valid Batch
      |
Enter Quantity
      |
Check Available Stock
      |
Calculate Revenue and Cost
      |
Save Sale and Sale Items
      |
Deduct Batch Quantity
      |
Commit Transaction
      |
Display Success
```

Sale recording and stock deduction must be atomic.

For SQLite, use database transactions. For Firestore, use a transaction or equivalent safe atomic operation.

## 8.3 Credit Payment

```text
Select Pending Credit
        |
Enter Payment Amount
        |
Validate Amount
        |
Create Payment Record
        |
Update Paid Amount
        |
Calculate Pending Amount
        |
Update Credit Status
```

Credit payments must remain separate from the original sale transaction.

## 8.4 Expiry Checking

```text
Retrieve Medicine Batches
          |
    Check Expiry Dates
          |
     /          \
  Expired     Near Expiry
     |            |
 Flag Batch    Generate Alert
     |            |
 Exclude from Sellable Stock
```

# 9. Data Synchronization Policy

MediStock does not perform automatic synchronization between Offline and Online databases.

Current implementation:

- Offline data remains in SQLite.
- Online data remains in Firestore.
- Mode switching does not transfer records.
- Each mode operates independently.

Future possibility:

- User-initiated manual inventory transfer.
- Duplicate record detection.
- Conflict resolution.
- Confirmation before importing records.

Manual transfer is not part of Version 1.0 implementation.

# 10. Security Architecture

- Google authentication for Online Mode.
- Firebase Security Rules for user-specific cloud access.
- Parameterized SQLite queries.
- No hardcoded credentials.
- No private configuration files committed to GitHub.
- Local database excluded from Git tracking.
- Input validation before database operations.

# 11. Error Handling

The application must handle:

- Invalid user input.
- Database connection errors.
- Insufficient stock.
- Expired batches.
- Firebase authentication errors.
- Cloud connectivity failures.
- Invalid transaction requests.

Errors should be logged appropriately and displayed through understandable UI notifications.

# 12. Application Execution Flow

```text
main.py
   |
Initialize Application
   |
Load Configuration
   |
Initialize Mode Manager
   |
Check Selected Mode
   |
Initialize Required Data Source
   |
Restore Online Session if Required
   |
Launch Main Window
   |
Display Dashboard
```

# 13. Design Principles

1. Modular architecture.
2. Separation of concerns.
3. Independent Offline and Online storage.
4. Reusable business logic.
5. Consistent naming conventions.
6. Transaction-safe inventory updates.
7. Secure cloud access.
8. Maintainable and testable code.

---

**Document:** MediStock System Architecture  
**Version:** 1.0  
**Status:** Initial architecture specification