import os
import re
import sys
import traceback
from datetime import datetime

# In PyInstaller windowed mode (console=False), sys.stdout/stderr may be None.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QApplication, QMessageBox

from config.constants import APP_ICON_PATH, APP_NAME, APP_ORGANIZATION, APP_VERSION, GUEST_UID, MODE_OFFLINE, MODE_ONLINE
from config.settings import DATA_DIR, LOGS_DIR, is_frozen, load_settings
from database.sqlite_manager import close_database_connection
from services.account_manager import account_manager
from services.desktop_notification_service import register_windows_app_identity
from services.mode_manager import mode_manager
from ui.main_window import MainWindow
from ui.styles import apply_application_theme

_SECRET_LOG_RE = re.compile(r"(re_[A-Za-z0-9_]{8,}|AIza[0-9A-Za-z\-_]{20,})")


def _write_error_log(exc_type, exc_value, exc_tb):
    try:
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        log_file = LOGS_DIR / "medistock_error.log"
        raw = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        redacted = _SECRET_LOG_RE.sub("<redacted>", raw)
        with open(log_file, "a", encoding="utf-8") as fh:
            fh.write(f"\n[{datetime.now().isoformat(timespec='seconds')}]\n{redacted}\n")
        return log_file
    except Exception:
        return None


def _install_exception_hook():
    def _handle_exception(exc_type, exc_value, exc_tb):
        log_file = _write_error_log(exc_type, exc_value, exc_tb)
        if is_frozen() and QApplication.instance() is not None:
            hint = f"\n\nDetails saved to:\n{log_file}" if log_file else ""
            QMessageBox.critical(
                None,
                f"{APP_NAME} — Unexpected Error",
                f"MediStock encountered an unexpected error:\n{exc_value}{hint}",
            )
        else:
            sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _handle_exception


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    _install_exception_hook()
    register_windows_app_identity()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(APP_ORGANIZATION)
    app.setWindowIcon(QIcon(str(APP_ICON_PATH)))

    # Restore cached sessions from Windows Credential Manager & open last active workspace
    account_manager.restore_cached_sessions()
    active_uid, _ = account_manager.startup_restore()
    app.aboutToQuit.connect(close_database_connection)

    settings = load_settings()
    if active_uid == GUEST_UID:
        if settings.get("mode") != MODE_OFFLINE:
            mode_manager.set_mode(MODE_OFFLINE)
    else:
        if settings.get("mode") == MODE_ONLINE and account_manager._sessions.get_account_session(active_uid):
            mode_manager.set_mode(MODE_ONLINE)
        else:
            mode_manager.set_mode(MODE_OFFLINE)

    apply_application_theme(
        app,
        settings.get("theme", "dark"),
        settings.get("accent_color", "sage"),
        settings.get("ui_density", "comfortable"),
    )

    window = MainWindow(account_manager=account_manager)
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
