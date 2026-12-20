# MediStock — Security Documentation

**Application:** MediStock — Medical Inventory Management System  
**Version:** 1.0.0  
**Document Date:** 20 December 2026  
**Audience:** Security Reviewers, Developers, IT Administrators

> **Confidentiality Guarantee:** This document contains **zero** real API keys, passwords, OAuth client secrets, refresh tokens, or private credentials. Only public architecture descriptions and key names are referenced.

---

## 1. Security Architecture Overview

MediStock protects pharmacy inventory and account credentials through four core layers:

1. **OS-backed secret storage:** Windows Credential Manager (`advapi32.dll` DPAPI-encrypted) stores Firebase tokens, Gmail App Passwords, and the Mobile Bridge pairing token.
2. **Per-account data isolation:** Guest Mode (`guest.db`) and up to 5 authenticated accounts (`accounts\{uid}\account.db`) never share databases, backups, or notification state files.
3. **Cloud enforcement:** Cloud Firestore Security Rules (`firestore.rules`, `rules_version = '2'`) restrict every read/write to `request.auth.uid == uid`, validate schema constraints, reject deletes, and make `sales`, `stock_movements`, and `audit_logs` append-only.
4. **Defensive packaging & redaction:** `.env`, databases, and private keys are blocked from PyInstaller and Inno Setup bundles; error logs and `repr()` outputs redact secret-like tokens.

---

## 2. Authentication & Password Handling

### Firebase Authentication (`firebase/auth_service.py`)
- Communicates with Google Identity Toolkit REST endpoints over HTTPS (`timeout=(5, 20)`).
- **Email/password registration & login:** Validates email format (max 254 chars) and enforces minimum 6-character password (max 4096 chars). Passwords are sent directly over HTTPS to Firebase Auth and are **never** stored locally in SQLite, JSON, logs, or Credential Manager.
- **Password reset:** Invokes `accounts:sendOobCode` (`requestType: "PASSWORD_RESET"`).
- **Google OAuth 2.0 Desktop flow:** Uses `google-auth-oauthlib` `InstalledAppFlow` with **PKCE (`code_challenge_method="S256"`)**, `autogenerate_code_verifier=True`, scopes `openid`, `userinfo.email`, `userinfo.profile`, and a temporary loopback redirect (`localhost:0`, 180s timeout). Exchanges Google's `id_token` via `accounts:signInWithIdp`.
- **Safe error mapping:** `_FIREBASE_ERRORS` translates Firebase error codes into plain user messages without exposing raw HTTP bodies, URLs, or API keys.

### Session Management (`firebase/session_manager.py`)
- Active sessions are held in memory inside `AuthSession` (`frozen=True, repr=False`), whose `__repr__()` prints `tokens=<redacted>`.
- Access tokens auto-refresh via `POST securetoken.googleapis.com/v1/token` when `expires_at <= time.time() + 60`.
- Logout deletes that UID's persisted Credential Manager entries and clears only that account from memory; other saved accounts stay intact.

---

## 3. Credential & Secret Storage

### Windows Credential Manager (`firebase/credential_store.py`)
Uses `ctypes.WinDLL("advapi32")` (`CredWriteW`, `CredReadW`, `CredDeleteW`, `CredFree`) with `CRED_TYPE_GENERIC = 1` and `CRED_PERSIST_LOCAL_MACHINE = 2` (2500-byte write limit):

| Target Name | Contents Stored | Notes |
|---|---|---|
| `MediStock/firebase/{uid}` | JSON metadata + `refresh_token` | Never stored in SQLite/JSON |
| `MediStock/firebase_id/{uid}` | Short-lived `id_token` | Stored separately if UTF-8 size `≤ 2400` bytes |
| `MediStock/gmail_smtp/{uid}` | 16-char Google App Password | Raises `ValueError` for Guest Mode |
| `MediStock/mobile_bridge_token` | `secrets.token_urlsafe(32)` | Per-installation random pairing token |

- **Non-Windows fallback:** On Linux/macOS, `CredentialStore` falls back to `InMemoryCredentialBackend` (no persistent OS keyring).

