
# ==========================================
# MediStock - Firebase Session Manager
# ==========================================

from datetime import datetime, timedelta, timezone


# Current authenticated session (stored in memory).
_current_session = None


def set_session(
    user_id,
    email,
    id_token,
    refresh_token,
    expires_in
):
    """Create or update the current Firebase session."""

    global _current_session

    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("A valid user ID is required.")

    if not isinstance(email, str) or not email.strip():
        raise ValueError("A valid email address is required.")

    if not isinstance(id_token, str) or not id_token.strip():
        raise ValueError("A valid ID token is required.")

    if not isinstance(refresh_token, str) or not refresh_token.strip():
        raise ValueError("A valid refresh token is required.")

    try:
        expiry_seconds = int(expires_in)
    except (TypeError, ValueError):
        raise ValueError("Token expiry must be a positive number.")

    if expiry_seconds <= 0:
        raise ValueError("Token expiry must be a positive number.")

    expires_at = (
        datetime.now(timezone.utc)
        + timedelta(seconds=expiry_seconds)
    )

    _current_session = {
        "user_id": user_id.strip(),
        "email": email.strip(),
        "id_token": id_token,
        "refresh_token": refresh_token,
        "expires_at": expires_at
    }

    return True


def get_session():
    """Return a copy of the current session, if available."""

    if _current_session is None:
        return None

    return _current_session.copy()


def is_logged_in():
    """Check whether a session exists."""
    return _current_session is not None


def is_token_expired():
    """Check whether the current ID token has expired."""

    if _current_session is None:
        return True

    return datetime.now(timezone.utc) >= _current_session["expires_at"]


def get_id_token():
    """Return the current ID token if it is still valid."""

    if _current_session is None or is_token_expired():
        return None

    return _current_session["id_token"]


def get_refresh_token():
    """Return the refresh token if a session exists."""

    if _current_session is None:
        return None

    return _current_session["refresh_token"]


def update_tokens(id_token, refresh_token, expires_in):
    """Update tokens after Firebase refreshes authentication."""

    if _current_session is None:
        raise RuntimeError("No active session to update.")

    if not isinstance(id_token, str) or not id_token.strip():
        raise ValueError("A valid ID token is required.")

    if not isinstance(refresh_token, str) or not refresh_token.strip():
        raise ValueError("A valid refresh token is required.")

    try:
        expiry_seconds = int(expires_in)
    except (TypeError, ValueError):
        raise ValueError("Token expiry must be a positive number.")

    if expiry_seconds <= 0:
        raise ValueError("Token expiry must be a positive number.")

    _current_session["id_token"] = id_token
    _current_session["refresh_token"] = refresh_token
    _current_session["expires_at"] = (
        datetime.now(timezone.utc)
        + timedelta(seconds=expiry_seconds)
    )

    return True


def clear_session():
    """Log out by clearing all in-memory session information."""

    global _current_session

    _current_session = None
    return True


def get_current_user():
    """Return basic user information without exposing tokens."""

    if _current_session is None:
        return None

    return {
        "user_id": _current_session["user_id"],
        "email": _current_session["email"]
    }
