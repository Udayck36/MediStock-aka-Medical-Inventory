"""Comprehensive validation tests for Barcode v2, Auto/Manual Sync, Guest isolation, and Exit Manager."""

import sqlite3
import threading
import time
from datetime import date, timedelta

import cv2
import numpy as np
import pytest
import zxingcpp
from PyQt5.QtCore import QEvent, QTimer
from PyQt5.QtGui import QCloseEvent
from PyQt5.QtWidgets import QApplication, QDialog, QMessageBox

import database.sqlite_manager as sqlite_manager
import services.account_manager as account_module
import services.mode_manager as mode_module
import services.sync_coordinator as coord_module
from barcode.scanner import BarcodeScannerService, generate_ean13
from config.constants import GUEST_UID, MODE_OFFLINE, MODE_ONLINE, SYNC_MODE_AUTO, SYNC_MODE_MANUAL
from database.repositories.batch_repository import BatchRepository
from database.repositories.credit_repository import CreditRepository
from database.repositories.customer_repository import CustomerRepository
from database.repositories.medicine_repository import MedicineRepository
from database.repositories.supplier_repository import SupplierRepository
from database.schema import initialize_schema
from database.sqlite_manager import get_active_workspace_uid, open_workspace_database
from firebase.auth_service import FirebaseAuthService
from firebase.firestore_service import FirestoreError, FirestoreService, decode_document, encode_document
from firebase.session_manager import AuthSession, SessionManager
from services.account_manager import AccountManager
from services.connectivity import ConnectivityMonitor
from services.exit_manager import (
    ACTION_AUTO_SYNC_AND_EXIT,
    ACTION_EXIT_IMMEDIATELY,
    ACTION_PROMPT_AUTO_OFFLINE,
    ACTION_PROMPT_GUEST,
    ACTION_PROMPT_MANUAL_OFFLINE,
    ACTION_PROMPT_MANUAL_ONLINE,
    CHOICE_CANCEL,
    CHOICE_SAVE_LOCAL_AND_EXIT,
    CHOICE_SYNC_AND_EXIT,
    ExitContext,
    ExitManager,
)
from services.sales_service import SalesService
from services.supplier_service import SupplierService
from services.sync_coordinator import SyncCoordinator
from services.sync_service import OutboxSyncService
from ui.components.barcode_camera import CameraScanWorker, LiveCameraPreviewWidget
from ui.main_window import MainWindow
from ui.pages.feature_panels import BarcodeScannerDialog


def _wait_until(app, predicate, timeout_ms=3000):
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def _make_barcode_canvas(code, fmt, offset_xy=(120, 80), canvas_wh=(640, 480)):
    """Render a real barcode onto a white canvas at an explicit offset position."""
    barcode_obj = zxingcpp.create_barcode(code, fmt)
    img = zxingcpp.write_barcode_to_image(barcode_obj, scale=3)
    arr = np.asarray(img)
    if arr.ndim == 2:
        bgr = cv2.cvtColor(arr, cv2.COLOR_GRAY2BGR)
    else:
        bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)

    cw, ch = canvas_wh
    canvas = np.full((ch, cw, 3), 255, dtype=np.uint8)
    bh, bw = bgr.shape[:2]
    ox, oy = offset_xy
    # Ensure barcode fits inside canvas
    if ox + bw > cw - 20 or oy + bh > ch - 20:
        scale = min((cw - 40 - ox) / bw, (ch - 40 - oy) / bh)
        bgr = cv2.resize(bgr, (max(40, int(bw * scale)), max(40, int(bh * scale))), interpolation=cv2.INTER_NEAREST)
        bh, bw = bgr.shape[:2]
    canvas[oy:oy + bh, ox:ox + bw] = bgr
    return canvas, (ox, oy, bw, bh)


class FakeCredentialStore:
    def __init__(self):
        self.data = {}

    def save_session(self, session):
        self.data[session.uid] = {
            "uid": session.uid,
            "email": session.email,
            "id_token": session.id_token,
            "refresh_token": session.refresh_token,
            "expires_at": session.expires_at,
            "provider": session.provider,
            "display_name": session.display_name,
            "photo_url": session.photo_url,
        }

    def load_session_data(self, uid):
        return self.data.get(uid)

    def delete_session(self, uid):
        self.data.pop(uid, None)


class FakeResp:
    def __init__(self, body, status_code=200):
        self._body = body
        self.status_code = status_code

    def json(self):
        return self._body


