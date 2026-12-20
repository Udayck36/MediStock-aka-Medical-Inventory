MediStock - Portable Windows Edition
=====================================

Thank you for using MediStock!

HOW TO START MEDISTOCK
----------------------
1. Extract or copy the entire "MediStock_Portable" folder to a convenient
   location on your Windows PC (for example: Desktop or Documents).
   Keep "MediStock.exe" and the "_internal" folder together in the same folder.
2. Double-click "MediStock.exe".
3. No separate Python, SQLite, or software installation is required.

FIRST-TIME SETUP
----------------
On first launch, MediStock automatically creates its local database and
required folders on your computer. You can immediately choose:

  - Guest Mode (Offline): Works 100% offline with local storage on your PC.
  - Sign In / Create Account: Connect with Firebase cloud backup & sync
    (when internet is available).

WHERE YOUR DATA IS STORED
-------------------------
All your medicines, batches, sales, customer records, credits, preferences,
backups, notification history, and logs are saved safely outside the app
folder at:

    %LOCALAPPDATA%\MediStock\

Keeping your data there ensures that:
  - Restarting Windows never loses your inventory.
  - Upgrading to a newer version of MediStock preserves all existing data.
  - Replacing the "MediStock_Portable" folder will not delete your database.

To create or restore backups inside MediStock, open:
    Settings -> Backups & Audit

IMPORTANT NOTES
---------------
- Do NOT delete or rename the "_internal" folder next to "MediStock.exe".
- Internet is NOT required for Guest Mode (local inventory, billing, expiry
  alerts, desktop notifications, and PDF/CSV/TXT reports all work offline).
- Desktop notifications appear in Windows Notifications while MediStock is
  running (make sure Do Not Disturb is off in Windows Settings).
- For automated email alerts (Authenticated accounts only):
  * Gmail SMTP: Open Settings -> Email & SMS Alerts, select "Gmail SMTP",
    enter your Gmail address and a 16-character Google App Password (saved
    securely in Windows Credential Manager).
  * Resend: Requires optional environment configuration (RESEND_API_KEY and
    RESEND_FROM_EMAIL) in an external ".env" file placed in
    %LOCALAPPDATA%\MediStock\ (never bundled inside the app).
- Automated email alerts are only sent while MediStock is open and running.
- Barcode scanning works with USB barcode scanners, barcode image files, or
  an attached webcam.
- If MediStock reports an unexpected error, diagnostic logs are saved to:
    %LOCALAPPDATA%\MediStock\logs\medistock_error.log

SUPPORT / UPGRADES
------------------
Always back up your data (Settings -> Backups & Audit -> Create Backup Now)
before major upgrades or moving to a different computer.
