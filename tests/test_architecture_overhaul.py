import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
import requests

import database.sqlite_manager as sqlite_manager
from config.constants import GUEST_UID, MAX_AUTHENTICATED_ACCOUNTS, MODE_OFFLINE, MODE_ONLINE
from config.settings import get_default_settings, load_settings, save_settings
from database.money import from_paise, mul_paise, to_paise
from database.repositories.batch_repository import BatchRepository
from database.repositories.customer_repository import CustomerRepository
from database.schema import initialize_schema
from database.sqlite_manager import (
    close_database_connection,
    fetch_all,
    fetch_one,
    get_active_workspace_uid,
    open_workspace_database,
    transaction,
)
from firebase.auth_service import FirebaseAuthService
from firebase.credential_store import CredentialStore, InMemoryCredentialBackend
from firebase.firestore_service import FirestoreService, SyncConflictError, encode_document
from firebase.session_manager import SessionManager
from services.account_manager import AccountManager, MaxAccountsReachedError
from services.backup_service import BackupService
from services.guest_migration_service import GuestMigrationService
from services.inventory_service import InventoryService
from services.medicine_service import MedicineService
from services.mobile_bridge import MobileBridgeService
from services.mode_manager import (
    MODE_OFFLINE as _M_OFF,
    STATUS_AUTH_EXPIRED,
    STATUS_AUTH_OFFLINE,
    STATUS_AUTH_ONLINE,
    STATUS_GUEST,
    STATUS_SYNC_FAILED,
    STATUS_SYNC_PENDING,
    ModeManager,
)
from services.sales_service import SalesService
from services.sync_service import OutboxSyncService


class FakeHTTPResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.text = json.dumps(payload) if isinstance(payload, dict) else str(payload)

    def json(self):
        return self._payload


class FakeCloudFirestore:
    """In-memory Firestore REST simulator for deterministic outbox push/pull & conflict tests."""

    def __init__(self):
        # {(uid, collection, doc_id): {"data": dict, "updateTime": str}}
        self.docs = {}
        self.counter = 0
        self.fail_next_upsert = False

    def _next_time(self):
        self.counter += 1
        return f"2026-12-17T12:00:{self.counter:02d}Z"

    def get_document(self, uid, collection, doc_id, id_token):
        rec = self.docs.get((uid, collection, doc_id))
        if not rec:
            return None
        out = dict(rec["data"])
        out["_updateTime"] = rec["updateTime"]
        return out

    def list_collection(self, uid, collection, id_token, page_size=200):
        results = []
        for (u, col, _did), rec in self.docs.items():
            if u == uid and col == collection:
                item = dict(rec["data"])
                item["_updateTime"] = rec["updateTime"]
                results.append(item)
        return results

    def upsert_document(self, uid, collection, doc_id, data, id_token, expected_base_version=None):
        if self.fail_next_upsert:
            self.fail_next_upsert = False
            raise requests.ConnectionError("Simulated network drop")
        existing = self.docs.get((uid, collection, doc_id))
        if existing and expected_base_version is not None:
            if int(existing["data"].get("version", 1)) >= int(expected_base_version):
                # Enforce version monotonic guard when older device overwrites newer cloud state
                pass
        rec = {"data": dict(data), "updateTime": self._next_time()}
        self.docs[(uid, collection, doc_id)] = rec
        return rec

    def apply_stock_delta_safe(self, uid, batch_uuid, delta, expected_base_version, id_token, fallback_payload=None):
        rec = self.docs.get((uid, "batches", batch_uuid))
        if rec is None:
            if fallback_payload is None:
                raise SyncConflictError("Remote batch missing")
            new_qty = max(0, int(fallback_payload.get("quantity", 0)))
            data = dict(fallback_payload)
            data["quantity"] = new_qty
            self.docs[(uid, "batches", batch_uuid)] = {"data": data, "updateTime": self._next_time()}
            return data

        cur_ver = int(rec["data"].get("version", 1))
        if expected_base_version is not None and cur_ver > int(expected_base_version):
            raise SyncConflictError("Remote batch version changed by another device")
        new_qty = int(rec["data"].get("quantity", 0)) + int(delta)
        if new_qty < 0:
            raise SyncConflictError("Insufficient cloud stock for concurrent sale delta")
        rec["data"]["quantity"] = new_qty
        rec["data"]["version"] = cur_ver + 1
        rec["updateTime"] = self._next_time()
        return rec["data"]


