"""Enforce authentication and distinguish operational offline/online/sync states."""

from config.constants import GUEST_UID, MODE_OFFLINE, MODE_ONLINE
from config.settings import load_settings, save_settings
from firebase.session_manager import session_manager


STATUS_GUEST = "Guest Mode"
STATUS_AUTH_ONLINE = "Authenticated Online"
STATUS_AUTH_OFFLINE = "Authenticated Offline"
STATUS_SYNC_PENDING = "Synchronization Pending"
STATUS_SYNC_FAILED = "Synchronization Failed"
STATUS_AUTH_EXPIRED = "Authentication Expired"


class AuthenticationRequiredError(RuntimeError):
    pass


class ModeManager:
    def __init__(self, settings_loader=load_settings, session_store=None):
        self._settings_loader = settings_loader
        self._session_store = session_store or session_manager

    def get_mode(self):
        mode = self._settings_loader().get("mode", MODE_OFFLINE)
        if mode not in (MODE_OFFLINE, MODE_ONLINE):
            raise ValueError(f"Unsupported application mode: {mode}")
        if mode == MODE_ONLINE and not self._session_store.is_authenticated():
            raise AuthenticationRequiredError(
                "Sign in before using MediStock in online mode."
            )
        return mode

    def set_mode(self, mode):
        if mode not in (MODE_OFFLINE, MODE_ONLINE):
            raise ValueError(f"Unsupported application mode: {mode}")
        if mode == MODE_ONLINE and not self._session_store.is_authenticated():
            raise AuthenticationRequiredError(
                "Sign in before switching MediStock to online mode."
            )
        settings = self._settings_loader()
        settings["mode"] = mode
        if not save_settings(settings):
            raise OSError("Application mode could not be saved.")
        return mode

    def is_online(self):
        return self.get_mode() == MODE_ONLINE

    @staticmethod
    def get_operational_status(
        workspace_uid=GUEST_UID,
        is_authenticated=False,
        session_expired=False,
        online_enabled=False,
        pending_count=0,
        sync_failed=False,
    ):
        """Return clear human-readable status distinct from internet connectivity."""
        if not workspace_uid or workspace_uid == GUEST_UID:
            return STATUS_GUEST
        if session_expired or not is_authenticated:
            return STATUS_AUTH_EXPIRED
        if sync_failed:
            return STATUS_SYNC_FAILED
        if not online_enabled:
            return STATUS_AUTH_OFFLINE
        if pending_count > 0:
            return STATUS_SYNC_PENDING
        return STATUS_AUTH_ONLINE


mode_manager = ModeManager()
