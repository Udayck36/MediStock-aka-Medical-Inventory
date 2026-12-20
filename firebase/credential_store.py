"""OS-backed credential persistence using Windows Credential Manager (advapi32)."""

import ctypes
import json
import sys
from ctypes import POINTER, Structure, byref, cast, c_char_p, c_uint32, c_void_p, c_wchar_p
from ctypes.wintypes import DWORD, FILETIME, LPWSTR


_CRED_TYPE_GENERIC = 1
_CRED_PERSIST_LOCAL_MACHINE = 2


class _CREDENTIALW(Structure):
    _fields_ = [
        ("Flags", DWORD),
        ("Type", DWORD),
        ("TargetName", LPWSTR),
        ("Comment", LPWSTR),
        ("LastWritten", FILETIME),
        ("CredentialBlobSize", DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", DWORD),
        ("AttributeCount", DWORD),
        ("Attributes", c_void_p),
        ("TargetAlias", LPWSTR),
        ("UserName", LPWSTR),
    ]


class WindowsCredentialBackend:
    """Store and retrieve UTF-8 secrets via Windows Credential Manager."""

    def __init__(self):
        self._advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        self._advapi32.CredWriteW.argtypes = [POINTER(_CREDENTIALW), DWORD]
        self._advapi32.CredWriteW.restype = ctypes.c_bool
        self._advapi32.CredReadW.argtypes = [LPWSTR, DWORD, DWORD, POINTER(POINTER(_CREDENTIALW))]
        self._advapi32.CredReadW.restype = ctypes.c_bool
        self._advapi32.CredDeleteW.argtypes = [LPWSTR, DWORD, DWORD]
        self._advapi32.CredDeleteW.restype = ctypes.c_bool
        self._advapi32.CredFree.argtypes = [c_void_p]
        self._advapi32.CredFree.restype = None

    def write_secret(self, target_name, username, secret_text):
        blob_bytes = secret_text.encode("utf-8")
        if len(blob_bytes) > 2500:
            raise ValueError("Credential blob exceeds Windows Credential Manager limit.")
        buf = (ctypes.c_ubyte * len(blob_bytes)).from_buffer_copy(blob_bytes)
        cred = _CREDENTIALW()
        cred.Flags = 0
        cred.Type = _CRED_TYPE_GENERIC
        cred.TargetName = target_name
        cred.Comment = "MediStock Secure Session"
        cred.CredentialBlobSize = len(blob_bytes)
        cred.CredentialBlob = buf
        cred.Persist = _CRED_PERSIST_LOCAL_MACHINE
        cred.AttributeCount = 0
        cred.Attributes = None
        cred.TargetAlias = None
        cred.UserName = username or "medistock"
        ok = self._advapi32.CredWriteW(byref(cred), 0)
        if not ok:
            raise OSError(f"CredWriteW failed with error {ctypes.get_last_error()}")

    def read_secret(self, target_name):
        p_cred = POINTER(_CREDENTIALW)()
        ok = self._advapi32.CredReadW(target_name, _CRED_TYPE_GENERIC, 0, byref(p_cred))
        if not ok:
            return None
        try:
            cred = p_cred.contents
            size = int(cred.CredentialBlobSize)
            if size <= 0 or not cred.CredentialBlob:
                return None
            raw = bytes(cred.CredentialBlob[:size])
            return raw.decode("utf-8")
        finally:
            self._advapi32.CredFree(p_cred)

    def delete_secret(self, target_name):
        self._advapi32.CredDeleteW(target_name, _CRED_TYPE_GENERIC, 0)


class InMemoryCredentialBackend:
    """In-memory backend for isolated automated tests."""

    def __init__(self):
        self._store = {}

    def write_secret(self, target_name, username, secret_text):
        self._store[target_name] = (username, secret_text)

    def read_secret(self, target_name):
        entry = self._store.get(target_name)
        return entry[1] if entry else None

    def delete_secret(self, target_name):
        self._store.pop(target_name, None)


class CredentialStore:
    """Securely persists Firebase refresh sessions & installation secrets outside SQLite/JSON."""

    PREFIX = "MediStock/firebase"
    TOKEN_PREFIX = "MediStock/firebase_id"
    MOBILE_TARGET = "MediStock/mobile_bridge_token"
    SMTP_PREFIX = "MediStock/gmail_smtp"

    def __init__(self, backend=None):
        if backend is not None:
            self._backend = backend
        elif sys.platform == "win32":
            self._backend = WindowsCredentialBackend()
        else:
            self._backend = InMemoryCredentialBackend()

    def save_session(self, session):
        """Persist a session's refresh token & metadata (never plaintext passwords)."""
        core_payload = json.dumps({
            "uid": session.uid,
            "email": session.email,
            "display_name": getattr(session, "display_name", "") or "",
            "photo_url": getattr(session, "photo_url", "") or "",
            "refresh_token": session.refresh_token,
            "expires_at": float(session.expires_at),
            "provider": session.provider,
        })
        self._backend.write_secret(
            f"{self.PREFIX}/{session.uid}",
            session.email or session.uid,
            core_payload,
        )
        # Store short-lived id_token separately to stay well below Windows' 2560-byte blob limit
        if session.id_token and len(session.id_token.encode("utf-8")) <= 2400:
            self._backend.write_secret(
                f"{self.TOKEN_PREFIX}/{session.uid}",
                session.email or session.uid,
                session.id_token,
            )

    def load_session_data(self, uid):
        """Load persisted session dictionary for a Firebase UID, or None."""
        raw = self._backend.read_secret(f"{self.PREFIX}/{uid}")
        if not raw:
            return None
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return None
        id_token = self._backend.read_secret(f"{self.TOKEN_PREFIX}/{uid}") or ""
        data["id_token"] = id_token
        return data

    def delete_session(self, uid):
        """Securely delete persisted credentials for a Firebase UID."""
        self._backend.delete_secret(f"{self.PREFIX}/{uid}")
        self._backend.delete_secret(f"{self.TOKEN_PREFIX}/{uid}")

    def get_or_create_mobile_token(self):
        """Return the per-installation cryptographically random mobile bridge token."""
        import secrets

        existing = self._backend.read_secret(self.MOBILE_TARGET)
        if existing:
            return existing
        token = secrets.token_urlsafe(32)
        self._backend.write_secret(self.MOBILE_TARGET, "medistock-mobile", token)
        return token

    def rotate_mobile_token(self):
        """Generate and persist a new mobile bridge token."""
        import secrets

        token = secrets.token_urlsafe(32)
        self._backend.write_secret(self.MOBILE_TARGET, "medistock-mobile", token)
        return token

    @staticmethod
    def _smtp_target(uid):
        safe = str(uid or "").strip()
        if not safe or safe.lower() == "guest":
            raise ValueError("Gmail SMTP credentials cannot be stored for Guest Mode.")
        return f"{CredentialStore.SMTP_PREFIX}/{safe}"

    def save_smtp_password(self, uid, username, app_password):
        """Store a user's Gmail App Password securely in OS credential storage."""
        secret = str(app_password or "").replace(" ", "").strip()
        if not secret:
            raise ValueError("Gmail App Password cannot be empty.")
        self._backend.write_secret(
            self._smtp_target(uid),
            str(username or uid).strip(),
            secret,
        )

    def load_smtp_password(self, uid):
        """Load a user's Gmail App Password from OS credential storage, or ''."""
        safe = str(uid or "").strip()
        if not safe or safe.lower() == "guest":
            return ""
        return self._backend.read_secret(f"{self.SMTP_PREFIX}/{safe}") or ""

    def has_smtp_password(self, uid):
        """Return True if a Gmail App Password is stored for the given user UID."""
        return bool(self.load_smtp_password(uid))

    def delete_smtp_password(self, uid):
        """Delete stored Gmail App Password for the given user UID."""
        safe = str(uid or "").strip()
        if not safe or safe.lower() == "guest":
            return
        self._backend.delete_secret(f"{self.SMTP_PREFIX}/{safe}")


credential_store = CredentialStore()
