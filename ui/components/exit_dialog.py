"""Theme-aware dialogs for intelligent exit confirmation and sync progress."""

from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from services.exit_manager import (
    CHOICE_CANCEL,
    CHOICE_SAVE_LOCAL_AND_EXIT,
    CHOICE_SYNC_AND_EXIT,
    ExitPlan,
)
from ui.components.animations import InteractiveCard


class ExitConfirmDialog(QDialog):
    """Theme-aware dialog presenting exact exit options for Auth and Guest users."""

    def __init__(self, plan: ExitPlan, parent=None):
        super().__init__(parent)
        self.plan = plan
        self.choice = CHOICE_CANCEL

        self.setWindowTitle(plan.title or "Exit MediStock")
        self.setModal(True)
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(12)

        card = InteractiveCard(corner_radius=14)
        card.setObjectName("workspacePanel")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        heading = QLabel(plan.heading)
        heading.setObjectName("panelTitle")
        heading.setWordWrap(True)
        layout.addWidget(heading)

        message = QLabel(plan.message)
        message.setObjectName("helperText")
        message.setWordWrap(True)
        layout.addWidget(message)

        if plan.detail:
            detail = QLabel(plan.detail)
            detail.setObjectName("reportSummary")
            detail.setWordWrap(True)
            layout.addWidget(detail)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch()

        self.action_buttons = {}
        for choice_id, label in plan.buttons:
            btn = QPushButton(label)
            btn.setCursor(Qt.PointingHandCursor)
            if choice_id in (CHOICE_SYNC_AND_EXIT,):
                btn.setObjectName("primaryAction")
            elif choice_id == CHOICE_SAVE_LOCAL_AND_EXIT and len(plan.buttons) == 2:
                btn.setObjectName("primaryAction")
            else:
                btn.setObjectName("secondaryAction")
            btn.clicked.connect(lambda checked=False, c=choice_id: self._select(c))
            btn_row.addWidget(btn)
            self.action_buttons[choice_id] = btn

        layout.addLayout(btn_row)
        root.addWidget(card)

    def _select(self, choice_id):
        self.choice = choice_id
        if choice_id == CHOICE_CANCEL:
            self.reject()
        else:
            self.accept()


class _ExitSyncWorker(QThread):
    progress = pyqtSignal(int, int)
    finished_result = pyqtSignal(bool, object)

    def __init__(self, sync_coordinator, ignore_backoff=True):
        super().__init__()
        self.sync_coordinator = sync_coordinator
        self.ignore_backoff = ignore_backoff

    def run(self):
        def _cb(done, total, _event=None):
            self.progress.emit(int(done), int(total))

        ok, info = self.sync_coordinator.sync_blocking(
            ignore_backoff=self.ignore_backoff,
            progress_callback=_cb,
        )
        self.finished_result.emit(bool(ok), info)


class SyncOnExitProgressDialog(QDialog):
    """Displays real synchronization progress during Auto Sync or Sync Now & Exit."""

    def __init__(self, sync_coordinator, heading="Synchronizing Pending Changes…", total=0, parent=None):
        super().__init__(parent)
        self.sync_coordinator = sync_coordinator
        self.sync_succeeded = False
        self.sync_result = None
        self.error_message = ""
        self._worker = None

        self.setWindowTitle("MediStock — Synchronizing")
        self.setModal(True)
        self.setMinimumWidth(420)
        self.setWindowFlag(Qt.WindowCloseButtonHint, False)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)

        card = InteractiveCard(corner_radius=14)
        card.setObjectName("workspacePanel")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        self.title_label = QLabel(heading)
        self.title_label.setObjectName("panelTitle")
        self.title_label.setWordWrap(True)
        layout.addWidget(self.title_label)

        self.status_label = QLabel(
            f"Preparing {total} pending change(s)…" if total > 0 else "Checking cloud synchronization…"
        )
        self.status_label.setObjectName("helperText")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(True)
        if total > 0:
            self.progress_bar.setRange(0, total)
            self.progress_bar.setValue(0)
        else:
            self.progress_bar.setRange(0, 0)
        layout.addWidget(self.progress_bar)

        root.addWidget(card)

    def start_sync(self, ignore_backoff=True):
        worker = _ExitSyncWorker(self.sync_coordinator, ignore_backoff=ignore_backoff)
        worker.progress.connect(self._on_progress)
        worker.finished_result.connect(self._on_finished)
        self._worker = worker
        worker.start()

    def _on_progress(self, done, total):
        if total > 0:
            self.progress_bar.setRange(0, total)
            self.progress_bar.setValue(min(done, total))
            self.status_label.setText(f"Synchronized {done} of {total} change(s)…")

    def _on_finished(self, ok, info):
        self.sync_succeeded = bool(ok)
        if ok:
            self.sync_result = info
            self.status_label.setText("Synchronization complete.")
            self.accept()
        else:
            self.error_message = str(info or "Synchronization failed.")
            self.reject()

    def reject(self):
        # Prevent cancelling mid-write while worker is still running
        if self._worker is not None and self._worker.isRunning():
            return
        super().reject()
