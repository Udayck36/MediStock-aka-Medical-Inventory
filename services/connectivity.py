"""Lightweight internet connectivity detection for MediStock cloud sync."""

import socket
import threading


DEFAULT_ENDPOINTS = (
    ("firestore.googleapis.com", 443),
    ("identitytoolkit.googleapis.com", 443),
    ("1.1.1.1", 53),
)


def check_internet_connection(timeout=2.0, endpoints=None):
    """
    Return True if internet connectivity to Firebase/network endpoints is reachable.

    Uses a fast TCP socket connect with short timeout to avoid hanging UI or shutdown.
    """
    targets = endpoints or DEFAULT_ENDPOINTS
    for host, port in targets:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            continue
    return False


class ConnectivityMonitor:
    """Thread-safe connectivity state tracker with injectable probe function."""

    def __init__(self, probe_fn=None, timeout=2.0):
        self._probe_fn = probe_fn or (lambda: check_internet_connection(timeout=timeout))
        self._lock = threading.RLock()
        self._is_connected = False
        self._checked_once = False
        self._check_in_progress = False

    def is_connected(self):
        with self._lock:
            return self._is_connected

    def has_checked(self):
        with self._lock:
            return self._checked_once

    def set_connected_state(self, connected):
        """Manually update state (used by tests or after a confirmed network success/failure)."""
        with self._lock:
            prev = self._is_connected
            was_checked = self._checked_once
            self._is_connected = bool(connected)
            self._checked_once = True
            return (not was_checked) or (prev != self._is_connected), self._is_connected

    def check_now(self):
        """Run the connectivity probe synchronously and return (changed, is_connected)."""
        try:
            reachable = bool(self._probe_fn())
        except Exception:
            reachable = False
        return self.set_connected_state(reachable)

    def check_async(self, on_result=None):
        """Run connectivity probe on a daemon thread without blocking the caller."""
        with self._lock:
            if self._check_in_progress:
                return False
            self._check_in_progress = True

        def _worker():
            try:
                changed, connected = self.check_now()
            finally:
                with self._lock:
                    self._check_in_progress = False
            if callable(on_result):
                try:
                    on_result(changed, connected)
                except Exception:
                    pass

        thread = threading.Thread(target=_worker, name="medistock-connectivity", daemon=True)
        thread.start()
        return True
