"""Workspace-isolated SQLite backup, integrity verification, and restore service."""

import hashlib
import sqlite3
from datetime import datetime
from pathlib import Path

from config.constants import GUEST_UID
from database.schema import initialize_schema
from database.sqlite_manager import (
    close_database_connection,
    get_account_db_path,
    get_active_workspace_path,
    get_active_workspace_uid,
    get_backup_dir,
    get_database_connection,
    open_workspace_database,
    verify_database_integrity,
)


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


class BackupService:
    """Create, verify, list, and restore workspace-isolated SQLite backups."""

    @staticmethod
    def create_backup(reason="manual", uid=None, source_path=None):
        """Create a verified atomic SQLite backup in the workspace's isolated backup dir."""
        target_uid = uid or get_active_workspace_uid() or GUEST_UID
        src_path = Path(source_path) if source_path else (
            get_active_workspace_path() or get_account_db_path(target_uid)
        )
        if not src_path or not src_path.exists():
            raise FileNotFoundError("Active workspace database file does not exist yet.")

        backup_dir = get_backup_dir(target_uid)
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        safe_reason = "".join(c if c.isalnum() or c in "-_" else "_" for c in reason)[:32] or "manual"
        dest_path = backup_dir / f"medistock_{safe_reason}_{stamp}.db"

        src_conn = sqlite3.connect(str(src_path), timeout=15)
        try:
            ok, msg = verify_database_integrity(src_conn)
            if not ok:
                raise RuntimeError(f"Source database failed integrity check: {msg}")
            dst_conn = sqlite3.connect(str(dest_path))
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
        finally:
            src_conn.close()

        checksum = _sha256_file(dest_path)
        dest_path.with_suffix(".sha256").write_text(checksum, encoding="utf-8")
        return {
            "path": str(dest_path),
            "filename": dest_path.name,
            "uid": target_uid,
            "size_bytes": dest_path.stat().st_size,
            "sha256": checksum,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }

    @staticmethod
    def list_backups(uid=None):
        """List backups belonging strictly to the requested workspace UID."""
        target_uid = uid or get_active_workspace_uid() or GUEST_UID
        backup_dir = get_backup_dir(target_uid)
        if not backup_dir.exists():
            return []
        entries = []
        for path in sorted(backup_dir.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True):
            sha_file = path.with_suffix(".sha256")
            entries.append({
                "path": str(path),
                "filename": path.name,
                "size_bytes": path.stat().st_size,
                "modified_at": datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                "has_checksum": sha_file.exists(),
            })
        return entries

    @staticmethod
    def verify_backup(backup_path):
        """Verify SHA-256 checksum (if present) and SQLite PRAGMA integrity_check."""
        src = Path(backup_path)
        if not src.exists():
            raise FileNotFoundError(f"Backup file not found: {src}")
        sha_file = src.with_suffix(".sha256")
        if sha_file.exists():
            expected = sha_file.read_text(encoding="utf-8").strip()
            actual = _sha256_file(src)
            if expected and actual != expected:
                raise RuntimeError("Backup checksum mismatch — file may be corrupted.")

        conn = sqlite3.connect(str(src), timeout=10)
        try:
            ok, msg = verify_database_integrity(conn)
            if not ok:
                raise RuntimeError(f"Backup SQLite integrity check failed: {msg}")
        finally:
            conn.close()
        return True

    @classmethod
    def restore_backup(cls, backup_path, target_uid=None):
        """Validate backup, snapshot current DB, and restore atomically."""
        cls.verify_backup(backup_path)
        uid = target_uid or get_active_workspace_uid() or GUEST_UID
        dest_path = get_account_db_path(uid)

        if dest_path.exists():
            cls.create_backup(reason="pre_restore", uid=uid, source_path=dest_path)

        active_uid = get_active_workspace_uid()
        if active_uid == uid:
            close_database_connection()

        dest_path.parent.mkdir(parents=True, exist_ok=True)
        src_conn = sqlite3.connect(str(backup_path), timeout=10)
        try:
            dst_conn = sqlite3.connect(str(dest_path), timeout=10)
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
        finally:
            src_conn.close()

        conn = open_workspace_database(dest_path, workspace_uid=uid)
        initialize_schema(conn, workspace_uid=uid)
        ok, msg = verify_database_integrity(conn)
        if not ok:
            raise RuntimeError(f"Restored database failed integrity check: {msg}")
        return True
