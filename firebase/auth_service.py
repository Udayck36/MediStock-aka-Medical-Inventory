
# ==========================================
# MediStock - Firebase Authentication Service
# ==========================================

import requests

from firebase.firebase_config import (
    FIREBASE_API_KEY,
    FIREBASE_AUTH_URL,
    is_firebase_configured
)

from firebase.session_manager import (
    set_session,
    update_tokens,
    get_refresh_token,
    get_current_user,
    is_logged_in,
    is_token_expired,
    clear_session
)


class FirebaseAuthService:
    """Handle Firebase Authentication through REST API."""

    TIMEOUT = 15

    def _validate_configuration(self):
        """Ensure Firebase configuration is available."""

        if not is_firebase_configured():
            raise RuntimeError(
                "Firebase is not configured. "
                "Check FIREBASE_API_KEY and FIREBASE_PROJECT_ID."
            )

    @staticmethod
    def _validate_credentials(email, password):
        """Validate email and password inputs."""

        if not isinstance(email, str) or not email.strip():
            raise ValueError("A valid email address is required.")

        if not isinstance(password, str) or len(password) < 6:
            raise ValueError(
                "Password must contain at least 6 characters."
            )

        return email.strip()

    @staticmethod
    def _handle_response(response):
        """Process Firebase API responses and errors."""

        try:
            data = response.json()
        except ValueError:
            raise RuntimeError(
                "Firebase returned an invalid response."
            )

        if not response.ok:
            error_message = (
                data.get("error", {}).get("message", "UNKNOWN_ERROR")
                if isinstance(data, dict)
                else "UNKNOWN_ERROR"
            )

            error_messages = {
                "EMAIL_EXISTS": "This email is already registered.",
                "EMAIL_NOT_FOUND": "No account exists with this email.",
                "INVALID_PASSWORD": "Incorrect password.",
                "INVALID_LOGIN_CREDENTIALS": "Invalid email or password.",
                "USER_DISABLED": "This account has been disabled.",
                "WEAK_PASSWORD": "Password is too weak.",
                "INVALID_EMAIL": "Invalid email address.",
                "TOO_MANY_ATTEMPTS_TRY_LATER": (
                    "Too many attempts. Please try again later."
                ),
                "INVALID_REFRESH_TOKEN": "Refresh token is invalid.",
                "TOKEN_EXPIRED": "Refresh token has expired."
            }

            message = error_messages.get(
                error_message,
                f"Firebase authentication failed: {error_message}"
            )

            raise RuntimeError(message)

        return data

    def _send_request(self, url, payload, use_form_data=False):
        """Send an HTTP request to Firebase."""

        try:
            if use_form_data:
                response = requests.post(
                    url,
                    data=payload,
                    timeout=self.TIMEOUT
                )
            else:
                response = requests.post(
                    url,
                    json=payload,
                    timeout=self.TIMEOUT
                )

        except requests.RequestException as error:
            raise ConnectionError(
                "Could not connect to Firebase. "
                "Check your internet connection."
            ) from error

        return self._handle_response(response)

    def register_user(self, email, password):
        """Register a new Firebase user."""

        self._validate_configuration()

        email = self._validate_credentials(email, password)

        url = (
            f"{FIREBASE_AUTH_URL}/accounts:signUp"
            f"?key={FIREBASE_API_KEY}"
        )

        payload = {
            "email": email,
            "password": password,
            "returnSecureToken": True
        }

        data = self._send_request(url, payload)

        set_session(
            user_id=data["localId"],
            email=data["email"],
            id_token=data["idToken"],
            refresh_token=data["refreshToken"],
            expires_in=data["expiresIn"]
        )

        return get_current_user()

    def login(self, email, password):
        """Authenticate an existing Firebase user."""

        self._validate_configuration()

        email = self._validate_credentials(email, password)

        url = (
            f"{FIREBASE_AUTH_URL}/accounts:signInWithPassword"
            f"?key={FIREBASE_API_KEY}"
        )

        payload = {
            "email": email,
            "password": password,
            "returnSecureToken": True
        }

        data = self._send_request(url, payload)

        set_session(
            user_id=data["localId"],
            email=data["email"],
            id_token=data["idToken"],
            refresh_token=data["refreshToken"],
            expires_in=data["expiresIn"]
        )

        return get_current_user()

    def refresh_session(self):
        """Refresh an expired Firebase ID token."""

        self._validate_configuration()

        refresh_token = get_refresh_token()

        if not refresh_token:
            raise RuntimeError(
                "No refresh token available. Please log in again."
            )

        url = (
            "https://securetoken.googleapis.com/v1/token"
            f"?key={FIREBASE_API_KEY}"
        )

        payload = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token
        }

        data = self._send_request(
            url,
            payload,
            use_form_data=True
        )

        update_tokens(
            id_token=data["id_token"],
            refresh_token=data["refresh_token"],
            expires_in=data["expires_in"]
        )

        return True

    def is_authenticated(self):
        """Check whether the current ID token is valid locally."""

        return is_logged_in() and not is_token_expired()

    def get_current_user(self):
        """Return the current authenticated user's basic details."""

        return get_current_user()

    def logout(self):
        """Clear the current local authentication session."""

        clear_session()
        return True
