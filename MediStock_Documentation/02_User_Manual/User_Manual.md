# MediStock — Complete User Manual

**Application:** MediStock — Medical Inventory Management System  
**Version:** 1.0.0  
**Document Date:** 20 December 2026  
**Audience:** Medical Store Owners, Pharmacists, and Counter Staff (Non-Technical)

---

## 1. Welcome to MediStock

MediStock helps you manage medicines, batches, expiry dates, daily sales, customer credit balances, suppliers, reports, and backups on your Windows computer.

You **do not** need to install Python, SQLite, or any extra technical software. Your store records work completely **offline** in Guest Mode and are stored safely on your computer at `%LOCALAPPDATA%\MediStock\`.

> **Note on Screenshots:** All application screenshots in this manual use sample demonstration data created in an isolated test workspace.

---

## 2. Installing MediStock

1. Locate the installer file **`MediStock_Setup.exe`**.
2. Double-click **`MediStock_Setup.exe`**.
   - *What to expect:* The **Welcome to MediStock Setup** wizard opens. If Windows shows an "Unknown publisher" SmartScreen prompt (because the current build is unsigned), click **More info → Run anyway** only if you trust the source of your installer.
3. Click **Next**.
4. Review the installation folder (default: `%LOCALAPPDATA%\Programs\MediStock`). Click **Browse...** if you want a different folder, then click **Next**.
   - *Important:* Do **not** try to install program files into `%LOCALAPPDATA%\MediStock\`; Setup blocks that folder to protect your store data.
5. Choose which shortcuts to create (both are checked by default):
   - **Create a Desktop shortcut**
   - **Create a Start Menu shortcut**
   Click **Next**.
6. Review your choices on the **Ready to Install** page and click **Install**.
7. Wait for the progress bar to finish. When the completion screen says **"MediStock has been successfully installed."**, leave **Launch MediStock** checked and click **Finish**.

![MediStock Installation Wizard](../Assets/Screenshots/16_installation_wizard.png)

---

## 3. First Launch & Choosing Your Mode

When MediStock opens for the first time:

1. MediStock automatically creates its local database folders under `%LOCALAPPDATA%\MediStock\`.
2. You immediately land on the **Dashboard** in **Guest Mode · Local Workspace** (`OFFLINE MODE` / `● LOCAL MODE`).
3. You can start adding medicines and recording sales right away — no account or internet required.

| Mode | Best For | Internet Required? | Cloud Backup / Sync | Email Alerts |
|---|---|---|---|---|
| **Guest Mode** | Single PC, 100% offline medical store | No | No (local only) | No (Desktop popups only) |
| **Signed-In Account** | Cloud backup, multiple devices, email alerts (up to 5 accounts) | Only when syncing or emailing | Yes (Firebase Firestore) | Yes (Resend or Gmail SMTP) |

---

## 4. Using Guest Mode (Offline)

- Look at the bottom-left sidebar: you will see a **`G`** badge, **Guest Mode · Local Workspace**, and **`● LOCAL MODE`**.
- Everything you save in Guest Mode is stored locally in `%LOCALAPPDATA%\MediStock\guest\guest.db`.
- Guest Mode never uploads your inventory to the internet and is never erased when you restart Windows, update MediStock, or sign in to a separate account.
- Desktop low-stock and expiry popups still work offline in Guest Mode.

---

## 5. Account Registration, Login & Password Reset

To use cloud sync or automated email alerts, sign in with a Firebase account:

1. Click the **`OFFLINE MODE`** toggle in the left sidebar (or click **`⇄  Switch`** → **`＋  Add Account`**).
   - *What to expect:* The **Sign In** dialog opens (up to **5 authenticated accounts** can be saved on one PC).
2. **To register a new account:**
   - Click the **Create Account** tab.
   - Enter your email address, a password (**minimum 6 characters**), and confirm the password.
   - Click **Create Account & Activate Online Mode**.
3. **To sign in to an existing account:**
   - On the **Sign In** tab, enter your email and password.
   - Click **Sign In & Activate Online Mode**.
4. **If you forgot your password:**
   - Type your email address into the email box on the **Sign In** tab.
   - Click **Forgot Password?**.
   - *What to expect:* MediStock sends a password-reset link to your email via Firebase Authentication.
5. **If Guest Mode already contains medicines:** When signing in to a **new** account for the first time, MediStock opens the **Guest Transition** dialog with two choices:
   - **A. Synchronize Existing Inventory:** Shows a summary of medicines/batches/customers/suppliers, creates a backup of Guest Mode, and copies eligible catalog records into your new account workspace. *(Note: historical sales and credit records are **not** migrated automatically.)*
   - **B. Start Fresh (Keep Guest Separate):** Leaves your Guest Mode inventory untouched and opens a clean new workspace for your account.

![MediStock Login Dialog](../Assets/Screenshots/01_login_screen.png)

---

## 6. Signing In with Google

1. Open the **Sign In** dialog.
2. Click **G   Continue with Google**.
3. Your web browser opens so you can choose your Google account and approve sign-in (times out after 180 seconds if cancelled).
4. Return to MediStock; your session activates automatically and is saved securely in Windows Credential Manager.

> **Requirement:** Google Sign-In requires `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` configured in an external `.env` file placed in `%LOCALAPPDATA%\MediStock\`. If not configured, email/password sign-in remains available.

---

## 7. Exploring the Dashboard

Click **Dashboard** in the left sidebar (or press **`Ctrl+K`** to use **Quick Jump**).

- **4 KPI Cards (clickable shortcuts):**
  - **TOTAL MEDICINES:** Count of active registered medicines.
  - **AVAILABLE STOCK:** Total sellable (unexpired) units across all batches.
  - **LOW STOCK:** Medicines needing restock (critical + low counts).
  - **EXPIRED / EXPIRING:** Count of expired batches and batches expiring within the warning window (default 30 days).
- **Sales Overview:** 7-day trend chart comparing earnings (revenue) and cost, plus current month earnings and sale count.
- **Stock Health:** Ring chart and large legend showing six live categories — **Healthy Stock**, **Low Stock**, **Critical Stock**, **Expiring Soon**, **Expired Stock**, and **Out of Stock**.
- **Recent Activities:** Shows the 3 most recent recorded sales.
- **Order Status:** Lists the 5 latest sales invoices. **Double-click any row** to open its invoice details dialog.
- **Refresh button (`⟳  Refresh`):** Reloads all dashboard KPIs and charts from SQLite.

![MediStock Dashboard (Dark / Sage Theme)](../Assets/Screenshots/02_dashboard.png)

---

## 8. Inventory & Medicine Management

Click **Inventory** in the left sidebar. The top segmented bar switches between **Medicines & Batches** and **Suppliers & Auto-PO**.

![MediStock Inventory Management](../Assets/Screenshots/03_inventory.png)

### Adding a New Medicine
1. Click **`＋  Add Medicine`**.
2. Fill in **Name**, **Category**, **Manufacturer**, and optional **Description**.
3. Enter a **Barcode** manually, click **`⌁ Scan`** to use your camera, or click **`Auto`** to generate a valid EAN-13 code (`890...`).
4. Set unit conversions:
   - **Smallest inventory unit (singular):** e.g., `tablet` or `capsule` (default `tablet`).
   - **Pack name (singular):** e.g., `sheet`, `strip`, or `box` (default `sheet`).
   - **Units in each pack:** e.g., `15` (so 1 sheet = 15 tablets).
5. Set **Minimum stock** (in smallest units) to trigger low-stock alerts.
6. Keep **Add opening batch, price, and quantity now** turned ON to enter your first batch immediately (Batch number, Expiry date, Opening packs, Loose units, Price per unit or per pack, Purchase price, Selling price). Check the live **Stock conversion** preview.
7. Click **Save**.
   - *Validation:* Selling price must be greater than or equal to purchase price, and expiry date must not be in the past.

![Add Medicine Dialog](../Assets/Screenshots/04_add_medicine_dialog.png)

### Editing, Filtering & Deactivating Medicines
- **Search & filter:** Type in the search box (matches name, barcode, active batch, or manufacturer), filter by **Category**, or toggle **Low Stock** / **Nearing Expiry**.
- **Edit:** Click **Edit** on a medicine card, adjust fields, and save.
- **Deactivate:** Click **Deactivate** and confirm. Deactivating hides the medicine from active stock while preserving historical sales and batch records.

---

## 9. Batch Management (Multiple Batches per Medicine)

MediStock tracks every batch of a medicine **independently** so an expiring batch is never hidden by a newer healthy batch.

### Adding a Batch / Restocking
1. Click **`＋  New Batch`** (or click **`Batch Actions ▾` → `Add / restock batch`**).
2. Select the **Medicine**, enter **Batch number**, **Manufacturing date**, **Expiry date**, **Received date**, **Quantity (packs)**, **Loose units**, and prices (unit or pack).
3. Click **Save**.
   - *What to expect:* The batch appears under the medicine's **Active Batches & Lot Intelligence** panel (`BATCH ID`, `EXPIRY`, `QUANTITY & UNIT ECONOMICS`, `TRACEABILITY`), total available stock updates, and alert checks run automatically.

![Add Batch Dialog](../Assets/Screenshots/05_add_batch_dialog.png)

### Editing or Removing a Batch
1. Click the medicine card to view its lots in **Active Batches & Lot Intelligence**, then choose the batch in the selector dropdown.
2. Click **`Batch Actions ▾`**:
   - **Edit selected batch:** Update batch number, expiry date, quantity, purchase price, or selling price (saving immediately re-evaluates expiry/stock alerts).
   - **Remove selected batch:** Soft-removes the batch after confirmation while keeping historical sales intact.

---

## 10. Barcode Scanning

MediStock supports three ways to scan barcodes:

1. **USB Barcode Scanner:** Click into the barcode search/entry box (on **Inventory** or **Sales**) and scan the item — USB scanners type the code like a keyboard and press Enter.
2. **Webcam Live Scan:** Click **`⌁  Scan Barcode`** (Inventory), **`⌁ Scan`** (Add/Edit Medicine), or **`⌁  Scan / Add`** with an empty box (Sales). Hold the barcode in front of the camera; green corner brackets highlight detected codes. The camera scans continuously until you find a match or close the dialog.
3. **Scan from Image File:** Use the image option inside the barcode scanner dialog to decode a photo (supports EAN-13, QR, and other formats via ZXing-C++ with OpenCV fallback).

*What to expect on Sales:* A matched barcode selects the earliest-expiring sellable batch (**FEFO**) and adds 1 unit to the cart automatically.

---

## 11. Recording Sales

Click **Sales** in the left sidebar. Only **unexpired batches with stock > 0** appear for sale.

1. **Add items to cart:**
   - *Quick scan:* Scan or type a barcode and press **Enter** / **`⌁  Scan / Add`**.
   - *Manual pick:* Choose a **Medicine / batch**, enter **Quantity**, select unit or pack basis, and click **Add to cart**.
2. **Adjust the order:** Select a cart line and click **`− 1`**, **`+ 1`**, **Edit quantity** (or double-click the row), or **Remove item**. MediStock prevents selling more units than available in the batch.
3. **Choose payment & customer:**
   - Select **Payment**: **`cash`** or **`credit`**.
   - If **`credit`**, you **must** choose a **Customer** and set a **Due** date.
4. Click **Complete sale**.
   - *What to expect:* Stock deducts atomically from the batch, a sale invoice number (e.g., `Sale #0001`) toast appears, the cart clears, Dashboard KPIs refresh, and low-stock notifications re-evaluate automatically.

