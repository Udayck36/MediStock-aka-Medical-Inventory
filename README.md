# MediStock – Smart Medical Inventory Management System

<p align="center">

**Smarter Inventory. Better Management. Less Waste.**

An offline-first medical inventory management desktop application with optional cloud connectivity.

</p>

---

## About MediStock

MediStock is a Python-based medical inventory management system designed to simplify and improve the management of medicines, stock levels, batches, sales and expiry dates.

The application includes a straightforward desktop interface for managing inventory, sales, customers, credit, reports, and settings.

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
- Define a smallest stock unit and pack conversion (for example, 1 sheet = 15 tablets).
- Enter opening stock and batch purchase/selling prices by unit or pack; pack prices are normalized to the smallest unit.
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
- Generate a live report of expired batches, upcoming expiries, and restock recommendations.
- Generate CSV or landscape PDF exports from current report data, including when there are no findings.

### 8. Additional Features
- Light and dark themes with sage, blue, violet, and amber accent colors.
- Muted glass-style surfaces over a subtle application background image.
- Custom MediStock application icon.
- Comfortable and compact interface density.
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

MediStock follows a modular architecture that separates the desktop interface, business logic, database operations and analytics.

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
│   ├── pages/
│   ├── components/
│   └── styles.py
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

## Installation and Setup

### Prerequisites

- Python 3.10 or later.
- Git.
- Visual Studio Code (recommended).

### Clone the Repository

```bash
git clone https://github.com/Udayck36/MediStock-aka-Medical-Inventory.git
```

### Navigate to the Project

```bash
cd MediStock-aka-Medical-Inventory
```

### Create a Virtual Environment

```bash
python -m venv .venv
```

### Activate the Virtual Environment

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

### Install Dependencies

```bash
pip install -r requirements.txt
```

### Run the Application

```bash
python main.py
```

*Note: MediStock is currently under development. Execution and installation instructions will be finalized as implementation progresses.*

## Future Enhancements

- Manual Offline-to-Online inventory transfer.
- Improved inventory forecasting.
- Advanced sales and business analytics.
- Enhanced barcode-based medicine identification.
- More detailed reports and insights.
- Additional user and access management capabilities.

## Documentation

| Document | Description |
|---|---|
| `DEVELOPMENT_IDEA.md` | Project development guidelines, shared naming conventions and function definitions. |
| `ARCHITECTURE.md` | Detailed system architecture, database design and workflows. |

## Project Status

**Currently under development.**

MediStock is being developed with an emphasis on modular architecture, reliable inventory tracking, accurate sales management and independent Offline and Online operation.

## License

License details will be added in a future release.