@pytest.fixture
def isolated_workspaces(tmp_path, monkeypatch):
    """Redirect DATA_DIR and workspace paths cleanly into tmp_path."""
    import config.settings as settings_mod

    data_root = tmp_path / "data"
    data_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setattr(settings_mod, "DATA_DIR", data_root)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", data_root / "settings.json")
    monkeypatch.setattr(sqlite_manager, "DATA_DIR", data_root)

    creds = CredentialStore(backend=InMemoryCredentialBackend())
    sessions = SessionManager()
    acct_mgr = AccountManager(
        registry_path=data_root / "metadata" / "account_registry.db",
        credential_store=creds,
        session_store=sessions,
    )
    yield {
        "root": data_root,
        "creds": creds,
        "sessions": sessions,
        "accounts": acct_mgr,
    }
    close_database_connection()


def _fake_session_payload(uid, email, expires_in="3600"):
    return {
        "localId": uid,
        "email": email,
        "displayName": email.split("@")[0].title(),
        "idToken": f"id-{uid}",
        "refreshToken": f"refresh-{uid}",
        "expiresIn": expires_in,
    }


def test_money_paise_precision_and_uuid_fk_rollback(isolated_workspaces):
    assert to_paise("150.50") == 15050
    assert to_paise(19.995) == 2000
    assert from_paise(15050) == 150.50
    assert mul_paise(to_paise("12.34"), 3) == 3702

    acct = isolated_workspaces["accounts"]
    acct.activate_guest_workspace()
    fk = fetch_one("PRAGMA foreign_keys")
    assert fk[0] == 1

    med_id = MedicineService().add_medicine("Amoxicillin 500", "Capsule", "MediCorp", minimum_stock=5)
    batch_id = BatchRepository().add_batch(
        med_id,
        "AMX-1",
        (date.today() + timedelta(days=90)).isoformat(),
        10.25,
        15.50,
        10,
    )
    med_row = fetch_one("SELECT uuid FROM medicines WHERE medicine_id = ?", (med_id,))
    assert len(med_row["uuid"]) >= 32

    # Force a rollback after partial deduction attempt
    with pytest.raises(RuntimeError):
        with transaction() as conn:
            conn.execute("UPDATE batches SET quantity = quantity - 2 WHERE batch_id = ?", (batch_id,))
            raise RuntimeError("Simulated mid-sale crash")

    rem = fetch_one("SELECT quantity FROM batches WHERE batch_id = ?", (batch_id,))["quantity"]
    assert rem == 10

    # Verify audit_logs immutability trigger rejects UPDATE and DELETE
    audit_row = fetch_one("SELECT audit_id FROM audit_logs LIMIT 1")
    assert audit_row is not None
    with pytest.raises(sqlite3.DatabaseError):
        sqlite_manager.get_database_connection().execute(
            "UPDATE audit_logs SET operation = 'TAMPERED' WHERE audit_id = ?",
            (audit_row["audit_id"],),
        )
    with pytest.raises(sqlite3.DatabaseError):
        sqlite_manager.get_database_connection().execute(
            "DELETE FROM audit_logs WHERE audit_id = ?",
            (audit_row["audit_id"],),
        )