![MediStock Sales Page](../Assets/Screenshots/07_sales.png)

---

## 12. Restocking via Suppliers & Auto-PO

Open **Inventory → Suppliers & Auto-PO**.

1. Click **`＋  Add Supplier`** and enter supplier name, contact person, phone, email, preferred categories, and lead time (days).
2. Click **`⚡  Auto-Generate POs`** to create draft Purchase Orders for medicines at or below minimum stock.
3. Select a PO row and click **Mark Ordered** once sent to the vendor.
4. When stock arrives, select the PO and click **`✓  Receive & Restock`**.
   - *What to expect:* Stock is received into Inventory and Dashboard quantities update immediately.

![Suppliers and Auto-PO Panel](../Assets/Screenshots/06_suppliers_po.png)

---

## 13. Customers & Customer Credit

### Managing Customers
1. Click **Customers** in the sidebar.
2. Search by name, phone, or email, or click **`＋  Add customer`** to add Name, Phone, Email, and Address.
3. Select a row and click **Edit selected** or **Remove customer**. *(Customers with unpaid `pending` or `partial` credit balances cannot be deleted.)*

![Customers Page](../Assets/Screenshots/08_customers.png)

### Managing Credit Balances
1. Click **Credit** in the sidebar.
2. Filter by **All**, **pending**, **partial**, or **paid**, or search by customer name.
3. Select an open credit row and click **Record payment**.
4. Enter the payment **Amount** (up to the pending balance) and select the payment **Method** (`cash`, `UPI`, `card`, or `bank transfer`).
5. Save the payment. The credit status updates automatically to **`partial`** or **`paid`**.