### API Key & `.env` Handling (`config/settings.py`)
- `firebase/firebase_config.py` stores **only public Firebase web client configuration** (`apiKey`, `projectId`, `authDomain`, etc.) required by client-side Firebase REST authentication. No Firebase Admin SDK or private service-account key exists in the repo or bundle.
- **Private/external secrets** (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `RESEND_API_KEY`, `RESEND_FROM_EMAIL`) reside only in an untracked `.env` file:
  - Ignored by `.gitignore` (`.env`, `.env.*`, `!.env.example`, `*service-account*.json`, `client_secret*.json`).
  - Refused by `MediStock.spec` build guard, `build_portable.ps1` security check, `build_installer.ps1` security check, and `MediStock.iss` `Excludes`.
  - In frozen builds, `_load_external_env()` reads only `%LOCALAPPDATA%\MediStock\.env` and `<exe_dir>\.env` (never inside `_internal\`).
- `config/settings.py` strips `mobile_api_token` and `smtp_password` on **both** `load_settings()` and `save_settings()`.
- `NotificationsPanel` never displays `RESEND_API_KEY`, clears the masked Gmail App Password field on save, and passes passwords only through Credential Manager.

---

## 4. Log & Error Redaction

| Location | Mechanism |
|---|---|
| `main.py` (`_SECRET_LOG_RE`) | Redacts `re_[A-Za-z0-9_]{8,}` and `AIza[0-9A-Za-z\-_]{20,}` before writing `logs\medistock_error.log`. |
| `services/email_notification_service.py` | `sanitize_error_message()` strips explicit secret strings (API key, SMTP password) and `_RESEND_KEY_RE`, truncates to 400 chars. |
| `services/notification_service.py` | Replaces `smtp_password` with `<redacted>` before inserting into SQLite `notification_logs`. |
| `firebase/session_manager.py` | `AuthSession.__repr__()` outputs `tokens=<redacted>`. |
| `services/mobile_bridge.py` | `Handler.log_message()` is silenced so URLs, headers, and tokens are never logged. |

---

## 5. User Data Isolation & Local Database Security

- **Guest Mode (`GUEST_UID = "guest"`):** Isolated in `guest\guest.db`. Strictly blocked from online mode, `sync_queue` enqueueing, `OutboxSyncService`, `SyncCoordinator`, `EmailNotificationService`, Gmail SMTP credential storage, and cloud migration unless the user explicitly approves Option A in `GuestTransitionDialog`.
- **Authenticated Accounts (max 5):** Isolated in `accounts\{sanitize_uid(uid)}\account.db`. `sanitize_uid()` strips any character outside `[A-Za-z0-9._-]` and limits length to 128 characters, preventing path traversal.
- **SQLite integrity:** Workspace connections enforce `PRAGMA foreign_keys = ON`, `WAL`, `BEGIN IMMEDIATE` transactions, and parameterized `?` SQL queries.
- **Immutable local audit trail:** `audit_logs` defines `BEFORE UPDATE` and `BEFORE DELETE` SQLite triggers calling `RAISE(ABORT, ...)` so tampering via normal SQL fails.
- **Encryption at rest:** Local SQLite databases (`guest.db`, `account.db`, `account_registry.db`) and JSON notification files are **not encrypted** at rest; they rely on Windows user-profile ACLs (`%LOCALAPPDATA%\MediStock\`) and optional BitLocker disk encryption.

---

## 6. Cloud Firestore Security Rules (`firestore.rules`)

`rules_version = '2'` with default deny-all (`match /{document=**} { allow read, write: if false; }`).

| Subcollection (`/users/{uid}/...`) | Read | Create | Update | Delete | Key Validations |
|---|---|---|---|---|---|
| `profile/{docId}` | Owner | Owner | Owner | Denied | `uid == auth.uid`; optional string email |
| `medicines/{docId}` | Owner | Owner | Owner | Denied | Metadata, `version` bump, non-empty name, non-neg min stock, `units_per_pack >= 1` |
| `batches/{docId}` | Owner | Owner | Owner | Denied | Metadata, `version` bump, `quantity >= 0`, non-neg paise |
| `inventory/{docId}` | Owner | Owner | Owner | Denied | Metadata, `available_stock >= 0` |
| `suppliers/{docId}`, `customers/{docId}` | Owner | Owner | Owner | Denied | Metadata, `version` bump, non-empty name |
| `sales/{docId}` | Owner | Owner | **Denied** | Denied | Append-only; `payment_type in ['cash','credit']`, non-neg paise |
| `purchases/{docId}` | Owner | Owner | Owner | Denied | Metadata, `version` bump, status enum |
| `purchase_items/{docId}` | Owner | Owner | Owner | Denied | Metadata |
| `credit_transactions/{docId}` | Owner | Owner | Owner | Denied | Metadata, `version` bump, status enum, non-neg pending paise |
| `stock_movements/{docId}` | Owner | Owner | **Denied** | Denied | Append-only; metadata |
| `audit_logs/{docId}` | Owner | Owner | **Denied** | Denied | Append-only; metadata, `account_uid == uid` |
| `sync_metadata/{docId}` | Owner | Owner | Owner | Denied | Owner only |

*Note:* `firestore.rules` must be deployed via `firebase deploy --only firestore:rules`. Rules also block `BranchSyncService.sync_with_cloud()` because it writes root `/branch_snapshots/{branch_code}` outside `/users/{uid}/`.

---

## 7. Mobile Bridge Security (`services/mobile_bridge.py`)

- Binds to **`127.0.0.1`** (loopback) by default; binding non-loopback (`0.0.0.0`) raises `PermissionError` unless `allow_remote=True` and the user confirms in Settings.
- Read-only `GET` endpoints only (no mutation endpoints).
- Requires **`X-MediStock-Token`** header verified with constant-time `hmac.compare_digest()`. Query-string `?token=` requests are rejected with `401`.
- Sliding-window per-IP rate limiter (`120` requests / `60s`, returns `429`), plus `Cache-Control: no-store`.
- One-click token rotation in **Settings → Mobile App Bridge**.

---

## 8. Backup & Packaging Security

- `BackupService.create_backup()` validates source integrity, writes `.db` via SQLite online backup API, and computes a `.sha256` sidecar.
- Automatic safety backups run prior to legacy DB migration, guest-to-account migration, account removal, and restore.
- Build pipelines (`build_portable.ps1`, `build_installer.ps1`, `MediStock.iss`) automatically fail or exclude if `.env`, `*.db`, `settings.json`, `*serviceAccount*`, or `client_secret*.json` appear.
- Installer `[Code]` blocks installing binaries into `%LOCALAPPDATA%\MediStock\`, preventing accidental mixing of code and store data.

---

## 9. Known Security Limitations

| Severity | Finding | Location / Details |
|---|---|---|
| **Medium** | **Plain HTTP on Mobile Bridge** | `mobile_bridge.py` serves HTTP without TLS; if a user enables LAN access on shared Wi-Fi, the `X-MediStock-Token` header and inventory data traverse unencrypted. |
| **Medium** | **Unescaped `innerHTML` in Mobile Companion JS** | `renderList()` inside `_MOBILE_HTML` (`mobile_bridge.py`) inserts `medicine_name`, `category`, and `barcode` into `innerHTML` without HTML escaping (potential stored XSS in companion browser if malicious strings are entered). |
| **Medium** | **Unsigned Windows executables** | `MediStock.exe` and `MediStock_Setup.exe` have no Authenticode code signature (`codesign_identity=None`), triggering Windows SmartScreen warnings and preventing tamper verification via OS signatures. |
| **Low–Med** | **Local SQLite & JSON unencrypted at rest** | Protected by Windows user-profile ACLs, not SQLCipher/encryption. Anyone with local admin or physical unencrypted disk access can read `guest.db` / `account.db`. |
| **Low–Med** | **Client-side Resend API key model** | When Resend is used, `RESEND_API_KEY` lives in `%LOCALAPPDATA%\MediStock\.env` on the client PC (mitigated by recommending Gmail SMTP or future backend proxy). |
| **Low** | **Optional `.sha256` sidecar check** | `BackupService.verify_backup()` silently skips checksum verification if the `.sha256` file is deleted/missing (still runs `PRAGMA integrity_check`). |
| **Low** | **Process-wide `OAUTHLIB_RELAX_TOKEN_SCOPE`** | `firebase/auth_service.py` sets `OAUTHLIB_RELAX_TOKEN_SCOPE=1` process-wide during Google OAuth. |
| **Low** | **Non-Windows keyring fallback** | On non-Windows OSes, `CredentialStore` falls back to `InMemoryCredentialBackend` (no persistence). |
| **Low** | **Root `/branch_snapshots/` rule mismatch** | Denied by `firestore.rules` (safe fail-closed behavior, though feature fails). |

---

## 10. Recommended Security Improvements

1. Escape HTML entities (or use `textContent`) inside `mobile_bridge.py` companion JS `renderList()`, and consider optional self-signed/local TLS for LAN mode.
2. Code-sign `MediStock.exe` and `MediStock_Setup.exe` with an Authenticode certificate before wide commercial rollout.
3. Move Resend email dispatch behind an authenticated backend API / Cloud Function proxy so end users never hold a Resend API key locally.
4. Require `.sha256` sidecar presence (with explicit user override) in `BackupService.verify_backup()` and restore via temp-file staging + atomic `os.replace`.
5. Recommend Windows BitLocker on store PCs (or evaluate SQLCipher) for at-rest database confidentiality.
6. Deploy and regression-test `firestore.rules` in Firebase Emulator Suite before enabling multi-device cloud sync in production.
7. Move `BranchSyncService` cloud snapshots under `/users/{uid}/sync_metadata/` (or add owner-scoped rules) so least-privilege rules remain intact.
8. Add automated dependency vulnerability scanning (e.g., `pip-audit`) to release builds.
