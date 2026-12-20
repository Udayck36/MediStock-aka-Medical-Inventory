"""In-memory Firebase authentication session management."""

from dataclasses import dataclass
from threading import RLock
from time import time


@dataclass(frozen=True, repr=False)
class AuthSession:
    uid: str
    email: str
    id_token: str
    refresh_token: str
    expires_at: float
    provider: str
    display_name: str = ""
    photo_url: str = ""

    @classmethod
    def from_firebase_response(cls, response, provider):
        uid = response.get("localId") or response.get("user_id")
        id_token = response.get("idToken") or response.get("id_token")
        refresh_token = response.get("refreshToken") or response.get("refresh_token")
        if not uid or not id_token or not refresh_token:
            raise ValueError("Firebase returned an incomplete authentication session.")
        try:
            expires_in = int(response.get("expiresIn") or response.get("expires_in"))
        except (TypeError, ValueError) as error:
            raise ValueError("Firebase returned an invalid token expiry.") from error
        display_name = str(
            response.get("displayName")
            or response.get("display_name")
            or ""
        ).strip()
        photo_url = str(
            response.get("photoUrl")
            or response.get("photo_url")
            or ""
        ).strip()
        return cls(
            uid=str(uid),
            email=str(response.get("email") or ""),
            id_token=str(id_token),
            refresh_token=str(refresh_token),
            expires_at=time() + expires_in,
            provider=provider,
            display_name=display_name,
            photo_url=photo_url,
        )

    @property
    def is_expired(self):
        return time() >= self.expires_at

    def __repr__(self):
        return (
            f"AuthSession(uid={self.uid!r}, email={self.email!r}, "
            f"provider={self.provider!r}, expires_at={self.expires_at!r}, "
            "tokens=<redacted>)"
        )


class SessionManager:
    """Keep the current user's Firebase tokens out of SQLite and logs."""

    def __init__(self):
        self._session = None
        self._saved_accounts = {}
        self._lock = RLock()

    def get_session(self):
        with self._lock:
            return self._session

    def set_session(self, firebase_response, provider):
        session = AuthSession.from_firebase_response(firebase_response, provider)
        with self._lock:
            self._session = session
            self._saved_accounts[session.uid] = session
        return session

    def set_restored_session(self, session):
        """Restore a pre-constructed AuthSession without resetting expires_at."""
        with self._lock:
            self._session = session
            self._saved_accounts[session.uid] = session
        return session

    def cache_session(self, session):
        """Cache a restored session without making it active."""
        with self._lock:
            self._saved_accounts[session.uid] = session
        return session

    def get_saved_accounts(self):
        with self._lock:
            return list(self._saved_accounts.values())

    def get_account_session(self, uid):
        with self._lock:
            return self._saved_accounts.get(str(uid))

    def switch_account(self, uid):
        with self._lock:
            account = self._saved_accounts.get(str(uid))
            if account is None:
                raise KeyError("Saved account session not found.")
            self._session = account
            return account

    def remove_account(self, uid):
        with self._lock:
            self._saved_accounts.pop(str(uid), None)
            if self._session is not None and self._session.uid == str(uid):
                self._session = None

    def clear_session(self, remove_saved=False):
        with self._lock:
            if remove_saved and self._session is not None:
                self._saved_accounts.pop(self._session.uid, None)
            self._session = None

    def is_authenticated(self):
        return self.get_session() is not None


session_manager = SessionManager()


def get_session():
    return session_manager.get_session()


def set_session(firebase_response, provider):
    return session_manager.set_session(firebase_response, provider)


def clear_session():
    session_manager.clear_session()