![Credit Management Page](../Assets/Screenshots/09_credit.png)

---

## 14. Analytics & Sales Forecasting

Click **Analytics** in the sidebar and choose among three tabs:

- **Overview:** Summary bar chart and 10 live store KPI cards.
- **ML Sales Forecast:** Revenue forecast (Ridge Seasonal Regression + Exponential Moving Average), confidence band, trend direction (`Growing` / `Steady` / `Declining`), and per-medicine demand / days-until-stockout / recommended order table.
- **Financial Analytics:** Revenue, COGS, gross profit, net margin %, inventory cost vs retail valuation, expired/expiring risk value, credit collection rate, and top profitable medicines.

![ML Sales Forecast Panel](../Assets/Screenshots/10_analytics_forecast.png)

---

## 15. Generating & Exporting Reports

1. Click **Reports** in the sidebar.
2. Choose a scope: **All Inventory & Alerts**, **Expiry & Restock Alerts Only**, or **Sales & Profit Summary**.
3. Click **Generate Report** to preview all rows on screen.
4. Click one of the export buttons and choose a save location:
   - **Download TXT:** Formatted fixed-width plain-text report.
   - **Download CSV:** Spreadsheet-friendly CSV (UTF-8 with BOM, opens cleanly in Excel).
   - **Download PDF:** Landscape A4 printable PDF generated by ReportLab (`₹` displayed as `Rs.`).