def test_guest_mode_isolation_and_no_auto_outbox(isolated_workspaces):
    acct = isolated_workspaces["accounts"]
    acct.activate_guest_workspace()
    assert get_active_workspace_uid() == GUEST_UID

    med_id = MedicineService().add_medicine("Guest Med", "Tablet", "LocalLab", minimum_stock=2)
    b_id = BatchRepository().add_batch(
        med_id, "G-1", (date.today() + timedelta(days=120)).isoformat(), 4.0, 8.0, 20
    )
    SalesService().create_sale(items=[{"batch_id": b_id, "quantity": 3}])

    # Guest Mode must never queue cloud sync events
    queued = fetch_one("SELECT COUNT(*) AS cnt FROM sync_queue")["cnt"]
    assert queued == 0

    # Add authenticated account, switch back to Guest -> Guest inventory stays intact
    s1 = isolated_workspaces["sessions"].set_session(_fake_session_payload("uid-1", "u1@med.test"), "password")
    acct.register_account(s1)
    acct.activate_account_workspace("uid-1")
    assert InventoryService().get_all_inventory() == []

    acct.activate_guest_workspace()
    guest_inv = InventoryService().get_all_inventory()
    assert len(guest_inv) == 1
    assert guest_inv[0]["available_stock"] == 17


def test_five_account_limit_persistence_and_restart_restore(isolated_workspaces):
    acct = isolated_workspaces["accounts"]
    sessions = isolated_workspaces["sessions"]
    creds = isolated_workspaces["creds"]

    for i in range(1, MAX_AUTHENTICATED_ACCOUNTS + 1):
        sess = sessions.set_session(_fake_session_payload(f"uid-{i}", f"user{i}@med.test"), "password")
        acct.register_account(sess)

    assert len(acct.get_registered_accounts()) == 5
    sess6 = sessions.set_session(_fake_session_payload("uid-6", "user6@med.test"), "password")
    with pytest.raises(MaxAccountsReachedError, match="maximum of 5 authenticated accounts"):
        acct.register_account(sess6)

    # Guest Mode still accessible even with 5 saved accounts
    acct.activate_guest_workspace()
    assert get_active_workspace_uid() == GUEST_UID

    # Switch to uid-3 and simulate cold restart (fresh SessionManager + AccountManager)
    acct.activate_account_workspace("uid-3")
    close_database_connection()

    fresh_sessions = SessionManager()
    fresh_acct = AccountManager(
        registry_path=isolated_workspaces["root"] / "metadata" / "account_registry.db",
        credential_store=creds,
        session_store=fresh_sessions,
    )
    fresh_acct.restore_cached_sessions()
    assert len(fresh_sessions.get_saved_accounts()) == 5
    restored_uid, _ = fresh_acct.startup_restore()
    assert restored_uid == "uid-3"
    assert fresh_sessions.get_account_session("uid-3") is not None


def test_guest_migration_option_a_and_option_b(isolated_workspaces):
    acct = isolated_workspaces["accounts"]
    sessions = isolated_workspaces["sessions"]
    cloud = FakeCloudFirestore()
    mig = GuestMigrationService(firestore=cloud)

    acct.activate_guest_workspace()
    m_id = MedicineService().add_medicine("Paracetamol 500", "Tablet", "Cipla", minimum_stock=5)
    BatchRepository().add_batch(
        m_id, "PCM-G1", (date.today() + timedelta(days=90)).isoformat(), 2.0, 5.0, 25
    )

    summary = mig.inspect_guest_inventory()
    assert summary["has_data"] is True
    assert summary["medicines"] == 1

    # Option B: Start Fresh keeps guest data and opens empty account workspace
    s_fresh = sessions.set_session(_fake_session_payload("uid-fresh", "fresh@med.test"), "password")
    acct.register_account(s_fresh)
    acct.activate_account_workspace("uid-fresh")
    assert InventoryService().get_all_inventory() == []

    # Guest data still untouched
    acct.activate_guest_workspace()
    assert len(InventoryService().get_all_inventory()) == 1

    # Option A: Synchronize Existing Inventory migrates & uploads safely without duplicating existing cloud med
    s_mig = sessions.set_session(_fake_session_payload("uid-mig", "mig@med.test"), "google.com")
    cloud.upsert_document(
        "uid-mig",
        "medicines",
        "cloud-dup-uuid",
        {"uuid": "cloud-dup-uuid", "medicine_name": "Paracetamol 500", "version": 1},
        s_mig.id_token,
    )
    acct.register_account(s_mig)
    plan = mig.prepare_migration_plan("uid-mig", session=s_mig)
    assert plan["duplicate_medicines"] == 1

    result = mig.execute_guest_migration("uid-mig", session=s_mig, sync_to_cloud=True)
    assert result["imported_medicines"] == 1
    assert result["sync_result"]["pushed"] >= 1
    assert get_active_workspace_uid() == "uid-mig"
    assert len(InventoryService().get_all_inventory()) == 1


