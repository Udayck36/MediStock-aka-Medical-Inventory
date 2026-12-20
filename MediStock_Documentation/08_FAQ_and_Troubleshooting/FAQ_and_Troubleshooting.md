# MediStock — FAQ and Troubleshooting Guide

**Application:** MediStock — Medical Inventory Management System  
**Version:** 1.0.0  
**Document Date:** 20 December 2026  
**Audience:** Medical Store Owners, Staff, and Support Teams

---

## 1. General Questions

**Q: Do I need to install Python, SQLite, or pip packages to use MediStock?**  
No. `MediStock_Setup.exe` and `MediStock_Portable` bundle Python 3.15.3, SQLite, PyQt5, OpenCV, ZXing-C++, ReportLab, and all required runtime DLLs.

**Q: Does MediStock work without internet?**  
Yes. All daily tasks — medicines, batches, expiry alerts, desktop notifications, sales, customers, credit payments, reports (TXT/CSV/PDF), and backups — work 100% offline in local SQLite. Internet is needed only for Firebase login, cloud sync, Google Sign-In, and email/SMS alerts.

**Q: Where is my store data saved?**  
In the installed and portable builds, all writable data is stored outside the program folder at **`%LOCALAPPDATA%\MediStock\`** (for example: `C:\Users\YourName\AppData\Local\MediStock\`).

**Q: Can I export Excel (`.xlsx`) files?**  
Not directly in v1.0.0. Click **Download CSV** on the **Reports** page — MediStock saves UTF-8 with BOM CSV files that open cleanly in Microsoft Excel.

**Q: Do email alerts send while MediStock is closed?**  
No. Both Windows desktop popups and automated email alerts run only while MediStock is open and running.

---

## 2. Application Not Opening

**Symptoms:** Double-clicking MediStock does nothing, flashes briefly, or shows *"MediStock — Unexpected Error"*.

1. **Check the crash log:** Open `%LOCALAPPDATA%\MediStock\logs\medistock_error.log` in Notepad for redacted diagnostic details.
2. **Portable build folder check:** Ensure the **`_internal\`** folder sits right beside `MediStock.exe`. Do not drag `MediStock.exe` out by itself.
3. **Antivirus check:** Windows Defender or third-party antivirus may quarantine newly built unsigned binaries (`_internal\cv2\cv2.pyd` or `MediStock.exe`). Check Protection History and restore if falsely flagged.
4. **Already running:** Check Task Manager (`Ctrl+Shift+Esc`) for an existing `MediStock.exe` process and close it before relaunching.
5. **Reinstall cleanly:** Re-run `MediStock_Setup.exe` — your data in `%LOCALAPPDATA%\MediStock\` will remain safe.

---

## 3. Installation Errors

**Q: Windows shows "Windows protected your PC" (SmartScreen).**  
The current release executables are unsigned. Confirm you obtained `MediStock_Setup.exe` from your trusted source, then click **More info → Run anyway**.

**Q: Setup says "Please choose a different installation folder."**  
You selected `%LOCALAPPDATA%\MediStock\` (or a subfolder inside it). That folder is reserved for your databases and backups. Keep the default **`%LOCALAPPDATA%\Programs\MediStock`** or choose another folder such as `C:\Apps\MediStock`.

**Q: Setup says it needs at least ~295 MB of free disk space.**  
Free space on the target drive and re-run `MediStock_Setup.exe`.

**Q: Setup cannot replace files during an upgrade.**  
Close MediStock first (including any system tray icon), then run the new `MediStock_Setup.exe`.

---

## 4. Login Failures & Forgotten Passwords

**Q: Login fails with invalid credentials or network error.**
- Double-check spelling of your email and password (minimum 6 characters for new accounts).
- Confirm internet connectivity is available (required for Firebase Auth).
- If you created your account with Google, use **Continue with Google** instead of email/password.

**Q: I forgot my password.**
1. Open the **Sign In** dialog.
2. Enter your registered email address in the email field.
3. Click **Forgot Password?**.
4. Check your inbox and spam folder for the Firebase password-reset email.

**Q: "You have reached the maximum of 5 authenticated accounts."**  
MediStock allows **5 authenticated Firebase accounts + 1 Guest Mode** per Windows PC. Open **`⇄  Switch`** → click **Remove** next to an unused account (MediStock automatically backs up its local database first and leaves cloud data untouched), then sign in with the new account.

**Q: "Continue with Google" fails or says OAuth is not configured.**  
Google Sign-In requires `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` inside `%LOCALAPPDATA%\MediStock\.env`. Without it, use Email/Password sign-in instead. If the browser times out after 180 seconds, retry and finish signing in promptly.

---

## 5. Barcode Scanner Issues

**Q: My USB barcode scanner does not trigger MediStock.**
- USB scanners work like keyboards. Click inside the **search/barcode input box** on **Inventory** or **Sales** before scanning.
- Ensure the scanner is configured to send an **Enter** suffix after scanning (or click **`⌁  Scan / Add`** manually).

**Q: Webcam scanner opens a blank view or cannot open the camera.**
- Close other apps using the webcam (Zoom, Teams, Camera app).
- Check **Windows Settings → Privacy & security → Camera** and allow desktop apps to access the camera.
- Use **Scan from Image** inside the dialog as a fallback.

**Q: Barcode scans cleanly but says "Medicine not found" on Sales.**
- Confirm the barcode is assigned to an active medicine in **Inventory**.
- Confirm the medicine has at least one **unexpired batch with quantity > 0** (expired or zero-stock batches are excluded from Sales).

---

## 6. Email & Desktop Notification Failures

**Q: Windows desktop popups do not appear.**
1. Confirm **Settings → Appearance & Core → Enable inventory alerts** AND **Settings → Email & SMS Alerts → Enable Windows desktop notifications** are ON.
2. Turn off **Do Not Disturb / Focus Assist** in Windows Settings → System → Notifications.
3. Remember: unchanged active alerts are suppressed after the first popup to prevent spam. To test, add a new expiring batch or update an existing batch's expiry date.

**Q: Gmail SMTP authentication fails.**
- Regular Gmail passwords are **not** accepted. Enable **2-Step Verification** on Google and generate a **16-character Google App Password**, paste it into **SMTP App Password**, click **Save Alert Channels**, and click **Send Test Email**.
- Verify **SMTP Host** is `smtp.gmail.com` and **SMTP Port** is `587`. Check firewall/antivirus isn't blocking outbound port 587.

**Q: Resend says "Not Configured" or fails to deliver to another email.**
- Resend requires an external `%LOCALAPPDATA%\MediStock\.env` file containing `RESEND_API_KEY` and `RESEND_FROM_EMAIL`.
- With the default test sender `onboarding@resend.dev`, Resend only delivers to your **verified Resend account email** until you verify your own sending domain.

**Q: Why is Email Provider disabled in Guest Mode?**  
By design, automated email alerts are restricted to **authenticated Firebase accounts**. Guest Mode receives desktop popups only.

---

## 7. Synchronization Failures

**Q: Pending sync count stays > 0 or status shows Failed / Conflict.**
- Check internet connectivity and confirm the sidebar mode toggle is **`ONLINE MODE`** (and in **`MANUAL`** mode, click **`↻  Sync Now`**).
- Transient failures retry automatically with exponential backoff (up to 8 retries, max 300s interval).
- Conflicts (`status = 'conflict'`) occur when another device modified the same batch/record simultaneously. Review the conflict summary in **Settings → Backups & Audit** so stock is never silently overwritten.
- If your session expired, toggle **Offline → Online** (or sign in again) to refresh your token.

**Q: Multi-Branch "Sync to Firebase Cloud" fails.**  
Current limitation: `BranchSyncService.sync_with_cloud()` writes to `/branch_snapshots/{branch_code}`, which `firestore.rules` blocks by default. Use **Export Snapshot JSON** for manual offline snapshots until this path is moved under `/users/{uid}/`.

---

## 8. Database Errors

**Q: "database is locked" or unexpected SQLite error.**
- Ensure only **one** copy of `MediStock.exe` is running at a time (including portable + installed copies simultaneously).
- Restart MediStock; WAL journaling normally recovers cleanly on reopen.
- If corruption is suspected, open **Settings → Backups & Audit**, select the newest **Verified** backup, and click **Restore Selected**.

**Q: Where are diagnostic logs stored?**  
Crash tracebacks are appended to `%LOCALAPPDATA%\MediStock\logs\medistock_error.log`. Operational history is in **Settings → Backups & Audit** and **Settings → Email & SMS Alerts**.

---

## 9. Backup & Restore Problems

**Q: "Verify Selected" fails checksum verification.**  
The `.db` file no longer matches its `.sha256` sidecar (partial copy or corruption). Do **not** restore it — pick an older verified backup instead.

**Q: Backups folder is growing large.**  
Automatic retention pruning is not implemented yet in v1.0.0. After confirming your latest backups are verified, you may manually archive or delete older `.db` + `.sha256` pairs from `%LOCALAPPDATA%\MediStock\backups\`.

---

## 10. Missing Data

**Q: I opened MediStock and my medicines appear empty!**
1. **Check active workspace in the bottom-left sidebar:** If you normally save data in an authenticated account, you may be viewing **Guest Mode** (or vice versa). Click **`⇄  Switch`** to switch back to the right workspace.
2. **Check filters on Inventory:** Clear the search box, set Category to **All Categories**, and turn off **Low Stock** / **Nearing Expiry** toggles.
3. **Check whether you switched between dev mode and installed mode:**
   - Source runs (`python main.py`) store data in `<repo>\data\`.
   - Installed/portable `.exe` stores data in **`%LOCALAPPDATA%\MediStock\`**.
4. **Restore a backup:** Check `%LOCALAPPDATA%\MediStock\backups\guest\` or `backups\accounts\{uid}\` via **Settings → Backups & Audit**.

---

## 11. Uninstallation & Reinstallation

**Q: Will uninstalling delete my inventory, sales, or backups?**  
**No.** Uninstalling MediStock removes only program files (`MediStock.exe`, `_internal\`, `unins000.exe`), shortcuts, and the Windows app entry. Everything inside `%LOCALAPPDATA%\MediStock\` stays untouched.

**Q: If I reinstall MediStock later, will my old store data come right back?**  
Yes. Reinstalling via `MediStock_Setup.exe` reconnects immediately to your existing `%LOCALAPPDATA%\MediStock\` databases and `settings.json`.

**Q: How do I move MediStock to a new Windows computer?**
1. On the old PC, open **Settings → Backups & Audit → Create Backup Now** (or copy the entire `%LOCALAPPDATA%\MediStock\` folder).
2. Install `MediStock_Setup.exe` on the new PC and launch it once, then close it.
3. Restore your backup via **Settings → Backups & Audit → Restore File…** (or copy your `guest\guest.db` / `accounts\` data into `%LOCALAPPDATA%\MediStock\`). For signed-in accounts, sign in again on the new PC so tokens are stored securely in that PC's Windows Credential Manager.