class FakeFirestoreHTTP:
    """In-memory Firestore REST server supporting PATCH, GET, and documents:commit."""

    def __init__(self, fail_next=0, sale_exists_403=False):
        self.docs = {}
        self.fail_next = fail_next
        self.sale_exists_403 = sale_exists_403
        self.write_count = 0
        self.commit_count = 0

    def _maybe_fail(self):
        if self.fail_next > 0:
            self.fail_next -= 1
            raise OSError("Simulated network outage")

    def _key(self, url):
        marker = "/users/"
        if marker in url:
            return url.split(marker, 1)[1].split("?", 1)[0]
        return url

    def get(self, url, headers=None, params=None, timeout=None):
        self._maybe_fail()
        key = self._key(url)
        if key in self.docs:
            return FakeResp(self.docs[key], 200)
        # Collection list
        prefix = key.rstrip("/") + "/"
        items = [v for k, v in self.docs.items() if k.startswith(prefix)]
        if items or key.count("/") == 1:
            return FakeResp({"documents": items}, 200)
        return FakeResp({}, 404)

    def patch(self, url, headers=None, params=None, json=None, timeout=None):
        self._maybe_fail()
        self.write_count += 1
        key = self._key(url)
        if self.sale_exists_403 and "/sales/" in key and key in self.docs:
            return FakeResp({"error": "IMMUTABLE"}, 403)
        doc = {
            "name": f"projects/test/databases/(default)/documents/users/{key}",
            "fields": json["fields"],
            "updateTime": f"2026-12-19T00:00:{self.write_count % 60:02d}Z",
        }
        self.docs[key] = doc
        return FakeResp(doc, 200)

    def post(self, url, headers=None, json=None, timeout=None):
        self._maybe_fail()
        self.commit_count += 1
        for write in json.get("writes", []):
            update = write["update"]
            name = update["name"]
            key = self._key(name)
            doc = {
                "name": name,
                "fields": update["fields"],
                "updateTime": f"2026-12-19T00:01:{self.commit_count % 60:02d}Z",
            }
            self.docs[key] = doc
        return FakeResp({"writeResults": [{}]}, 200)


class FakeCapture:
    """Simulated OpenCV VideoCapture that feeds controlled frames and tracks release()."""

    def __init__(self, frames, opened=True):
        self.frames = list(frames)
        self.idx = 0
        self.opened = opened
        self.released = False

    def isOpened(self):
        return self.opened

    def read(self):
        if not self.opened or not self.frames:
            return False, None
        frame = self.frames[min(self.idx, len(self.frames) - 1)]
        self.idx += 1
        return True, frame.copy()

    def release(self):
        self.released = True
        self.opened = False


