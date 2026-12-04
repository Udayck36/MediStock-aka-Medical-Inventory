# MediStock-aka-Medical-Inventory
Offline-first medical inventory management system with optional Firebase cloud access.

# MediStock – Medical Inventory Management System

## 1. Project Overview

MediStock is an offline-first medical inventory management desktop application built using Python. It helps manage medicines, batches, stock levels, sales, credit payments, expiry alerts and inventory analytics.

The application supports two operating modes:

- **Offline Mode:** Uses a local SQLite database. No internet or Google login required.
- **Online Mode:** Uses Google Authentication and Firebase Cloud Firestore.

### Data Synchronization

- **Automatic Synchronization:** Not enabled. Offline and Online inventories remain independent.
- **Manual Synchronization:** Users may be able to manually transfer or import/export inventory data between Offline and Online modes.
- Manual transfers must be explicitly initiated by the user, with appropriate confirmation and validation.
- Manual transfers must not silently overwrite existing records.

## 2. Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python |
| Desktop Interface | PyQt5 |
| Local Database | SQLite |
| Cloud Database | Firebase Cloud Firestore |
| Authentication | Firebase Authentication |
| Charts | Matplotlib |
| Data Analysis | Pandas |
| Barcode Scanning | OpenCV (optional) |
| Version Control | Git and GitHub |

## 3. Project Structure

```text
MediStock/
├── main.py
├── requirements.txt
├── config/
├── ui/
│   └── components/
├── database/
│   └── repositories/
├── firebase/
├── services/
├── analytics/
├── reports/
├── barcode/
├── tests/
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