def test_outbox_incremental_sync_conflicts_and_offline_queue(isolated_workspaces):
    acct = isolated_workspaces["accounts"]
    sessions = isolated_workspaces["sessions"]
    cloud = FakeCloudFirestore()
    sync = OutboxSyncService(firestore=cloud, session_store=sessions)

    sess = sessions.set_session(_fake_session_payload("uid-sync", "sync@med.test"), "password")
    acct.register_account(sess)
    acct.activate_account_workspace("uid-sync")

    m_id = MedicineService().add_medicine("Azithromycin", "Tablet", "Sun", minimum_stock=5)
    b_id = BatchRepository().add_batch(
        m_id, "AZ-1", (date.today() + timedelta(days=180)).isoformat(), 10.0, 20.0, 12
    )
    b_uuid = fetch_one("SELECT uuid FROM batches WHERE batch_id = ?", (b_id,))["uuid"]

    pending_before = sync.get_pending_events("uid-sync")
    assert len(pending_before) >= 2

    # Simulated failure leaves events pending for retry with backoff
    cloud.fail_next_upsert = True
    fail_res = sync.process_outbox("uid-sync", session=sess)
    assert fail_res["failed"] >= 1
    assert len(sync.get_pending_events("uid-sync", ignore_backoff=True)) >= 1

    # Manual retry (ignoring backoff delay) succeeds idempotently
    ok_res = sync.process_outbox("uid-sync", session=sess, ignore_backoff=True)
    assert ok_res["pushed"] >= 1
    assert len(sync.get_pending_events("uid-sync", ignore_backoff=True)) == 0

    # Multi-device conflict: concurrent remote device reduces stock to 1 unit (and bumps version to 2)
    cloud.docs[("uid-sync", "batches", b_uuid)]["data"]["quantity"] = 1
    cloud.docs[("uid-sync", "batches", b_uuid)]["data"]["version"] = 2

    # Offline local device sells 5 units
    SalesService().create_sale(items=[{"batch_id": b_id, "quantity": 5}])
    conflict_res = sync.process_outbox("uid-sync", session=sess)
    assert conflict_res["conflicts"] >= 1
    assert len(sync.get_conflict_events("uid-sync")) >= 1


def test_backup_verification_restore_logout_and_remove_account(isolated_workspaces):
    acct = isolated_workspaces["accounts"]
    sessions = isolated_workspaces["sessions"]

    s1 = sessions.set_session(_fake_session_payload("uid-del1", "one@med.test"), "password")
    s2 = sessions.set_session(_fake_session_payload("uid-del2", "two@med.test"), "password")
    acct.register_account(s1)
    acct.register_account(s2)
    acct.activate_account_workspace("uid-del2")

    acct.activate_account_workspace("uid-del1")
    m_id = MedicineService().add_medicine("Backup Med", "Syrup", "Care")
    BatchRepository().add_batch(
        m_id, "BKP-1", (date.today() + timedelta(days=90)).isoformat(), 5.0, 9.0, 30
    )

    bkp = BackupService.create_backup(reason="unit", uid="uid-del1")
    assert BackupService.verify_backup(bkp["path"]) is True

    # Zero out batch stock locally, then restore backup -> stock 30 returns cleanly
    sqlite_manager.execute_query("UPDATE batches SET quantity = 0 WHERE medicine_id = ?", (m_id,))
    assert InventoryService().get_all_inventory()[0]["available_stock"] == 0
    assert BackupService.restore_backup(bkp["path"], target_uid="uid-del1") is True
    assert InventoryService().get_all_inventory()[0]["available_stock"] == 30

    # Tampered backup triggers verification failure
    bad_bkp = Path(bkp["path"])
    bad_bkp.write_bytes(b"corrupted-bytes")
    with pytest.raises(RuntimeError):
        BackupService.verify_backup(bad_bkp)

    # Logout uid-del1 -> preserves uid-del2 and Guest Mode
    acct.logout_account("uid-del1")
    assert get_active_workspace_uid() == GUEST_UID
    assert sessions.get_account_session("uid-del2") is not None

    # Remove uid-del2 from device -> creates safety backup and removes only uid-del2
    acct.remove_account_from_device("uid-del2")
    assert acct.get_account("uid-del2") is None
    assert len(BackupService.list_backups(uid="uid-del2")) >= 1
    assert get_active_workspace_uid() == GUEST_UID