@pytest.fixture
def isolated_workspace(tmp_path, monkeypatch):
    """Fully isolated temp data dir, SQLite workspace, AccountManager, and settings."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setattr(sqlite_manager, "DATA_DIR", tmp_path)
    monkeypatch.setattr(sqlite_manager, "database_connection", None)
    monkeypatch.setattr(sqlite_manager, "active_workspace_uid", GUEST_UID)
    monkeypatch.setattr(sqlite_manager, "active_workspace_path", None)

    settings_state = {"mode": MODE_OFFLINE, "sync_mode": SYNC_MODE_AUTO, "theme": "dark", "accent_color": "sage"}

    def fake_load():
        return dict(settings_state)

    def fake_save(new_s):
        settings_state.clear()
        settings_state.update(new_s)
        return True

    monkeypatch.setattr(mode_module, "load_settings", fake_load)
    monkeypatch.setattr(mode_module, "save_settings", fake_save)
    monkeypatch.setattr(coord_module, "load_settings", fake_load)
    monkeypatch.setattr(coord_module, "save_settings", fake_save)

    sessions = SessionManager()
    creds = FakeCredentialStore()
    auth = FirebaseAuthService(http_client=FakeFirestoreHTTP(), session_store=sessions)
    acct_mgr = AccountManager(
        registry_path=tmp_path / "metadata" / "account_registry.db",
        credential_store=creds,
        session_store=sessions,
        auth_service=auth,
    )
    mode_mgr = mode_module.ModeManager(settings_loader=fake_load, session_store=sessions)
    http = FakeFirestoreHTTP()
    fs = FirestoreService(http_client=http)
    outbox = OutboxSyncService(firestore=fs, session_store=sessions, mode_mgr=mode_mgr)

    yield {
        "tmp_path": tmp_path,
        "settings": settings_state,
        "sessions": sessions,
        "creds": creds,
        "auth": auth,
        "account_manager": acct_mgr,
        "mode_manager": mode_mgr,
        "http": http,
        "firestore": fs,
        "outbox": outbox,
    }
    sqlite_manager.close_database_connection()


def _make_session(uid="uid-alpha", email="alpha@medistock.test"):
    return AuthSession(
        uid=uid,
        email=email,
        id_token=f"tok-{uid}",
        refresh_token=f"ref-{uid}",
        expires_at=time.time() + 3600,
        provider="password",
    )


# ============================================================
# MODULE 1: BARCODE SCANNING & LIVE CAMERA TESTS
# ============================================================

def test_barcode_detection_multi_format_and_exact_bbox_coordinates(tmp_path):
    ean_code = generate_ean13(42)
    test_cases = [
        (ean_code, zxingcpp.BarcodeFormat.EAN13, (60, 70)),
        ("MED-98765", zxingcpp.BarcodeFormat.Code128, (220, 260)),
        ("QR-PHARMA-2026", zxingcpp.BarcodeFormat.QRCode, (380, 120)),
    ]

    for code, fmt, offset in test_cases:
        canvas, (ox, oy, bw, bh) = _make_barcode_canvas(code, fmt, offset_xy=offset, canvas_wh=(720, 520))
        detections = BarcodeScannerService.detect_barcodes(canvas)
        assert detections, f"Failed to detect {fmt} ({code})"
        det = detections[0]
        assert det["text"] == code
        assert len(det["points"]) == 4

        # Verify bounding box tracks the ACTUAL placed barcode bars inside the canvas (NOT a fixed dummy box)
        # Note: zxing-cpp generated images include a white quiet zone margin around the bars.
        dx, dy, dw, dh = det["bbox"]
        assert ox <= dx <= ox + bw
        assert oy <= dy <= oy + bh
        assert ox <= dx + dw <= ox + bw + 5
        assert oy <= dy + dh <= oy + bh + 5
        assert dw > 20 and dh > 20

        # Also test image file loading
        img_path = tmp_path / f"bc_{code}.png"
        cv2.imwrite(str(img_path), canvas)
        svc = BarcodeScannerService()
        assert svc.scan_from_image(img_path) == code
        frame, img_dets = svc.detect_from_image(img_path)
        assert frame is not None and len(img_dets) >= 1 and img_dets[0]["text"] == code


def test_opencv_fallback_detect_and_decode_with_type_works(monkeypatch):
    """Ensure fixed OpenCV fallback handles detectAndDecodeWithType tuple accurately."""
    import sys

    ean_code = generate_ean13(7)
    canvas, _ = _make_barcode_canvas(ean_code, zxingcpp.BarcodeFormat.EAN13, offset_xy=(120, 120))

    # Disable zxingcpp temporarily to force OpenCV fallback path
    monkeypatch.setattr(BarcodeScannerService, "_detect_with_zxing", staticmethod(lambda _f: []))
    # Verify OpenCV fallback handles non-crash and returns structured list
    dets = BarcodeScannerService.detect_barcodes(canvas)
    assert isinstance(dets, list)

    # Also test exact mocked detectAndDecodeWithType return format (bool, infos, types, points)
    class FakeBCDetector:
        def detectAndDecodeWithType(self, _frame):
            pts = np.array([[[10, 20], [110, 20], [110, 80], [10, 80]]], dtype=np.float32)
            return True, (ean_code,), ("EAN_13",), pts

    class FakeBCModule:
        BarcodeDetector = FakeBCDetector

    monkeypatch.setattr(cv2, "barcode", FakeBCModule(), raising=False)
    dets2 = BarcodeScannerService._detect_with_opencv(canvas)
    assert len(dets2) == 1
    assert dets2[0]["text"] == ean_code
    assert dets2[0]["format"] == "EAN_13"
    assert dets2[0]["bbox"] == (10, 20, 100, 60)


def test_camera_continuous_no_timeout_duplicate_prevention_and_release(isolated_workspace, monkeypatch):
    app = QApplication.instance() or QApplication([])
    code1 = generate_ean13(101)
    code2 = generate_ean13(202)
    frame1, _ = _make_barcode_canvas(code1, zxingcpp.BarcodeFormat.EAN13, offset_xy=(100, 100))
    frame2, _ = _make_barcode_canvas(code2, zxingcpp.BarcodeFormat.EAN13, offset_xy=(180, 150))
    blank = np.full((480, 640, 3), 255, dtype=np.uint8)

    # Frame sequence: code1 repeated 5x (should emit ONCE), then blank, then code2
    cap = FakeCapture([frame1, frame1, frame1, frame1, frame1, blank, frame2])
    monkeypatch.setattr(BarcodeScannerService, "open_camera_capture", staticmethod(lambda idx=0: cap))

    # 1. Verify scan_from_camera has NO default timeout (timeout_seconds=None)
    import inspect
    sig = inspect.signature(BarcodeScannerService.scan_from_camera)
    assert sig.parameters["timeout_seconds"].default is None

    # 2. Verify CameraScanWorker duplicate guard + continuous scanning + release
    detected = []
    worker = CameraScanWorker(scanner_service=BarcodeScannerService(), duplicate_cooldown=5.0)
    worker.barcode_detected.connect(lambda d: detected.append(d["text"]))

    dlg = BarcodeScannerDialog(
        scanner_service=BarcodeScannerService(),
        auto_start_camera=False,
        worker_factory=lambda: worker,
    )
    dlg.start_camera()

    # Wait until at least frame1 is emitted
    assert _wait_until(app, lambda: len(detected) >= 1, timeout_ms=4000)
    assert detected[0] == code1
    assert dlg.code_input.text() == code1
    # Ensure duplicate spam did NOT occur
    assert detected.count(code1) == 1

    # Verify close cleanly stops worker AND releases camera hardware
    dlg.close()
    app.processEvents()
    assert not dlg.is_camera_running()
    assert cap.released is True


def test_camera_unavailable_handled_gracefully(isolated_workspace, monkeypatch):
    app = QApplication.instance() or QApplication([])

    def _fail_open(_idx=0):
        raise RuntimeError("No camera detected or camera permission denied.")

    monkeypatch.setattr(BarcodeScannerService, "open_camera_capture", staticmethod(_fail_open))

    dlg = BarcodeScannerDialog(scanner_service=BarcodeScannerService(), auto_start_camera=True)
    assert _wait_until(app, lambda: "No camera" in dlg.result_label.text(), timeout_ms=3000)
    assert dlg.status_badge.text() == "Camera Error"
    assert dlg.camera_preview._state == "error"
    dlg.close()
    app.processEvents()


def test_live_camera_preview_coordinate_mapping_and_painting(isolated_workspace):
    app = QApplication.instance() or QApplication([])
    preview = LiveCameraPreviewWidget()
    preview.resize(640, 480)
    code = generate_ean13(55)
    canvas, _ = _make_barcode_canvas(code, zxingcpp.BarcodeFormat.EAN13, offset_xy=(200, 140), canvas_wh=(640, 480))
    dets = BarcodeScannerService.detect_barcodes(canvas)
    preview.show_static_frame(canvas, dets)
    assert preview._state == "detected"
    mapped = preview.map_frame_point(320, 240)
    assert abs(mapped.x() - 320) < 5
    assert abs(mapped.y() - 240) < 5
    # Verify paint executes cleanly with no exceptions
    preview.grab()
    preview.close()
    app.processEvents()


# ============================================================
# MODULE 2 & 4: SYNC MODES, PERSISTENCE, IDEMPOTENCY, GUEST
# ============================================================

def test_sync_mode_persistence_and_auto_vs_manual_behavior(isolated_workspace):
    app = QApplication.instance() or QApplication([])
    env = isolated_workspace
    acct_mgr = env["account_manager"]
    session = _make_session("uid-sync-1", "sync1@medistock.test")
    acct_mgr.register_account(session)
    acct_mgr.activate_account_workspace(session.uid)

    conn_state = {"online": True}
    monitor = ConnectivityMonitor(probe_fn=lambda: conn_state["online"])
    monitor.check_now()

    coord = SyncCoordinator(
        account_manager=acct_mgr,
        outbox_sync=env["outbox"],
        auth_service=env["auth"],
        session_manager=env["sessions"],
        connectivity_monitor=monitor,
        check_interval_ms=60000,
        debounce_ms=150,
    )
    coord.start()

    # Default is AUTO SYNC
    assert coord.get_sync_mode() == SYNC_MODE_AUTO

    # Switch to MANUAL SYNC and verify persisted across new AccountManager instance
    coord.set_sync_mode(SYNC_MODE_MANUAL)
    assert acct_mgr.get_sync_mode(session.uid) == SYNC_MODE_MANUAL
    acct_mgr_reloaded = AccountManager(
        registry_path=env["tmp_path"] / "metadata" / "account_registry.db",
        credential_store=env["creds"],
        session_store=env["sessions"],
        auth_service=env["auth"],
    )
    assert acct_mgr_reloaded.get_sync_mode(session.uid) == SYNC_MODE_MANUAL

    # Add medicine in MANUAL mode while online -> MUST NOT auto-upload
    med_id = MedicineRepository().add_medicine("Paracetamol 500", "Tablet", "Acme", minimum_stock=5)
    time.sleep(0.35)
    app.processEvents()
    assert acct_mgr.get_pending_sync_count(session.uid) == 1
    assert env["http"].write_count == 0

    # Connectivity drops & returns in MANUAL mode -> STILL MUST NOT auto-upload
    monitor.set_connected_state(False)
    coord._on_connectivity_result(True, False)
    coord._on_connectivity_result(True, True)
    time.sleep(0.3)
    app.processEvents()
    assert env["http"].write_count == 0
    assert acct_mgr.get_pending_sync_count(session.uid) == 1

    # Explicit Sync Now uploads everything!
    ok, res = coord.sync_blocking(ignore_backoff=True)
    assert ok is True
    assert res["pushed"] == 1
    assert acct_mgr.get_pending_sync_count(session.uid) == 0
    assert acct_mgr.get_account(session.uid)["last_synced_at"] is not None

    # Switch to AUTO SYNC while offline -> stays queued locally
    coord.set_sync_mode(SYNC_MODE_AUTO)
    monitor.set_connected_state(False)
    BatchRepository().add_batch(
        med_id,
        "PCM-01",
        (date.today() + timedelta(days=365)).isoformat(),
        10.0,
        15.0,
        100,
    )
    time.sleep(0.3)
    app.processEvents()
    assert acct_mgr.get_pending_sync_count(session.uid) == 1

    # Internet reconnects in AUTO SYNC -> automatically retries and pushes pending changes!
    conn_state["online"] = True
    changed, is_conn = monitor.check_now()
    coord._on_connectivity_result(changed, is_conn)
    assert _wait_until(app, lambda: acct_mgr.get_pending_sync_count(session.uid) == 0, timeout_ms=4000)

    coord.stop()


def test_idempotent_stock_delta_and_sale_retry_prevents_duplicates(isolated_workspace):
    env = isolated_workspace
    session = _make_session("uid-idem", "idem@medistock.test")
    env["account_manager"].register_account(session)
    env["account_manager"].activate_account_workspace(session.uid)

    med_id = MedicineRepository().add_medicine("Amoxicillin", "Capsule", "GSK", minimum_stock=5)
    batch_id = BatchRepository().add_batch(
        med_id,
        "AMX-01",
        (date.today() + timedelta(days=200)).isoformat(),
        5.0,
        10.0,
        50,
    )
    # Sync initial medicine and batch (qty=50)
    res1 = env["outbox"].sync_account_now(uid=session.uid, session=session)
    assert res1["pushed"] == 2

    # Create a sale of 5 units -> deducts batch to 45 locally and creates sale + stock_delta events
    sale = SalesService().create_sale([{"batch_id": batch_id, "quantity": 5}], payment_type="cash")
    pending = env["outbox"].get_pending_events(session.uid)
    stock_ev = [e for e in pending if e["operation"] == "stock_delta"][0]
    sale_ev = [e for e in pending if e["entity_type"] == "sales"][0]

    # First sync commits stock_delta (50 -> 45) and sale
    env["outbox"].sync_account_now(uid=session.uid, session=session)
    batch_key = f"{session.uid}/batches/{stock_ev['entity_uuid']}"
    remote_qty = int(env["http"].docs[batch_key]["fields"]["quantity"]["integerValue"])
    assert remote_qty == 45

    # Simulate interrupted response: replay the EXACT SAME stock_delta event_uuid directly!
    env["firestore"].apply_stock_delta_safe(
        session.uid,
        stock_ev["entity_uuid"],
        delta=-5,
        expected_base_version=1,
        id_token=session.id_token,
        event_uuid=stock_ev["event_uuid"],
    )
    remote_qty_after_retry = int(env["http"].docs[batch_key]["fields"]["quantity"]["integerValue"])
    # MUST STILL BE 45 — NEVER double-deducted to 40!
    assert remote_qty_after_retry == 45

    # Simulate immutable sale retry returning HTTP 403 -> treated as idempotent success!
    env["http"].sale_exists_403 = True
    import json as _json
    retried = env["firestore"].upsert_document(
        session.uid,
        "sales",
        sale_ev["entity_uuid"],
        _json.loads(sale_ev["payload_json"]),
        id_token=session.id_token,
    )
    assert retried["document_id"] == sale["sale_uuid"]


def test_purchase_order_restocking_enqueues_sync_events(isolated_workspace):
    env = isolated_workspace
    session = _make_session("uid-po", "po@medistock.test")
    env["account_manager"].register_account(session)
    env["account_manager"].activate_account_workspace(session.uid)

    med_id = MedicineRepository().add_medicine("Zincovit", "Syrup", "Apex", minimum_stock=20)
    sup_svc = SupplierService()
    sup_id = sup_svc.add_supplier("MedSupply Co", lead_time_days=2)
    po_id = SupplierRepository().create_purchase_order(sup_id, 500.0, status="draft")
    SupplierRepository().add_purchase_order_item(po_id, med_id, 10, 50.0)
    sup_svc.receive_purchase_order(po_id)

    pending = env["outbox"].get_pending_events(session.uid)
    types = {e["entity_type"] for e in pending}
    assert "purchases" in types
    assert "batches" in types
    assert "suppliers" in types
    assert "medicines" in types


def test_guest_mode_persistence_and_zero_firebase_activity(isolated_workspace):
    env = isolated_workspace
    acct_mgr = env["account_manager"]
    acct_mgr.activate_guest_workspace()

    # Create and modify inventory in Guest Mode
    med_id = MedicineRepository().add_medicine("Guest Aspirin", "Tablet", "LocalPharm", minimum_stock=3)
    MedicineRepository().update_medicine(med_id, minimum_stock=8)
    assert get_active_workspace_uid() == GUEST_UID

    # Confirm zero sync queue rows and zero Firebase calls
    row = sqlite_manager.fetch_one("SELECT COUNT(*) AS cnt FROM sync_queue")
    assert int(row["cnt"]) == 0
    assert env["http"].write_count == 0
    with pytest.raises(RuntimeError, match="Guest Mode"):
        env["outbox"].sync_account_now(uid=GUEST_UID)

    # Close and reopen Guest workspace -> data is fully preserved!
    sqlite_manager.close_database_connection()
    acct_mgr.activate_guest_workspace()
    meds = MedicineRepository().get_all_medicines()
    assert len(meds) == 1
    assert meds[0]["medicine_name"] == "Guest Aspirin"
    assert meds[0]["minimum_stock"] == 8


# ============================================================
# MODULE 3 & 5: SIDEBAR UI & INTELLIGENT EXIT MANAGEMENT
# ============================================================

def test_exit_manager_decision_matrix_all_scenarios():
    # A0: Auth + no pending -> exit immediately
    assert ExitManager.plan_exit(ExitContext("u1", False, True, "a@b.c", True, SYNC_MODE_AUTO, 0, False, False)).action == ACTION_EXIT_IMMEDIATELY

    # A1: Auth + online + Auto Sync + pending -> auto sync & exit
    p1 = ExitManager.plan_exit(ExitContext("u1", False, True, "a@b.c", True, SYNC_MODE_AUTO, 3, False, False))
    assert p1.action == ACTION_AUTO_SYNC_AND_EXIT

    # A2: Auth + online + Manual Sync + pending -> exact 3-option dialog
    p2 = ExitManager.plan_exit(ExitContext("u1", False, True, "a@b.c", True, SYNC_MODE_MANUAL, 2, False, False))
    assert p2.action == ACTION_PROMPT_MANUAL_ONLINE
    assert p2.heading == "You have unsynchronized changes."
    assert [label for _, label in p2.buttons] == ["Sync Now & Exit", "Save Locally & Exit", "Cancel"]

    # A3: Auth + offline + Auto Sync + pending -> exact offline auto message
    p3 = ExitManager.plan_exit(ExitContext("u1", False, True, "a@b.c", False, SYNC_MODE_AUTO, 4, False, False))
    assert p3.action == ACTION_PROMPT_AUTO_OFFLINE
    assert p3.heading == "You're currently offline."
    assert "synchronize them automatically when your internet connection returns" in p3.message
    assert [label for _, label in p3.buttons] == ["Save Locally & Exit", "Cancel"]

    # A4: Auth + offline + Manual Sync + pending -> exact offline manual message
    p4 = ExitManager.plan_exit(ExitContext("u1", False, True, "a@b.c", False, SYNC_MODE_MANUAL, 1, False, False))
    assert p4.action == ACTION_PROMPT_MANUAL_OFFLINE
    assert p4.heading == "You're currently offline. Your changes are safely stored locally."
    assert [label for _, label in p4.buttons] == ["Save Locally & Exit", "Cancel"]

    # B: Guest Mode -> Save Changes Before Exiting?
    p5 = ExitManager.plan_exit(ExitContext(GUEST_UID, True, False, "", False, "local", 0, False, False))
    assert p5.action == ACTION_PROMPT_GUEST
    assert p5.heading == "Save Changes Before Exiting?"
    assert [label for _, label in p5.buttons] == ["Save Changes & Exit", "Cancel"]


def test_sidebar_controls_guest_vs_authenticated_and_exit_flows(isolated_workspace, monkeypatch):
    app = QApplication.instance() or QApplication([])
    env = isolated_workspace
    acct_mgr = env["account_manager"]

    # --- PART 1: GUEST MODE sidebar & Cancel / Save Exit ---
    acct_mgr.activate_guest_workspace()
    MedicineRepository().add_medicine("Guest Med", "Tablet", "Local")
    monitor = ConnectivityMonitor(probe_fn=lambda: False)

    seen_plans = []
    next_choice = {"choice": CHOICE_CANCEL, "accept": False}

    class FakeExitDialog:
        def __init__(self, plan, parent=None):
            seen_plans.append(plan)
            self.choice = next_choice["choice"]

        def exec_(self):
            return QDialog.Accepted if next_choice["accept"] else QDialog.Rejected

    win = MainWindow(
        mode_manager=env["mode_manager"],
        auth_service=env["auth"],
        session_manager=env["sessions"],
        account_manager=acct_mgr,
        outbox_sync=env["outbox"],
        connectivity_monitor=monitor,
        exit_dialog_factory=FakeExitDialog,
    )

    # Sidebar in Guest Mode: LOCAL MODE visible, cloud sync controls hidden
    assert win.sidebar.local_mode_badge.isVisibleTo(win.sidebar)
    assert not win.sidebar.auth_sync_panel.isVisibleTo(win.sidebar)
    assert not win.sidebar.sync_now_button.isVisibleTo(win.sidebar)

    # Cancel exit keeps window open
    next_choice.update(choice=CHOICE_CANCEL, accept=False)
    assert win.close() is False
    assert seen_plans[-1].action == ACTION_PROMPT_GUEST

    # Save Changes & Exit closes and preserves Guest data
    next_choice.update(choice=CHOICE_SAVE_LOCAL_AND_EXIT, accept=True)
    assert win.close() is True
    assert len(MedicineRepository().get_all_medicines()) == 1

    # --- PART 2: AUTHENTICATED sidebar & Exit Scenarios ---
    session = _make_session("uid-ui-exit", "exit@medistock.test")
    acct_mgr.register_account(session)
    acct_mgr.activate_account_workspace(session.uid)
    acct_mgr.set_sync_mode(session.uid, SYNC_MODE_MANUAL)
    MedicineRepository().add_medicine("Auth Med", "Syrup", "Cloud")

    online_flag = {"val": True}
    monitor2 = ConnectivityMonitor(probe_fn=lambda: online_flag["val"])
    monitor2.check_now()

    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: warnings.append(a))

    class FakeProgressDialog:
        def __init__(self, sync_coordinator, heading="", total=0, parent=None):
            self.sync_coordinator = sync_coordinator
            self.sync_succeeded = False
            self.error_message = ""

        def start_sync(self, ignore_backoff=True):
            ok, info = self.sync_coordinator.sync_blocking(ignore_backoff=ignore_backoff)
            self.sync_succeeded = ok
            if not ok:
                self.error_message = str(info)

        def exec_(self):
            return QDialog.Accepted if self.sync_succeeded else QDialog.Rejected

    win2 = MainWindow(
        mode_manager=env["mode_manager"],
        auth_service=env["auth"],
        session_manager=env["sessions"],
        account_manager=acct_mgr,
        outbox_sync=env["outbox"],
        connectivity_monitor=monitor2,
        exit_dialog_factory=FakeExitDialog,
        sync_progress_factory=FakeProgressDialog,
    )
    app.processEvents()

    # Sidebar in Authenticated MANUAL Mode: sync panel visible, Sync Now button visible, LOCAL badge hidden
    assert not win2.sidebar.local_mode_badge.isVisibleTo(win2.sidebar)
    assert win2.sidebar.auth_sync_panel.isVisibleTo(win2.sidebar)
    assert win2.sidebar.sync_now_button.isVisibleTo(win2.sidebar)
    assert "1 pending" in win2.sidebar.pending_label.text()

    # Scenario A2: Online + Manual + Cancel
    next_choice.update(choice=CHOICE_CANCEL, accept=False)
    assert win2.close() is False
    assert seen_plans[-1].action == ACTION_PROMPT_MANUAL_ONLINE

    # Scenario A2: Online + Manual + Sync Now & Exit -> syncs and clears pending!
    next_choice.update(choice=CHOICE_SYNC_AND_EXIT, accept=True)
    assert win2.close() is True
    assert acct_mgr.get_pending_sync_count(session.uid) == 0

    # Scenario A1 Failure: Auto Sync + Online + network failure -> preserves local data & notifies user!
    acct_mgr.set_sync_mode(session.uid, SYNC_MODE_AUTO)
    MedicineRepository().add_medicine("Unsynced Med", "Capsule", "SafeLocal")
    env["http"].fail_next = 5  # force failure

    win3 = MainWindow(
        mode_manager=env["mode_manager"],
        auth_service=env["auth"],
        session_manager=env["sessions"],
        account_manager=acct_mgr,
        outbox_sync=env["outbox"],
        connectivity_monitor=ConnectivityMonitor(probe_fn=lambda: True),
        exit_dialog_factory=FakeExitDialog,
        sync_progress_factory=FakeProgressDialog,
    )
    assert not win3.sidebar.sync_now_button.isVisibleTo(win3.sidebar)  # hidden in Auto Sync
    assert win3.close() is True
    assert warnings, "Expected user warning when Auto Sync fails on exit"
    assert acct_mgr.get_pending_sync_count(session.uid) == 1  # pending retained!
    assert any(m["medicine_name"] == "Unsynced Med" for m in MedicineRepository().get_all_medicines())

    # Scenario A3: Auto Sync + No Internet + pending -> shows offline auto message & keeps pending
    win4 = MainWindow(
        mode_manager=env["mode_manager"],
        auth_service=env["auth"],
        session_manager=env["sessions"],
        account_manager=acct_mgr,
        outbox_sync=env["outbox"],
        connectivity_monitor=ConnectivityMonitor(probe_fn=lambda: False),
        exit_dialog_factory=FakeExitDialog,
    )
    next_choice.update(choice=CHOICE_SAVE_LOCAL_AND_EXIT, accept=True)
    assert win4.close() is True
    assert seen_plans[-1].action == ACTION_PROMPT_AUTO_OFFLINE
    assert acct_mgr.get_pending_sync_count(session.uid) == 1

    # Scenario A4: Manual Sync + No Internet + pending -> shows offline manual message & keeps pending
    acct_mgr.set_sync_mode(session.uid, SYNC_MODE_MANUAL)
    win5 = MainWindow(
        mode_manager=env["mode_manager"],
        auth_service=env["auth"],
        session_manager=env["sessions"],
        account_manager=acct_mgr,
        outbox_sync=env["outbox"],
        connectivity_monitor=ConnectivityMonitor(probe_fn=lambda: False),
        exit_dialog_factory=FakeExitDialog,
    )
    next_choice.update(choice=CHOICE_SAVE_LOCAL_AND_EXIT, accept=True)
    assert win5.close() is True
    assert seen_plans[-1].action == ACTION_PROMPT_MANUAL_OFFLINE
    assert acct_mgr.get_pending_sync_count(session.uid) == 1

    # Scenario A0: Authenticated + no pending -> exits immediately with zero dialogs
    env["http"].fail_next = 0
    count_before = len(seen_plans)
    assert env["outbox"].sync_account_now(uid=session.uid, session=session, ignore_backoff=True)["failed"] == 0
    win6 = MainWindow(
        mode_manager=env["mode_manager"],
        auth_service=env["auth"],
        session_manager=env["sessions"],
        account_manager=acct_mgr,
        outbox_sync=env["outbox"],
        connectivity_monitor=ConnectivityMonitor(probe_fn=lambda: True),
        exit_dialog_factory=FakeExitDialog,
    )
    assert win6.close() is True
    assert len(seen_plans) == count_before
    app.processEvents()