> **Note:** Direct `.xlsx` (Excel workbook) export is **not** currently implemented; use **Download CSV** to open reports in Microsoft Excel.

![Reports Page](../Assets/Screenshots/11_reports.png)

---

## 16. Notifications (Desktop & Email)

MediStock monitors **5 alert types** independently:
1. **Out of Stock** (`available_stock == 0`)
2. **Expired** (per individual batch past expiry date)
3. **Critical Stock** (at or below 0.5× minimum stock)
4. **Expiring Soon** (per individual batch within warning days, default 30)
5. **Low Stock** (at or below minimum stock)

- **Windows desktop popups** appear automatically for both **Guest** and **authenticated** users while MediStock is running (ensure Windows Do Not Disturb / Focus Assist allows notifications). Multiple rapid alerts are staggered 3.5 seconds apart so Windows does not overwrite earlier popups.
- **Duplicate prevention:** MediStock remembers active alert conditions so refreshing pages or restarting the app does **not** repeat unchanged alerts. If a batch moves from *Expiring Soon* to *Expired*, or recovers and drops low again, a new alert fires.
- **Independent channels:** Disabling or failing email delivery **never** stops desktop popups, and disabling desktop popups **never** stops email delivery.

---

## 17. Email & SMS Alert Configuration

Open **Settings → Email & SMS Alerts**.

![Email and SMS Alerts Settings](../Assets/Screenshots/13_settings_notifications.png)

- Toggle **Enable Windows desktop notifications** and **Enable automated email notifications** independently.
- **Email alerts require an authenticated Firebase account** (Guest Mode disables email fields and shows desktop-only status). Alerts are sent to your signed-in Firebase account email only **while MediStock is open**.

### Option A: Gmail SMTP (Recommended for Store Owners)
1. Turn on 2-Step Verification on your Google account and create a **16-character Google App Password** (never use your regular Gmail password).
2. In MediStock, set **Email Provider** to **Gmail SMTP**.
3. Verify **SMTP Host** (`smtp.gmail.com`) and **SMTP Port** (`587`).
4. Enter your Gmail address in **SMTP Username** and paste your 16-character App Password into **SMTP App Password** (saved securely in **Windows Credential Manager**, never in plain files).
5. Click **Save Alert Channels**, then click **Send Test Email** to confirm delivery.