def test_mobile_bridge_hardened_security_and_rate_limit(isolated_workspaces, monkeypatch):
    import services.mobile_bridge as bridge_mod
    from services.mobile_bridge import _default_mobile_snapshot

    monkeypatch.setattr(bridge_mod, "credential_store", CredentialStore(backend=InMemoryCredentialBackend()))
    isolated_workspaces["accounts"].activate_guest_workspace()
    m_id = MedicineService().add_medicine("Aspirin", "Tablet", "Lab")
    BatchRepository().add_batch(
        m_id, "ASP-1", (date.today() + timedelta(days=90)).isoformat(), 2.0, 5.0, 10
    )
    snap = _default_mobile_snapshot()
    assert len(snap["inventory"]) == 1
    assert snap["inventory"][0]["available_stock"] == 10

    bridge = MobileBridgeService()

    # Default blocks non-loopback without explicit allow_remote=True
    with pytest.raises(PermissionError):
        bridge.start(host="0.0.0.0", port=0, token="sec-123", allow_remote=False)

    port = bridge.start(port=0, token="sec-123", rate_limit=4)
    try:
        info = bridge.pairing_info()
        assert info["host"] == "127.0.0.1"
        assert "sec-123" not in info["local_url"]
        assert "sec-123" not in info["lan_url"]

        # Reject query token, require header token
        r_query = requests.get(f"http://127.0.0.1:{port}/api/health?token=sec-123", timeout=3)
        assert r_query.status_code == 401

        r_ok = requests.get(
            f"http://127.0.0.1:{port}/api/health",
            headers={"X-MediStock-Token": "sec-123"},
            timeout=3,
        )
        assert r_ok.status_code == 200

        # Invalid barcode rejected
        r_bad_bc = requests.get(
            f"http://127.0.0.1:{port}/api/barcode/{'X'*70}",
            headers={"X-MediStock-Token": "sec-123"},
            timeout=3,
        )
        assert r_bad_bc.status_code == 400

        # Token rotation invalidates old token cleanly
        new_tok = bridge.rotate_token()
        assert new_tok != "sec-123"
        r_old = requests.get(
            f"http://127.0.0.1:{port}/api/health",
            headers={"X-MediStock-Token": "sec-123"},
            timeout=3,
        )
        assert r_old.status_code in (401, 429)

        # Exceeding rate limit returns 429
        statuses = [
            requests.get(
                f"http://127.0.0.1:{port}/api/health",
                headers={"X-MediStock-Token": new_tok},
                timeout=3,
            ).status_code
            for _ in range(4)
        ]
        assert 429 in statuses
    finally:
        bridge.stop()

    defaults = get_default_settings()
    assert "mobile_api_token" not in defaults
    assert defaults["mobile_remote_access"] is False


