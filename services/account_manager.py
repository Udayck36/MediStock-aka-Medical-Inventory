"""Centralized multi-account & Guest Mode manager (max 5 authenticated accounts + 1 Guest)."""

import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from config.constants import (
    GUEST_UID,
    MAX_AUTHENTICATED_ACCOUNTS,
    MODE_OFFLINE,
    MODE_ONLINE,
    SYNC_MODE_AUTO,
    SYNC_MODE_MANUAL,
)
from database.schema import initialize_schema
from database.sqlite_manager import (
    close_database_connection,
    get_account_db_path,
    get_active_workspace_uid,
    get_guest_db_path,
    get_metadata_dir,
    migrate_legacy_database_if_needed,
    open_workspace_database,
    sanitize_uid,
)
from firebase.auth_service import FirebaseAuthError, auth_service as default_auth_service
from firebase.credential_store import credential_store as default_credential_store
from firebase.session_manager import AuthSession, session_manager as default_session_manager
from services.backup_service import BackupService


class MaxAccountsReachedError(RuntimeError):
    """Raised when attempting to register a 6th authenticated account."""


class AccountManager:
    """Manage up to 5 authenticated Firebase workspaces plus 1 permanent Guest workspace."""

    def __init__(
        self,
        registry_path=None,
        credential_store=None,
        session_store=None,
        auth_service=None,
    ):
        self._registry_path = Path(registry_path) if registry_path else (get_metadata_dir() / "account_registry.db")
        self._creds = credential_store or default_credential_store
        self._sessions = session_store or default_session_manager
        self._auth = auth_service or default_auth_service
        self._init_registry()

    def _connect_registry(self):
        self._registry_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self._registry_path), timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_registry(self):
        conn = self._connect_registry()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS accounts (
                    uid TEXT PRIMARY KEY,
                    email TEXT NOT NULL,
                    display_name TEXT,
                    photo_url TEXT,
                    provider TEXT NOT NULL,
                    db_path TEXT NOT NULL,
                    auth_status TEXT NOT NULL DEFAULT 'authenticated',
                    sync_status TEXT NOT NULL DEFAULT 'idle',
                    sync_mode TEXT NOT NULL DEFAULT 'auto',
                    last_synced_at TEXT,
                    last_active_at TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            # Safely migrate existing account registries without losing accounts
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(accounts)").fetchall()
            }
            if "sync_mode" not in cols:
                conn.execute(
                    "ALTER TABLE accounts ADD COLUMN sync_mode TEXT NOT NULL DEFAULT 'auto'"
                )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS app_state (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
                """
            )
            conn.commit()
        finally:
            conn.close()

    def _get_state(self, key, default=None):
        conn = self._connect_registry()
        try:
            row = conn.execute("SELECT value FROM app_state WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else default
        finally:
            conn.close()

    def _set_state(self, key, value):
        conn = self._connect_registry()
        try:
            conn.execute(
                """
                INSERT INTO app_state (key, value)
                VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, str(value) if value is not None else ""),
            )
            conn.commit()
        finally:
            conn.close()

    def get_last_active_uid(self):
        return self._get_state("last_active_profile", GUEST_UID) or GUEST_UID

    def get_registered_accounts(self):
        conn = self._connect_registry()
        try:
            rows = conn.execute(
                "SELECT * FROM accounts ORDER BY last_active_at DESC, created_at ASC"
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_account(self, uid):
        conn = self._connect_registry()
        try:
            row = conn.execute("SELECT * FROM accounts WHERE uid = ?", (str(uid),)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def get_pending_sync_count(self, uid=None):
        target_uid = uid or get_active_workspace_uid() or GUEST_UID
        if target_uid == GUEST_UID:
            return 0
        db_path = get_account_db_path(target_uid)
        if not db_path.exists():
            return 0
        conn = sqlite3.connect(str(db_path), timeout=5)
        try:
            row = conn.execute(
                "SELECT COUNT(*) FROM sync_queue WHERE status IN ('pending', 'failed', 'conflict')"
            ).fetchone()
            return int(row[0]) if row else 0
        except sqlite3.Error:
            return 0
        finally:
            conn.close()

    def get_all_profiles(self):
        """Return up to 5 registered accounts (with pending counts) plus Guest Mode."""
        active_uid = get_active_workspace_uid() or GUEST_UID
        profiles = []
        for acc in self.get_registered_accounts():
            uid = acc["uid"]
            session = self._sessions.get_account_session(uid)
            acc["is_active"] = uid == active_uid
            acc["is_guest"] = False
            acc["pending_events"] = self.get_pending_sync_count(uid)
            acc["session_valid"] = session is not None and not session.is_expired
            profiles.append(acc)

        profiles.append({
            "uid": GUEST_UID,
            "email": "Local Workspace",
            "display_name": "Guest Mode",
            "photo_url": "",
            "provider": "local",
            "db_path": str(get_guest_db_path()),
            "auth_status": "guest",
            "sync_status": "offline_only",
            "last_synced_at": None,
            "is_active": active_uid == GUEST_UID,
            "is_guest": True,
            "pending_events": 0,
            "session_valid": True,
        })
        return profiles

    def register_account(self, session):
        """Register an authenticated Firebase UID (enforcing the 5-account limit)."""
        existing = self.get_account(session.uid)
        if existing is None:
            current_count = len(self.get_registered_accounts())
            if current_count >= MAX_AUTHENTICATED_ACCOUNTS:
                raise MaxAccountsReachedError(
                    "You have reached the maximum of 5 authenticated accounts. "
                    "Remove an existing account from this device to add another."
                )

        db_path = get_account_db_path(session.uid)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        now = datetime.now().isoformat(timespec="seconds")

        self._creds.save_session(session)
        self._sessions.set_restored_session(session)

        conn = self._connect_registry()
        try:
            conn.execute(
                """
                INSERT INTO accounts (
                    uid, email, display_name, photo_url, provider,
                    db_path, auth_status, sync_status, last_active_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 'authenticated', 'idle', ?)
                ON CONFLICT(uid) DO UPDATE SET
                    email = excluded.email,
                    display_name = COALESCE(NULLIF(excluded.display_name, ''), accounts.display_name),
                    photo_url = COALESCE(NULLIF(excluded.photo_url, ''), accounts.photo_url),
                    provider = excluded.provider,
                    auth_status = 'authenticated',
                    last_active_at = excluded.last_active_at
                """,
                (
                    session.uid,
                    session.email,
                    getattr(session, "display_name", "") or session.email.split("@")[0],
                    getattr(session, "photo_url", "") or "",
                    session.provider,
                    str(db_path),
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return self.get_account(session.uid)

    def update_sync_status(self, uid, sync_status, last_synced_at=None):
        if not uid or uid == GUEST_UID:
            return
        conn = self._connect_registry()
        try:
            if last_synced_at is not None:
                conn.execute(
                    "UPDATE accounts SET sync_status = ?, last_synced_at = ? WHERE uid = ?",
                    (sync_status, last_synced_at, uid),
                )
            else:
                conn.execute(
                    "UPDATE accounts SET sync_status = ? WHERE uid = ?",
                    (sync_status, uid),
                )
            conn.commit()
        finally:
            conn.close()

    def update_auth_status(self, uid, auth_status):
        if not uid or uid == GUEST_UID:
            return
        conn = self._connect_registry()
        try:
            conn.execute(
                "UPDATE accounts SET auth_status = ? WHERE uid = ?",
                (auth_status, uid),
            )
            conn.commit()
        finally:
            conn.close()

    def get_sync_mode(self, uid=None):
        """Return persisted sync mode ('auto' or 'manual') for an authenticated account."""
        target_uid = uid or get_active_workspace_uid() or GUEST_UID
        if target_uid == GUEST_UID:
            return None
        acc = self.get_account(target_uid)
        if acc is None:
            return SYNC_MODE_AUTO
        mode = str(acc.get("sync_mode") or SYNC_MODE_AUTO).strip().lower()
        return mode if mode in (SYNC_MODE_AUTO, SYNC_MODE_MANUAL) else SYNC_MODE_AUTO

    def set_sync_mode(self, uid, sync_mode):
        """Persist sync mode ('auto' or 'manual') for an authenticated account."""
        if not uid or uid == GUEST_UID:
            raise ValueError("Guest Mode does not support cloud synchronization modes.")
        mode = str(sync_mode or "").strip().lower()
        if mode not in (SYNC_MODE_AUTO, SYNC_MODE_MANUAL):
            raise ValueError(f"Unsupported sync mode: {sync_mode}")
        conn = self._connect_registry()
        try:
            conn.execute(
                "UPDATE accounts SET sync_mode = ? WHERE uid = ?",
                (mode, uid),
            )
            conn.commit()
        finally:
            conn.close()
        return mode

    def restore_cached_sessions(self):
        """Load persisted OS credentials for all registered accounts into SessionManager."""
        for acc in self.get_registered_accounts():
            uid = acc["uid"]
            if self._sessions.get_account_session(uid) is not None:
                continue
            data = self._creds.load_session_data(uid)
            if not data or not data.get("refresh_token"):
                continue
            session = AuthSession(
                uid=data["uid"],
                email=data.get("email") or acc["email"],
                id_token=data.get("id_token") or "",
                refresh_token=data["refresh_token"],
                expires_at=float(data.get("expires_at") or 0.0),
                provider=data.get("provider") or acc["provider"],
                display_name=data.get("display_name") or acc.get("display_name") or "",
                photo_url=data.get("photo_url") or acc.get("photo_url") or "",
            )
            self._sessions.cache_session(session)

    def activate_guest_workspace(self):
        """Open the permanent isolated Guest SQLite workspace."""
        migrate_legacy_database_if_needed()
        guest_db = get_guest_db_path()
        conn = open_workspace_database(guest_db, workspace_uid=GUEST_UID)
        initialize_schema(conn, workspace_uid=GUEST_UID)
        self._set_state("last_active_profile", GUEST_UID)
        return guest_db

    def activate_account_workspace(self, uid, validate_online=False):
        """Switch SQLite connection safely to the given authenticated account's workspace."""
        acc = self.get_account(uid)
        if acc is None:
            raise ValueError("Account is not registered on this device.")

        self.restore_cached_sessions()
        session = self._sessions.get_account_session(uid)
        if session is not None:
            self._sessions.switch_account(uid)
            if validate_online and (not session.id_token or session.is_expired):
                try:
                    refreshed = self._auth.refresh_session_for(session)
                    self._creds.save_session(refreshed)
                    self.update_auth_status(uid, "authenticated")
                except FirebaseAuthError:
                    self.update_auth_status(uid, "expired")
        else:
            self._sessions.clear_session(remove_saved=False)
            self.update_auth_status(uid, "expired")

        db_path = get_account_db_path(uid)
        conn = open_workspace_database(db_path, workspace_uid=uid)
        initialize_schema(conn, workspace_uid=uid)

        now = datetime.now().isoformat(timespec="seconds")
        reg = self._connect_registry()
        try:
            reg.execute("UPDATE accounts SET last_active_at = ? WHERE uid = ?", (now, uid))
            reg.commit()
        finally:
            reg.close()

        self._set_state("last_active_profile", uid)
        return db_path

    def startup_restore(self):
        """Restore the last active profile on app startup (Guest Mode on fresh install)."""
        migrate_legacy_database_if_needed()
        self.restore_cached_sessions()
        last_uid = self.get_last_active_uid()
        if last_uid and last_uid != GUEST_UID and self.get_account(last_uid) is not None:
            return last_uid, self.activate_account_workspace(last_uid, validate_online=False)
        return GUEST_UID, self.activate_guest_workspace()

    def logout_account(self, uid):
        """End only the selected account's session while preserving other accounts & Guest."""
        if not uid or uid == GUEST_UID:
            return
        self._creds.delete_session(uid)
        self._sessions.remove_account(uid)
        self.update_auth_status(uid, "signed_out")
        if get_active_workspace_uid() == sanitize_uid(uid):
            self.activate_guest_workspace()

    def remove_account_from_device(self, uid):
        """Backup and remove local workspace & credentials for one account (cloud untouched)."""
        if not uid or uid == GUEST_UID:
            raise ValueError("Guest Mode cannot be removed.")
        acc = self.get_account(uid)
        if acc is None:
            return False

        db_path = get_account_db_path(uid)
        if db_path.exists():
            BackupService.create_backup(reason="pre_account_removal", uid=uid, source_path=db_path)

        if get_active_workspace_uid() == sanitize_uid(uid):
            close_database_connection()

        self._creds.delete_session(uid)
        self._sessions.remove_account(uid)

        conn = self._connect_registry()
        try:
            conn.execute("DELETE FROM accounts WHERE uid = ?", (uid,))
            conn.commit()
        finally:
            conn.close()

        account_dir = db_path.parent
        if account_dir.exists():
            shutil.rmtree(account_dir, ignore_errors=True)

        self.activate_guest_workspace()
        return True


account_manager = AccountManager()
