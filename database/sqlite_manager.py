# ==========================================
# MediStock - SQLite Database Manager
# ==========================================

import re
import shutil
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from config.constants import GUEST_UID, SQLITE_DB_NAME
from config.settings import DATA_DIR

# Shared database connection and active workspace tracking
database_connection = None
active_workspace_uid = GUEST_UID
active_workspace_path = None
_db_lock = threading.RLock()


def sanitize_uid(uid):
    """Return a filesystem-safe, deterministic identifier for a Firebase UID."""
    raw = str(uid or "").strip()
    if not raw or raw == GUEST_UID:
        return GUEST_UID
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", raw)
    return safe[:128] or GUEST_UID


def get_guest_db_path():
    return DATA_DIR / "guest" / "guest.db"


def get_account_db_path(uid):
    safe = sanitize_uid(uid)
    if safe == GUEST_UID:
        return get_guest_db_path()
    return DATA_DIR / "accounts" / safe / "account.db"


def get_backup_dir(uid=None):
    safe = sanitize_uid(uid or GUEST_UID)
    if safe == GUEST_UID:
        return DATA_DIR / "backups" / "guest"
    return DATA_DIR / "backups" / "accounts" / safe


def get_metadata_dir():
    return DATA_DIR / "metadata"


def get_active_workspace_uid():
    with _db_lock:
        return active_workspace_uid


def get_active_workspace_path():
    with _db_lock:
        return active_workspace_path


def migrate_legacy_database_if_needed():
    """Preserve any existing legacy data/medistock.db into data/guest/guest.db safely."""
    legacy_path = DATA_DIR / SQLITE_DB_NAME
    guest_path = get_guest_db_path()
    if not legacy_path.exists() or guest_path.exists():
        return False

    guest_path.parent.mkdir(parents=True, exist_ok=True)
    backup_dir = get_backup_dir(GUEST_UID)
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_target = backup_dir / f"legacy_medistock_backup_{stamp}.db"

    src_conn = sqlite3.connect(str(legacy_path), timeout=10)
    try:
        bk_conn = sqlite3.connect(str(backup_target))
        try:
            src_conn.backup(bk_conn)
        finally:
            bk_conn.close()

        dst_conn = sqlite3.connect(str(guest_path))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
    except sqlite3.Error:
        shutil.copy2(legacy_path, backup_target)
        shutil.copy2(legacy_path, guest_path)
    finally:
        src_conn.close()
    return True


def _configure_connection(connection):
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = NORMAL")
    except sqlite3.Error:
        pass


def open_workspace_database(db_path, workspace_uid=GUEST_UID):
    """Close any active connection and open the requested isolated SQLite workspace."""
    global database_connection, active_workspace_uid, active_workspace_path
    target = Path(db_path)
    with _db_lock:
        target.parent.mkdir(parents=True, exist_ok=True)
        if database_connection is not None:
            try:
                database_connection.close()
            except sqlite3.Error:
                pass
            database_connection = None

        conn = sqlite3.connect(str(target), timeout=15, check_same_thread=False)
        _configure_connection(conn)
        database_connection = conn
        active_workspace_uid = sanitize_uid(workspace_uid)
        active_workspace_path = target
        return conn


def initialize_database():
    """Create and initialize the default Guest SQLite workspace connection."""
    global database_connection
    with _db_lock:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        migrate_legacy_database_if_needed()
        return open_workspace_database(get_guest_db_path(), workspace_uid=GUEST_UID)


def get_database_connection():
    """Return the active database connection."""
    global database_connection
    with _db_lock:
        if database_connection is None:
            return initialize_database()
        return database_connection


def close_database_connection():
    """Close the active database connection."""
    global database_connection, active_workspace_uid, active_workspace_path
    with _db_lock:
        if database_connection is not None:
            database_connection.close()
            database_connection = None
            active_workspace_uid = None
            active_workspace_path = None
            print("Database connection closed.")


def verify_database_integrity(connection=None):
    """Run SQLite PRAGMA integrity_check on the given or active connection."""
    conn = connection or get_database_connection()
    row = conn.execute("PRAGMA integrity_check").fetchone()
    result = row[0] if row else "unknown"
    return (str(result).lower() == "ok", str(result))


def has_uncommitted_transaction(connection=None):
    """Return True if the active SQLite connection has an uncommitted transaction."""
    with _db_lock:
        conn = connection if connection is not None else database_connection
        if conn is None:
            return False
        try:
            return bool(conn.in_transaction)
        except sqlite3.Error:
            return False


def checkpoint_database(mode="PASSIVE", connection=None):
    """Flush WAL pages safely to the main database file without discarding committed data."""
    allowed = {"PASSIVE", "FULL", "RESTART", "TRUNCATE"}
    safe_mode = mode.upper() if isinstance(mode, str) and mode.upper() in allowed else "PASSIVE"
    with _db_lock:
        conn = connection if connection is not None else database_connection
        if conn is None:
            return False
        try:
            if not conn.in_transaction:
                conn.commit()
            conn.execute(f"PRAGMA wal_checkpoint({safe_mode})")
            return True
        except sqlite3.Error:
            return False


@contextmanager
def transaction(connection=None):
    """
    Execute multiple database operations as one transaction.

    All operations are committed together.
    If any operation fails, all changes are rolled back.
    """
    with _db_lock:
        if connection is None:
            connection = get_database_connection()

        if connection.in_transaction:
            raise RuntimeError(
                "A transaction is already active on this connection."
            )

        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise


@contextmanager
def ensure_transaction(connection=None):
    """Join an active transaction if one exists, otherwise start a new atomic transaction."""
    with _db_lock:
        conn = connection or get_database_connection()
        if conn.in_transaction:
            yield conn
        else:
            with transaction(conn) as tx_conn:
                yield tx_conn


def execute_query(query, parameters=()):
    """Execute INSERT, UPDATE and DELETE queries."""
    with _db_lock:
        connection = get_database_connection()
        inside_transaction = connection.in_transaction

        try:
            cursor = connection.cursor()
            cursor.execute(query, parameters)
            if not inside_transaction:
                connection.commit()
            return cursor
        except sqlite3.Error:
            if not inside_transaction:
                connection.rollback()
            raise


def fetch_one(query, parameters=()):
    """Fetch a single database record."""
    with _db_lock:
        connection = get_database_connection()
        cursor = connection.cursor()
        cursor.execute(query, parameters)
        return cursor.fetchone()


def fetch_all(query, parameters=()):
    """Fetch all matching database records."""
    with _db_lock:
        connection = get_database_connection()
        cursor = connection.cursor()
        cursor.execute(query, parameters)
        return cursor.fetchall()