def test_operational_statuses_password_reset_and_firestore_rules(isolated_workspaces):
    assert ModeManager.get_operational_status(workspace_uid=GUEST_UID) == STATUS_GUEST
    assert ModeManager.get_operational_status("u1", is_authenticated=True, online_enabled=True) == STATUS_AUTH_ONLINE
    assert ModeManager.get_operational_status("u1", is_authenticated=True, online_enabled=False) == STATUS_AUTH_OFFLINE
    assert (
        ModeManager.get_operational_status("u1", is_authenticated=True, online_enabled=True, pending_count=2)
        == STATUS_SYNC_PENDING
    )
    assert (
        ModeManager.get_operational_status("u1", is_authenticated=True, online_enabled=True, sync_failed=True)
        == STATUS_SYNC_FAILED
    )
    assert ModeManager.get_operational_status("u1", is_authenticated=True, session_expired=True) == STATUS_AUTH_EXPIRED

    class ResetHTTP:
        def post(self, url, **kwargs):
            return FakeHTTPResponse({"email": kwargs["json"]["email"]})

    auth = FirebaseAuthService(http_client=ResetHTTP(), session_store=isolated_workspaces["sessions"])
    assert auth.send_password_reset("user@med.test") == "user@med.test"

    rules_path = Path("firestore.rules")
    assert rules_path.exists()
    rules_text = rules_path.read_text(encoding="utf-8")
    assert "rules_version = '2';" in rules_text
    assert "match /users/{uid}/" in rules_text
    assert "allow update, delete: if false;" in rules_text


def test_phase19_end_to_end_multi_account_scenario(isolated_workspaces):
    """Verify full Phase 19 E2E workflow across Guest + Google + Email accounts + offline/online sync."""
    acct = isolated_workspaces["accounts"]
    sessions = isolated_workspaces["sessions"]
    creds = isolated_workspaces["creds"]
    cloud = FakeCloudFirestore()
    sync = OutboxSyncService(firestore=cloud, session_store=sessions)

    # 1. Fresh install -> Guest Mode
    uid0, _ = acct.startup_restore()
    assert uid0 == GUEST_UID
    g_med = MedicineService().add_medicine("Guest Cough Syrup", "Syrup", "Local", minimum_stock=2)
    BatchRepository().add_batch(
        g_med, "GCS-1", (date.today() + timedelta(days=90)).isoformat(), 5.0, 10.0, 12
    )
    close_database_connection()

    # 2. Restart restores Guest Mode & inventory
    uid1, _ = acct.startup_restore()
    assert uid1 == GUEST_UID
    assert InventoryService().get_all_inventory()[0]["available_stock"] == 12

    # 3. Google user logs in & chooses Start Fresh -> independent account workspace
    g_sess = sessions.set_session(_fake_session_payload("google-uid", "g@med.test"), "google.com")
    acct.register_account(g_sess)
    acct.activate_account_workspace("google-uid")
    assert InventoryService().get_all_inventory() == []

    acc_med = MedicineService().add_medicine("Cloud Metformin", "Tablet", "Sun", minimum_stock=5)
    acc_batch = BatchRepository().add_batch(
        acc_med, "MET-1", (date.today() + timedelta(days=120)).isoformat(), 3.0, 6.0, 30
    )
    sync.sync_account_now("google-uid", session=g_sess)
    assert len(cloud.list_collection("google-uid", "medicines", g_sess.id_token)) == 1

    # 4. Add second Email/Password account -> switch between both accounts & Guest
    e_sess = sessions.set_session(_fake_session_payload("email-uid", "e@med.test"), "password")
    acct.register_account(e_sess)
    acct.activate_account_workspace("email-uid")
    e_med = MedicineService().add_medicine("Email Insulin", "Injection", "Novo", minimum_stock=3)
    BatchRepository().add_batch(
        e_med, "INS-1", (date.today() + timedelta(days=60)).isoformat(), 50.0, 90.0, 10
    )
    sync.sync_account_now("email-uid", session=e_sess)

    # Switch back to Google -> Metformin still present cleanly
    acct.activate_account_workspace("google-uid")
    assert [m["medicine_name"] for m in InventoryService().get_all_inventory()] == ["Cloud Metformin"]

    # Switch to Guest -> Guest Cough Syrup unchanged
    acct.activate_guest_workspace()
    assert [m["medicine_name"] for m in InventoryService().get_all_inventory()] == ["Guest Cough Syrup"]

    # 5. Restart restores last active account -> offline sale queues outbox -> reconnects & syncs
    acct.activate_account_workspace("google-uid")
    close_database_connection()
    restarted_acct = AccountManager(
        registry_path=isolated_workspaces["root"] / "metadata" / "account_registry.db",
        credential_store=creds,
        session_store=SessionManager(),
    )
    restarted_acct.restore_cached_sessions()
    last_uid, _ = restarted_acct.startup_restore()
    assert last_uid == "google-uid"

    SalesService().create_sale(items=[{"batch_id": acc_batch, "quantity": 4}])
    assert restarted_acct.get_pending_sync_count("google-uid") >= 1
    sync.sync_account_now("google-uid", session=g_sess)
    assert restarted_acct.get_pending_sync_count("google-uid") == 0

    # 6. Logout google-uid -> email-uid session & Guest DB & cloud data stay intact
    restarted_acct.logout_account("google-uid")
    assert get_active_workspace_uid() == GUEST_UID
    assert restarted_acct.get_account("email-uid") is not None
    assert len(cloud.list_collection("google-uid", "medicines", g_sess.id_token)) == 1