### Option B: Resend API
1. Requires an optional external `.env` file in `%LOCALAPPDATA%\MediStock\` containing `RESEND_API_KEY` and `RESEND_FROM_EMAIL` (e.g., `onboarding@resend.dev`).
2. Select **Resend** in **Email Provider** to view sender email and `Configured` / `Not Configured` status (your API key is never displayed).
3. Click **Send Test Email**. *(Note: Resend's testing sender `onboarding@resend.dev` can only deliver to your verified Resend account email.)*

### Optional SMS Webhook
- Enter **SMS Phone To** and **SMS Webhook URL** (external gateway endpoint), then click **Save Alert Channels**. Without a webhook URL, SMS entries are recorded locally as `queued_local`.

---

## 18. Backup, Verify & Restore

Open **Settings → Backups & Audit**.

![Backups and Audit Panel](../Assets/Screenshots/14_settings_backups_audit.png)

1. **Create Backup Now:** Runs a safe SQLite online backup with a `.sha256` verification checksum inside `%LOCALAPPDATA%\MediStock\backups\guest\` (or `backups\accounts\{uid}\`).
2. **Verify Selected:** Checks the SHA-256 checksum (if present) and runs SQLite `PRAGMA integrity_check`.
3. **Restore Selected / Restore File…:** Verifies the backup first, automatically takes a `pre_restore` safety backup of your current database, restores the selected `.db` file, and reloads the workspace.
4. **Immutable Audit Log:** Displays the latest 60 recorded actions (creates, updates, sales, payments, POs) which cannot be modified or deleted.

---

## 19. Settings, Appearance & Themes

Open **Settings → Appearance & Core**.

![Settings — Appearance and Core](../Assets/Screenshots/12_settings_appearance.png)

- **Themes:** `Dark` (default) or `Light`
- **Accent colors:** `Sage` (default), `Ocean blue`, `Soft violet`, `Warm amber`
- **Interface density:** `Comfortable` (default) or `Compact`
- **Operations:** **Currency** (`INR ₹`, `USD $`, `EUR €`, `GBP £`), **Low-stock limit** (default `10`), **Expiry warning (days)** (default `30`), and master **Enable inventory alerts** checkbox.
- Changes preview immediately! Click **Save settings** to persist them across restarts.

![MediStock Dashboard — Light Theme](../Assets/Screenshots/15_dashboard_light_theme.png)

---

## 20. Online / Offline Mode & Sync Toggle

- **Offline / Online Toggle (`OFFLINE MODE` / `ONLINE MODE`):** Signed-in users can switch offline at any time without losing their saved session. Toggling back online checks internet connectivity and refreshes tokens automatically if needed.
- **`AUTO SYNC` / `MANUAL` Toggle (authenticated users only):**
  - **`AUTO SYNC`:** Pushes queued local changes automatically after a short debounce and polls every 15 seconds.
  - **`MANUAL`:** Shows the **`↻  Sync Now`** button so you control when cloud sync runs.
- **Closing MediStock:** If you have unsynchronized changes when closing the window, MediStock offers **Sync & Exit**, **Save Local & Exit**, or **Cancel** (in Guest Mode, it flushes local SQLite and closes immediately).

---

## 21. Multi-Branch Synchronization & Mobile App Bridge

- **Settings → Multi-Branch Sync:** Register branch codes/locations and export local `branch_snapshot.json` files. *(Current limitation: cloud branch snapshot sync and peer item import are partially implemented — see Document 4 and Document 9.)*
- **Settings → Mobile App Bridge:** Runs a read-only local HTTP server (`http://127.0.0.1:8765`) for checking inventory, alerts, sales summary, and barcode lookup from a browser on this PC. Remote LAN Wi-Fi access (`0.0.0.0`) is OFF by default and requires explicit confirmation. Requires the secret pairing token (`X-MediStock-Token`).

---

## 22. Switching Accounts, Removing an Account & Logging Out

1. Click **`⇄  Switch`** in the sidebar to open the **Account Switcher** (shows `X/5 authenticated accounts saved`).
2. **Switch account:** Click any saved account card (or **Guest Mode — Local Workspace**). Each workspace opens its own isolated database without erasing other accounts.
3. **Log out:** Click **`⏻  Logout`** in the sidebar (or **Sign Out Current** in the switcher). If unsynchronized changes exist, MediStock asks for confirmation first. Logging out clears tokens only for that account and returns you to Guest Mode.
4. **Remove account from device:** Inside the Account Switcher, click **Remove** next to an account. MediStock automatically creates a verified `.db` + `.sha256` backup, removes local credentials and the local workspace folder, and leaves your Firebase cloud data untouched.

---

## 23. Uninstalling MediStock

1. Open **Windows Settings → Apps → Installed apps** (or run `unins000.exe` inside your install folder).
2. Search for **MediStock** and click **Uninstall**.
3. *What to expect:* Application files, shortcuts, and the Windows app entry are removed. **All your store data, databases, backups, and settings in `%LOCALAPPDATA%\MediStock\` are preserved safely.**
