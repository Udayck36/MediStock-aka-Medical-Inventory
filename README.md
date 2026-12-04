# MediStock – Smart Medical Inventory Management System

<p align="center">

**Smarter Inventory. Better Management. Less Waste.**

An offline-first medical inventory management desktop application with optional cloud connectivity.

</p>

---

## About MediStock

MediStock is a Python-based medical inventory management system designed to simplify and improve the management of medicines, stock levels, batches, sales and expiry dates.

It provides a centralized platform to monitor inventory, manage daily sales, track customer credit, identify stock shortages and analyze business performance.

MediStock supports two independent operating modes: Offline and Online, allowing users to manage inventory locally or through cloud storage.

## Problem Statement

Traditional medical inventory management often involves manual record keeping and disconnected systems, resulting in:

- Difficulty tracking medicine quantities and batches.
- Medicines expiring without timely notifications.
- Errors in inventory and sales calculations.
- Difficulty monitoring customer credit and pending payments.
- Limited visibility into revenue and profit.
- Dependence on internet connectivity for inventory access.

MediStock aims to address these challenges through an integrated and user-friendly inventory management solution.

## Key Features

### 1. Medicine Inventory Management
- Add, update, delete and search medicines.
- Maintain medicine categories and unique identifiers.
- Track multiple batches of the same medicine.
- Monitor stock quantities and minimum stock levels.

### 2. Batch and Expiry Management
- Track manufacturing and expiry dates.
- Identify expired and near-expiry medicines.
- Exclude expired batches from sellable stock.
- Generate expiry-related alerts and reports.

### 3. Sales Management
- Record individual sales transactions.
- Automatically update inventory after sales.
- Maintain detailed sales history.
- Calculate revenue, cost and profit.

### 4. Credit Management
- Record credit sales and customer details.
- Track due dates and pending payments.
- Support partial payments.
- Identify overdue customer balances.

### 5. Smart Stock Monitoring
- Low-stock and critical-stock alerts.
- Out-of-stock identification.
- Stock replenishment recommendations.
- Estimated stockout dates based on historical sales.

### 6. Dashboard and Analytics
- Total medicines and stock quantities.
- Sales and revenue summaries.
- Profit and loss analysis.
- Top-selling medicines.
- Daily and monthly sales charts.

### 7. Reports and Export
- Inventory reports.
- Sales reports.
- Expiry reports.
- CSV and PDF export.

### 8. Additional Features
- Light and dark themes.
- Notifications and alerts.
- Optional barcode scanning.
- Offline and cloud-based inventory access.

## Operating Modes

MediStock supports two independent operating modes.

| Feature | Offline Mode | Online Mode |
|---|---|---|
| Database | SQLite | Firebase Firestore |
| Internet | Not required | Required |
| Authentication | Not required | Google Sign-In |
| Data storage | Local device | Cloud |
| Inventory access | Local inventory | User-specific cloud inventory |

### Offline Mode
- Works without an internet connection.
- Stores inventory data in a local SQLite database.
- Does not require Google authentication.
- Inventory remains on the local device.

### Online Mode
- Uses Google Sign-In through Firebase Authentication.
- Stores inventory data in Firebase Cloud Firestore.
- Provides access to authenticated users' cloud inventory.
- Requires an internet connection.

### Data Transfer and Synchronization

- Automatic synchronization between Offline and Online inventories is disabled.
- Both inventories remain independent.
- Manual inventory data transfer is planned as a possible future feature.
- Any future transfer must be explicitly initiated and confirmed by the user.
- Duplicate records and conflicting data must be handled safely.

## Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python |
| Desktop GUI | PyQt5 |
| Local Database | SQLite |
| Cloud Database | Firebase Cloud Firestore |
| Authentication | Firebase Authentication |
| Data Analysis | Pandas |
| Data Visualization | Matplotlib |
| Barcode Scanning | OpenCV |
| Version Control | Git and GitHub |

## System Architecture

MediStock follows a modular architecture that separates the user interface, business logic, database operations and analytics.

```text
                    MediStock
                        |
                  PyQt5 Interface
                        |
                   Mode Manager
                   /          \
                  /            \
           Offline Mode      Online Mode
                |                 |
             SQLite          Firebase Auth
                                  |
                            Cloud Firestore
```

The selected operating mode determines which data source is used. Both modes maintain independent inventories.

## Project Structure

```text
MediStock/
│
├── main.py
├── requirements.txt
│
├── config/
│   ├── settings.py
│   └── constants.py
│
├── ui/
│   ├── main_window.py
│   ├── dashboard.py
│   ├── inventory.py
│   ├── medicine_form.py
│   ├── sales.py
│   ├── credit.py
│   ├── login.py
│   ├── mode_switch.py
│   ├── styles.py
│   └── components/
│
├── database/
│   ├── sqlite_manager.py
│   ├── schema.py
│   └── repositories/
│
├── firebase/
│   ├── firebase_config.py
│   ├── auth_service.py
│   ├── firestore_service.py
│   └── session_manager.py
│
├── services/
│   ├── mode_manager.py
│   ├── inventory_service.py
│   ├── sales_service.py
│   ├── credit_service.py
│   ├── expiry_service.py
│   ├── alert_service.py
│   └── restock_service.py
│
├── analytics/
│   ├── sales_analytics.py
│   ├── inventory_analytics.py
│   ├── profit_analysis.py
│   └── chart_manager.py
│
├── reports/
│   ├── csv_export.py
│   ├── pdf_export.py
│   └── expiry_report.py
│
├── barcode/
│   └── scanner.py
│
├── tests/
│
└── data/
```

## 4. Team Responsibilities

| Member | Responsibility | Share |
|---|---|---:|
| Uday | Frontend and integration | 40% |
| Sukumar | Backend, database and Firebase | 40% |
| Keshav | Analytics and charts | 10% |
| Shivadhathan | Reports, barcode and testing | 10% |

## 5. Branch Management

- `main` – Stable and integrated code.
- `feature/ui-development` – Frontend.
- `feature/backend-firebase` – Backend and cloud.
- `feature/analytics` – Analytics and charts.
- `feature/reports-testing` – Reports and testing.

Never push unfinished work directly to `main`. Use Pull Requests for integration.

## 6. Coding Standards

- Functions and variables: `snake_case`
- Classes: `PascalCase`
- Constants: `UPPER_SNAKE_CASE`
- Database IDs: strings.
- Dates: `YYYY-MM-DD`
- Timestamps: ISO 8601.
- Use `Decimal` for financial calculations.
- Follow MediStock Development Contract Version 1.0 for shared function names, parameters, fields and return types.

## 7. Architecture Rules

1. UI modules must not execute SQL or Firestore queries directly.
2. UI modules must call service functions.
3. Services must use the active data-source abstraction.
4. Offline mode must use SQLite only.
5. Online mode must use Firebase only.
6. Cloud failures must not silently switch the application to Offline mode.
7. Automatic synchronization is disabled.
8. Manual inventory transfer may be supported as an explicit user-initiated operation.
9. Historical sales must preserve prices and costs at the time of sale.
10. Expired batches must not be included in sellable stock.
11. Never commit database files, credentials, tokens or private configuration to GitHub.

## 8. Development Workflow

1. Pull the latest changes from `main`.
2. Work only on your assigned feature branch.
3. Test your changes.
4. Commit with a meaningful message.
5. Push your branch.
6. Create a Pull Request.
7. Wait for review and approval before merging.

## 9. Project Goal

Build a reliable, user-friendly medical inventory management system with independent offline and online operation, optional manual data transfer, accurate inventory tracking and useful business analytics.
