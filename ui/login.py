from PyQt5.QtCore import QEasingCurve, QPropertyAnimation, Qt, pyqtSignal
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config.constants import APP_ICON_PATH, GUEST_UID, MAX_AUTHENTICATED_ACCOUNTS
from firebase.auth_service import (
    AuthenticationCancelled,
    FirebaseAuthError,
    auth_service as default_auth_service,
)
from ui.components.animations import InteractiveCard


class LoginDialog(QDialog):
    """Firebase Email/Password, Registration, and Google OAuth dialog for Online Mode."""

    _auth_finished = pyqtSignal(object, object)
    _reset_finished = pyqtSignal(object, object)

    def __init__(self, auth_service=None, parent=None):
        super().__init__(parent)
        self.auth_service = auth_service or default_auth_service
        self.session = None
        self._busy = False
        self._mode = "login"

        self.setObjectName("loginDialog")
        self.setWindowTitle("MediStock — Sign in for Online Mode")
        self.setWindowIcon(QIcon(str(APP_ICON_PATH)))
        self.setModal(True)
        self.setFixedWidth(450)

        self._auth_finished.connect(self._handle_auth_result)
        self._reset_finished.connect(self._handle_reset_result)
        self._init_ui()
        self._apply_dialog_style()
        self._set_auth_tab("login")

    def _init_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(14)

        card = InteractiveCard(corner_radius=16)
        card.setObjectName("loginCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(24, 22, 24, 22)
        card_layout.setSpacing(14)

        header = QHBoxLayout()
        header.setSpacing(12)
        badge = QLabel()
        badge.setObjectName("loginBrandBadge")
        badge.setFixedSize(42, 42)
        badge.setAlignment(Qt.AlignCenter)
        pixmap = QIcon(str(APP_ICON_PATH)).pixmap(30, 30)
        if pixmap.isNull():
            badge.setText("M")
        else:
            badge.setPixmap(pixmap)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        eyebrow = QLabel("ONLINE MODE AUTHENTICATION")
        eyebrow.setObjectName("loginEyebrow")
        title = QLabel("Connect to MediStock Cloud")
        title.setObjectName("loginTitle")
        subtitle = QLabel("Sign in or create an account to enable Firebase Online Mode.")
        subtitle.setObjectName("loginSubtitle")
        subtitle.setWordWrap(True)
        title_col.addWidget(eyebrow)
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header.addWidget(badge)
        header.addLayout(title_col, 1)
        card_layout.addLayout(header)

        # Segmented mode switch (Sign In / Create Account)
        tabs = QHBoxLayout()
        tabs.setSpacing(6)
        self.login_tab_button = QPushButton("Sign In")
        self.login_tab_button.setObjectName("authTabButton")
        self.login_tab_button.setCursor(Qt.PointingHandCursor)
        self.login_tab_button.clicked.connect(lambda: self._set_auth_tab("login"))

        self.register_tab_button = QPushButton("Create Account")
        self.register_tab_button.setObjectName("authTabButton")
        self.register_tab_button.setCursor(Qt.PointingHandCursor)
        self.register_tab_button.clicked.connect(lambda: self._set_auth_tab("register"))
        tabs.addWidget(self.login_tab_button, 1)
        tabs.addWidget(self.register_tab_button, 1)
        card_layout.addLayout(tabs)

        self.error_label = QLabel()
        self.error_label.setObjectName("loginError")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        card_layout.addWidget(self.error_label)

        self.form_stack = QStackedWidget()

        # Sign In page
        login_page = QWidget()
        login_form = QVBoxLayout(login_page)
        login_form.setContentsMargins(0, 4, 0, 0)
        login_form.setSpacing(10)

        self.login_email = QLineEdit()
        self.login_email.setPlaceholderText("Email address")
        self.login_email.returnPressed.connect(self.submit_login)

        self.login_password = QLineEdit()
        self.login_password.setPlaceholderText("Password")
        self.login_password.setEchoMode(QLineEdit.Password)
        self.login_password.returnPressed.connect(self.submit_login)

        self.login_button = QPushButton("Sign In && Activate Online Mode")
        self.login_button.setObjectName("loginPrimaryButton")
        self.login_button.setCursor(Qt.PointingHandCursor)
        self.login_button.clicked.connect(self.submit_login)

        self.reset_password_button = QPushButton("Forgot Password?")
        self.reset_password_button.setObjectName("loginCancelButton")
        self.reset_password_button.setCursor(Qt.PointingHandCursor)
        self.reset_password_button.clicked.connect(self.submit_password_reset)

        login_form.addWidget(self._field_label("EMAIL ADDRESS"))
        login_form.addWidget(self.login_email)
        login_form.addWidget(self._field_label("PASSWORD"))
        login_form.addWidget(self.login_password)
        login_form.addWidget(self.reset_password_button, alignment=Qt.AlignRight)
        login_form.addSpacing(2)
        login_form.addWidget(self.login_button)
        self.form_stack.addWidget(login_page)

        # Register page
        register_page = QWidget()
        register_form = QVBoxLayout(register_page)
        register_form.setContentsMargins(0, 4, 0, 0)
        register_form.setSpacing(10)

        self.register_email = QLineEdit()
        self.register_email.setPlaceholderText("Email address")

        self.register_password = QLineEdit()
        self.register_password.setPlaceholderText("Password (min 6 characters)")
        self.register_password.setEchoMode(QLineEdit.Password)

        self.register_confirm = QLineEdit()
        self.register_confirm.setPlaceholderText("Confirm password")
        self.register_confirm.setEchoMode(QLineEdit.Password)
        self.register_confirm.returnPressed.connect(self.submit_register)

        self.register_button = QPushButton("Create Account && Activate Online Mode")
        self.register_button.setObjectName("loginPrimaryButton")
        self.register_button.setCursor(Qt.PointingHandCursor)
        self.register_button.clicked.connect(self.submit_register)

        register_form.addWidget(self._field_label("EMAIL ADDRESS"))
        register_form.addWidget(self.register_email)
        register_form.addWidget(self._field_label("PASSWORD"))
        register_form.addWidget(self.register_password)
        register_form.addWidget(self._field_label("CONFIRM PASSWORD"))
        register_form.addWidget(self.register_confirm)
        register_form.addSpacing(4)
        register_form.addWidget(self.register_button)
        self.form_stack.addWidget(register_page)

        card_layout.addWidget(self.form_stack)

        divider = QLabel("or continue with")
        divider.setObjectName("loginDivider")
        divider.setAlignment(Qt.AlignCenter)
        card_layout.addWidget(divider)

        self.google_button = QPushButton("G   Continue with Google")
        self.google_button.setObjectName("loginGoogleButton")
        self.google_button.setCursor(Qt.PointingHandCursor)
        self.google_button.clicked.connect(self.submit_google_login)
        card_layout.addWidget(self.google_button)

        footer = QHBoxLayout()
        self.status_label = QLabel("")
        self.status_label.setObjectName("loginStatus")
        self.cancel_button = QPushButton("Stay Offline")
        self.cancel_button.setObjectName("loginCancelButton")
        self.cancel_button.setCursor(Qt.PointingHandCursor)
        self.cancel_button.clicked.connect(self.reject)
        footer.addWidget(self.status_label, 1)
        footer.addWidget(self.cancel_button)
        card_layout.addLayout(footer)

        root.addWidget(card)

    @staticmethod
    def _field_label(text):
        label = QLabel(text)
        label.setObjectName("loginFieldLabel")
        return label

    def _apply_dialog_style(self):
        self.setStyleSheet("""
        QDialog#loginDialog {
            background-color: #090E1A;
            color: #EDF2FA;
        }
        QFrame#loginCard {
            background-color: #131C2E;
            border: 1px solid #253349;
            border-radius: 16px;
        }
        QLabel#loginBrandBadge {
            background-color: rgba(57, 255, 20, 26);
            border: 1px solid rgba(57, 255, 20, 120);
            border-radius: 11px;
            color: #39FF14;
            font-weight: 700;
            font-size: 18px;
        }
        QLabel#loginEyebrow {
            color: #39FF14;
            font-size: 10px;
            font-weight: 700;
            letter-spacing: 1.3px;
        }
        QLabel#loginTitle {
            color: #F4F7FC;
            font-size: 18px;
            font-weight: 700;
        }
        QLabel#loginSubtitle, QLabel#loginDivider, QLabel#loginStatus {
            color: #9BA9BE;
            font-size: 12px;
        }
        QLabel#loginFieldLabel {
            color: #8493A8;
            font-size: 10px;
            font-weight: 700;
            letter-spacing: 0.8px;
        }
        QLabel#loginError {
            color: #FFB7B7;
            background-color: #3D252D;
            border: 1px solid #79434E;
            border-radius: 9px;
            padding: 9px 11px;
            font-size: 12px;
        }
        QPushButton#authTabButton {
            background-color: #162136;
            color: #9BA9BE;
            border: 1px solid #253349;
            border-radius: 9px;
            padding: 8px 12px;
            font-weight: 600;
        }
        QPushButton#authTabButton[active="true"] {
            background-color: rgba(57, 255, 20, 28);
            color: #39FF14;
            border: 1px solid rgba(57, 255, 20, 145);
            font-weight: 700;
        }
        QLineEdit {
            background-color: #162136;
            color: #EDF2FA;
            border: 1px solid #2A3A54;
            border-radius: 10px;
            padding: 10px 12px;
            font-size: 13px;
        }
        QLineEdit:focus {
            border: 1px solid #39FF14;
        }
        QPushButton#loginPrimaryButton {
            background-color: #39FF14;
            color: #061A04;
            border: none;
            border-radius: 10px;
            padding: 10px 14px;
            font-size: 13px;
            font-weight: 700;
        }
        QPushButton#loginPrimaryButton:hover {
            background-color: #6BFF4D;
        }
        QPushButton#loginPrimaryButton:disabled {
            background-color: #253349;
            color: #7C8BA1;
        }
        QPushButton#loginGoogleButton {
            background-color: #1A263D;
            color: #EDF2FA;
            border: 1px solid #334663;
            border-radius: 10px;
            padding: 10px 14px;
            font-weight: 600;
        }
        QPushButton#loginGoogleButton:hover {
            border-color: #39FF14;
            background-color: #20304B;
        }
        QPushButton#loginCancelButton {
            background-color: transparent;
            color: #9BA9BE;
            border: 1px solid #2A3A54;
            border-radius: 9px;
            padding: 7px 14px;
            font-weight: 600;
        }
        QPushButton#loginCancelButton:hover {
            color: #EDF2FA;
            border-color: #4D6282;
        }
        """)

    def _set_auth_tab(self, mode):
        self._mode = mode
        is_login = mode == "login"
        self.form_stack.setCurrentIndex(0 if is_login else 1)
        self.login_tab_button.setProperty("active", is_login)
        self.register_tab_button.setProperty("active", not is_login)
        for btn in (self.login_tab_button, self.register_tab_button):
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self.error_label.hide()

    def _set_busy(self, busy, status_text=""):
        self._busy = busy
        for widget in (
            self.login_tab_button,
            self.register_tab_button,
            self.login_email,
            self.login_password,
            self.login_button,
            self.reset_password_button,
            self.register_email,
            self.register_password,
            self.register_confirm,
            self.register_button,
            self.google_button,
        ):
            widget.setEnabled(not busy)
        self.status_label.setText(status_text)

    def _show_error(self, message):
        self.error_label.setText(str(message))
        self.error_label.show()

    def _run_async(self, future_fn, status_text):
        if self._busy:
            return
        self.error_label.hide()
        self._set_busy(True, status_text)
        try:
            future = future_fn()
        except Exception as error:
            self._handle_auth_result(None, error)
            return

        if hasattr(future, "add_done_callback"):
            def _on_done(completed_future):
                try:
                    result = completed_future.result()
                    self._auth_finished.emit(result, None)
                except Exception as error:
                    self._auth_finished.emit(None, error)

            future.add_done_callback(_on_done)
        else:
            self._handle_auth_result(future, None)

    def _handle_auth_result(self, session, error):
        self._set_busy(False, "")
        if error is not None:
            if isinstance(error, (FirebaseAuthError, AuthenticationCancelled)):
                self._show_error(str(error))
            else:
                self._show_error(f"Authentication failed: {error}")
            return
        self.session = session
        self.accept()

    def submit_login(self):
        email = self.login_email.text()
        password = self.login_password.text()
        self._run_async(
            lambda: self.auth_service.login_async(email, password),
            "Signing in with Firebase…",
        )

    def submit_register(self):
        email = self.register_email.text()
        password = self.register_password.text()
        confirm = self.register_confirm.text()
        self._run_async(
            lambda: self.auth_service.register_async(email, password, confirm),
            "Creating Firebase account…",
        )

    def submit_google_login(self):
        self._run_async(
            lambda: self.auth_service.sign_in_with_google_async(),
            "Waiting for Google sign-in in browser…",
        )

    def submit_password_reset(self):
        email = self.login_email.text().strip()
        if not email or "@" not in email:
            self._show_error("Enter your email address above first to send a reset link.")
            return
        if self._busy:
            return
        self.error_label.hide()
        self._set_busy(True, "Sending password reset email…")
        try:
            future = self.auth_service.send_password_reset_async(email)
        except Exception as error:
            self._handle_reset_result(None, error)
            return

        if hasattr(future, "add_done_callback"):
            def _on_done(completed_future):
                try:
                    self._reset_finished.emit(completed_future.result(), None)
                except Exception as error:
                    self._reset_finished.emit(None, error)

            future.add_done_callback(_on_done)
        else:
            self._handle_reset_result(future, None)

    def _handle_reset_result(self, sent_email, error):
        self._set_busy(False, "")
        if error is not None:
            self._show_error(str(error))
            return
        self.status_label.setText(f"Password reset email sent to {sent_email}.")


class GuestTransitionDialog(QDialog):
    """Prompt user when transitioning from populated Guest Mode into an authenticated account."""

    CHOICE_MIGRATE = "migrate"
    CHOICE_FRESH = "fresh"

    def __init__(self, guest_summary, account_email="", plan_provider=None, parent=None):
        super().__init__(parent)
        self.guest_summary = dict(guest_summary or {})
        self.account_email = account_email
        self.plan_provider = plan_provider
        self.choice = None
        self.migration_plan = None

        self.setObjectName("loginDialog")
        self.setWindowTitle("MediStock — Existing Local Inventory Detected")
        self.setWindowIcon(QIcon(str(APP_ICON_PATH)))
        self.setModal(True)
        self.setFixedWidth(490)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        card = InteractiveCard(corner_radius=16)
        card.setObjectName("loginCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)

        eyebrow = QLabel("WORKSPACE TRANSITION")
        eyebrow.setObjectName("loginEyebrow")
        title = QLabel("Existing Local Inventory Detected")
        title.setObjectName("loginTitle")
        desc = QLabel(
            f"Guest Mode already contains local records ({self.guest_summary.get('medicines', 0)} medicines, "
            f"{self.guest_summary.get('batches', 0)} batches, {self.guest_summary.get('customers', 0)} customers, "
            f"{self.guest_summary.get('sales', 0)} sales).\n\n"
            f"How would you like to initialize workspace for {account_email or 'your account'}?"
        )
        desc.setObjectName("loginSubtitle")
        desc.setWordWrap(True)
        layout.addWidget(eyebrow)
        layout.addWidget(title)
        layout.addWidget(desc)

        self.migrate_btn = QPushButton("A. Synchronize Existing Inventory")
        self.migrate_btn.setObjectName("loginPrimaryButton")
        self.migrate_btn.setCursor(Qt.PointingHandCursor)
        self.migrate_btn.clicked.connect(self._choose_migrate)

        self.fresh_btn = QPushButton("B. Start Fresh (Keep Guest Separate)")
        self.fresh_btn.setObjectName("loginGoogleButton")
        self.fresh_btn.setCursor(Qt.PointingHandCursor)
        self.fresh_btn.clicked.connect(self._choose_fresh)

        hint = QLabel(
            "Option A checks existing cloud records, avoids blind overwrites, and keeps Guest data backed up. "
            "Option B leaves Guest Mode untouched and opens your isolated cloud account workspace."
        )
        hint.setObjectName("loginSubtitle")
        hint.setWordWrap(True)

        layout.addWidget(self.migrate_btn)
        layout.addWidget(self.fresh_btn)
        layout.addWidget(hint)
        root.addWidget(card)

        self.setStyleSheet("""
        QDialog#loginDialog { background-color: #090E1A; color: #EDF2FA; }
        QFrame#loginCard { background-color: #131C2E; border: 1px solid #253349; border-radius: 16px; }
        QLabel#loginEyebrow { color: #39FF14; font-size: 10px; font-weight: 700; letter-spacing: 1.2px; }
        QLabel#loginTitle { color: #F4F7FC; font-size: 18px; font-weight: 700; }
        QLabel#loginSubtitle { color: #9BA9BE; font-size: 12px; }
        QPushButton#loginPrimaryButton {
            background-color: #39FF14; color: #061A04; border: none; border-radius: 10px; padding: 11px; font-weight: 700;
        }
        QPushButton#loginPrimaryButton:hover { background-color: #6BFF4D; }
        QPushButton#loginGoogleButton {
            background-color: #162136; color: #EDF2FA; border: 1px solid #2A3A54; border-radius: 10px; padding: 11px; font-weight: 600;
        }
        QPushButton#loginGoogleButton:hover { border-color: #36C6A7; }
        """)

    def _choose_migrate(self):
        plan_text = (
            f"Medicines: {self.guest_summary.get('medicines', 0)}, "
            f"Batches: {self.guest_summary.get('batches', 0)}, "
            f"Customers: {self.guest_summary.get('customers', 0)}, "
            f"Sales: {self.guest_summary.get('sales', 0)}."
        )
        if self.plan_provider is not None:
            try:
                plan = self.plan_provider()
                self.migration_plan = plan
                dup_cnt = int(plan.get("duplicate_medicines", 0) or 0)
                plan_text = (
                    f"Cloud already holds {plan.get('cloud_medicines', 0)} medicines.\n"
                    f"Local guest medicines: {plan.get('guest_medicines', 0)} "
                    f"(batches: {plan.get('guest_batches', 0)}, sales: {plan.get('guest_sales', 0)})\n"
                    f"Duplicate medicines detected (will preserve existing cloud inventory): {dup_cnt}"
                )
            except Exception:
                pass
        confirm = QMessageBox.question(
            self,
            "Confirm Guest Inventory Migration",
            f"Synchronization Summary:\n{plan_text}\n\n"
            "Proceed with verified upload and workspace creation? Your Guest database backup will be preserved.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if confirm != QMessageBox.Yes:
            return
        self.choice = self.CHOICE_MIGRATE
        self.accept()

    def _choose_fresh(self):
        self.choice = self.CHOICE_FRESH
        self.accept()


class AccountSwitcherDialog(QDialog):
    """Instagram/WhatsApp-style switcher for up to 5 accounts + permanent Guest Mode."""

    def __init__(self, accounts, current_session=None, active_uid=None, parent=None):
        super().__init__(parent)
        self.accounts = list(accounts or [])
        self.current_uid = active_uid or getattr(current_session, "uid", None) or GUEST_UID
        self.selected_action = None

        self.setObjectName("accountSwitcherDialog")
        self.setWindowTitle("MediStock — Select Workspace")
        self.setWindowIcon(QIcon(str(APP_ICON_PATH)))
        self.setModal(True)
        self.setFixedWidth(470)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)

        card = InteractiveCard(corner_radius=16)
        card.setObjectName("switcherCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        eyebrow = QLabel("MEDISTOCK WORKSPACES")
        eyebrow.setObjectName("switcherEyebrow")
        title = QLabel("Select Workspace")
        title.setObjectName("switcherTitle")

        auth_profiles = []
        for item in self.accounts:
            uid = item["uid"] if isinstance(item, dict) else item.uid
            if uid == GUEST_UID:
                continue
            auth_profiles.append(item)

        subtitle = QLabel(
            f"{len(auth_profiles)}/{MAX_AUTHENTICATED_ACCOUNTS} authenticated accounts saved on this device · "
            "Guest Mode always available."
        )
        subtitle.setObjectName("switcherSub")
        subtitle.setWordWrap(True)
        layout.addWidget(eyebrow)
        layout.addWidget(title)
        layout.addWidget(subtitle)

        if auth_profiles:
            for acc in auth_profiles:
                if isinstance(acc, dict):
                    uid = acc["uid"]
                    display_name = acc.get("display_name") or acc.get("email") or uid
                    email = acc.get("email") or ""
                    provider = acc.get("provider", "password")
                    auth_status = acc.get("auth_status", "signed_in")
                    pending = int(acc.get("pending_events", 0) or 0)
                else:
                    uid = acc.uid
                    display_name = getattr(acc, "display_name", "") or acc.email or uid
                    email = acc.email or ""
                    provider = acc.provider
                    auth_status = "signed_in"
                    pending = 0

                is_active = uid == self.current_uid
                provider_label = "Google" if provider == "google.com" else "Email"
                status_tag = "Active" if is_active else ("Expired" if auth_status == "expired" else provider_label)
                sync_note = f" · {pending} pending sync" if pending > 0 else ""

                row = QHBoxLayout()
                row.setSpacing(6)
                btn = QPushButton(f"{display_name}\n{email}  ·  {status_tag}{sync_note}")
                btn.setObjectName("accountOptionButton")
                btn.setProperty("active", is_active)
                btn.setCursor(Qt.PointingHandCursor)
                btn.clicked.connect(lambda _=False, u=uid: self._choose("switch", u))

                remove_btn = QPushButton("Remove")
                remove_btn.setObjectName("switcherLogoutButton")
                remove_btn.setToolTip("Remove this account and create local backup (cloud data remains intact)")
                remove_btn.setCursor(Qt.PointingHandCursor)
                remove_btn.clicked.connect(lambda _=False, u=uid: self._choose("remove", u))

                row.addWidget(btn, 1)
                row.addWidget(remove_btn)
                layout.addLayout(row)
        else:
            empty = QLabel("No authenticated accounts saved yet. Add an account to enable cloud sync.")
            empty.setObjectName("switcherSub")
            layout.addWidget(empty)

        add_btn = QPushButton("＋  Add Account")
        add_btn.setObjectName("switcherAddButton")
        add_btn.setCursor(Qt.PointingHandCursor)
        add_btn.clicked.connect(lambda: self._choose("add", None))
        layout.addWidget(add_btn)

        guest_active = self.current_uid == GUEST_UID
        guest_btn = QPushButton(
            f"Guest Mode — Local Workspace  {'✓ Active' if guest_active else '(Always Available Offline)'}"
        )
        guest_btn.setObjectName("accountOptionButton")
        guest_btn.setProperty("active", guest_active)
        guest_btn.setCursor(Qt.PointingHandCursor)
        guest_btn.clicked.connect(lambda: self._choose("switch", GUEST_UID))
        layout.addWidget(guest_btn)

        footer = QHBoxLayout()
        if self.current_uid and self.current_uid != GUEST_UID:
            logout_btn = QPushButton("⏻  Sign Out Current")
            logout_btn.setObjectName("switcherLogoutButton")
            logout_btn.setCursor(Qt.PointingHandCursor)
            logout_btn.clicked.connect(lambda: self._choose("logout", self.current_uid))
            footer.addWidget(logout_btn)
        footer.addStretch()
        cancel_btn = QPushButton("Close")
        cancel_btn.setObjectName("switcherCancelButton")
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)
        layout.addLayout(footer)

        root.addWidget(card)
        self.setStyleSheet("""
        QDialog#accountSwitcherDialog { background-color: #090E1A; color: #EDF2FA; }
        QFrame#switcherCard { background-color: #131C2E; border: 1px solid #253349; border-radius: 16px; }
        QLabel#switcherEyebrow { color: #39FF14; font-size: 10px; font-weight: 700; letter-spacing: 1.2px; }
        QLabel#switcherTitle { color: #F4F7FC; font-size: 17px; font-weight: 700; }
        QLabel#switcherSub { color: #9BA9BE; font-size: 12px; }
        QPushButton#accountOptionButton {
            background-color: #162136; color: #EDF2FA; border: 1px solid #2A3A54;
            border-radius: 10px; padding: 10px 12px; text-align: left; font-weight: 600;
        }
        QPushButton#accountOptionButton:hover { border-color: #39FF14; background-color: #1B2942; }
        QPushButton#accountOptionButton[active="true"] {
            background-color: rgba(57, 255, 20, 28); color: #39FF14; border: 1px solid rgba(57, 255, 20, 150);
        }
        QPushButton#switcherAddButton {
            background-color: #39FF14; color: #061A04; border: none;
            border-radius: 10px; padding: 10px 14px; font-weight: 700;
        }
        QPushButton#switcherAddButton:hover { background-color: #6BFF4D; }
        QPushButton#switcherLogoutButton {
            background-color: #2B202C; color: #FCA5A5; border: 1px solid #633845;
            border-radius: 9px; padding: 7px 12px; font-weight: 600;
        }
        QPushButton#switcherCancelButton {
            background-color: transparent; color: #9BA9BE; border: 1px solid #2A3A54;
            border-radius: 9px; padding: 7px 14px; font-weight: 600;
        }
        """)

    def _choose(self, action, uid):
        self.selected_action = (action, uid)
        self.accept()


LoginWindow = LoginDialog