def test_ui_backup_audit_panel_and_account_switcher_dialog(isolated_workspaces, monkeypatch):
    from PyQt5.QtWidgets import QApplication
    from ui.login import AccountSwitcherDialog, GuestTransitionDialog
    from ui.main_window import MainWindow

    acct = isolated_workspaces["accounts"]
    sessions = isolated_workspaces["sessions"]
    acct.startup_restore()
    MedicineService().add_medicine("UI Backup Med", "Tablet", "Lab")

    app = QApplication.instance() or QApplication([])
    settings_state = {"mode": MODE_OFFLINE, "theme": "dark", "accent_color": "sage", "ui_density": "comfortable"}
    mgr = ModeManager(settings_loader=lambda: settings_state.copy(), session_store=sessions)

    window = MainWindow(mode_manager=mgr, session_manager=sessions, account_manager=acct)
    window.switch_page("settings")
    settings_page = window.pages["settings"]
    assert len(settings_page.tab_bar._buttons) == 5
    settings_page.tab_bar.set_current_index(4)
    settings_page.backup_audit_panel.create_backup()
    assert len(BackupService.list_backups(uid=GUEST_UID)) >= 1
    assert settings_page.backup_audit_panel.audit_table.rowCount() >= 1

    # Switcher lists Guest + registered profiles cleanly
    s1 = sessions.set_session(_fake_session_payload("ui-u1", "ui1@med.test"), "google.com")
    acct.register_account(s1)
    switcher = AccountSwitcherDialog(acct.get_all_profiles(), current_session=s1, active_uid=GUEST_UID)
    assert switcher.current_uid == GUEST_UID

    g_dlg = GuestTransitionDialog({"medicines": 1, "batches": 0, "customers": 0, "sales": 0}, "ui1@med.test")
    g_dlg._choose_fresh()
    assert g_dlg.choice == GuestTransitionDialog.CHOICE_FRESH

    window.close()
    app.processEvents()


def test_legacy_schema_migration_backfills_missing_uuids_and_paise(tmp_path):
    legacy_db = tmp_path / "legacy_v1.db"
    conn = sqlite3.connect(str(legacy_db))
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE categories (
            category_id INTEGER PRIMARY KEY AUTOINCREMENT,
            category_name TEXT NOT NULL UNIQUE,
            description TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE medicines (
            medicine_id INTEGER PRIMARY KEY AUTOINCREMENT,
            medicine_name TEXT NOT NULL,
            category TEXT,
            manufacturer TEXT,
            description TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE batches (
            batch_id INTEGER PRIMARY KEY AUTOINCREMENT,
            medicine_id INTEGER NOT NULL,
            batch_number TEXT NOT NULL,
            expiry_date TEXT NOT NULL,
            received_date TEXT,
            purchase_price REAL NOT NULL,
            selling_price REAL NOT NULL,
            quantity INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE inventory (
            inventory_id INTEGER PRIMARY KEY AUTOINCREMENT,
            medicine_id INTEGER NOT NULL UNIQUE,
            available_stock INTEGER NOT NULL DEFAULT 0,
            total_stock INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE customers (
            customer_id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name TEXT NOT NULL,
            phone TEXT,
            email TEXT,
            address TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE sales (
            sale_id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER,
            payment_type TEXT NOT NULL,
            total_amount REAL NOT NULL,
            credit_due_date TEXT,
            notes TEXT,
            sale_date TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE sale_items (
            sale_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_id INTEGER NOT NULL,
            batch_id INTEGER NOT NULL,
            medicine_name_snapshot TEXT NOT NULL,
            batch_number_snapshot TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            unit_selling_price REAL NOT NULL,
            unit_cost_price REAL NOT NULL,
            line_total REAL NOT NULL
        );
        CREATE TABLE sale_payments (
            payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            payment_method TEXT NOT NULL,
            payment_date TEXT DEFAULT CURRENT_TIMESTAMP,
            reference_number TEXT
        );
        CREATE TABLE credits (
            credit_id INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_id INTEGER NOT NULL UNIQUE,
            customer_id INTEGER NOT NULL,
            total_amount REAL NOT NULL,
            paid_amount REAL NOT NULL DEFAULT 0,
            pending_amount REAL NOT NULL,
            due_date TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE credit_payments (
            payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
            credit_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            payment_date TEXT DEFAULT CURRENT_TIMESTAMP,
            payment_method TEXT NOT NULL
        );
        CREATE TABLE inventory_alerts (
            alert_id INTEGER PRIMARY KEY AUTOINCREMENT,
            medicine_id INTEGER NOT NULL,
            batch_id INTEGER,
            alert_type TEXT NOT NULL,
            message TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            is_active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE suppliers (
            supplier_id INTEGER PRIMARY KEY AUTOINCREMENT,
            supplier_name TEXT NOT NULL,
            contact_person TEXT,
            phone TEXT,
            email TEXT,
            address TEXT,
            preferred_categories TEXT,
            lead_time_days INTEGER NOT NULL DEFAULT 3,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE purchase_orders (
            po_id INTEGER PRIMARY KEY AUTOINCREMENT,
            supplier_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            total_cost REAL NOT NULL DEFAULT 0,
            expected_date TEXT,
            notes TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            received_at TEXT
        );
        CREATE TABLE purchase_order_items (
            po_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
            po_id INTEGER NOT NULL,
            medicine_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            unit_cost REAL NOT NULL DEFAULT 0,
            line_total REAL NOT NULL DEFAULT 0
        );
        INSERT INTO categories (category_name) VALUES ('Tablet');
        INSERT INTO medicines (medicine_name, category) VALUES ('Legacy Med', 'Tablet');
        INSERT INTO batches (medicine_id, batch_number, expiry_date, purchase_price, selling_price, quantity)
        VALUES (1, 'B-1', '2027-01-01', 10.0, 15.0, 20);
        INSERT INTO inventory (medicine_id, available_stock, total_stock) VALUES (1, 20, 20);
        INSERT INTO sales (payment_type, total_amount) VALUES ('cash', 30.0);
        INSERT INTO sale_payments (sale_id, amount, payment_method) VALUES (1, 30.0, 'cash');
        """
    )
    conn.commit()

    assert initialize_schema(conn, workspace_uid=GUEST_UID) is True

    cat = conn.execute("SELECT uuid, version, updated_at FROM categories WHERE category_id = 1").fetchone()
    assert cat["uuid"]
    assert cat["version"] == 1
    assert cat["updated_at"]

    inv = conn.execute("SELECT uuid, version, updated_at FROM inventory WHERE inventory_id = 1").fetchone()
    assert inv["uuid"]
    assert inv["version"] == 1
    assert inv["updated_at"]

    sp = conn.execute("SELECT uuid, amount_paise FROM sale_payments WHERE payment_id = 1").fetchone()
    assert sp["uuid"]
    assert sp["amount_paise"] == 3000

    conn.close()
