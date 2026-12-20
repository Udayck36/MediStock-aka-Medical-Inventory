
# ==========================================
# MediStock - Google Authentication Service
# ==========================================

from urllib.parse import urlencode

import requests
from google_auth_oauthlib.flow import InstalledAppFlow

from firebase.firebase_config import (
    FIREBASE_API_KEY,
    FIREBASE_AUTH_URL,
    GOOGLE_CLIENT_ID,
    GOOGLE_CLIENT_SECRET,
    is_firebase_configured
)

from firebase.session_manager import (
    set_session,
    get_current_user
)


class GoogleAuthService:
    """Handle Google Sign-In through Firebase Authentication."""

    TIMEOUT = 20
    SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile"
]
    
    def _validate_configuration(self):
        """Validate Firebase and Google configuration."""

        if not is_firebase_configured():
            raise RuntimeError(
                "Firebase configuration is missing."
            )

        if not GOOGLE_CLIENT_ID:
            raise RuntimeError(
                "GOOGLE_CLIENT_ID is missing from .env."
            )

        if not GOOGLE_CLIENT_SECRET:
            raise RuntimeError(
                "GOOGLE_CLIENT_SECRET is missing from .env."
            )

    def _get_google_credentials(self):
        """Authenticate the user through Google's desktop OAuth flow."""

        client_config = {
            "installed": {
                "client_id": GOOGLE_CLIENT_ID,
                "client_secret": GOOGLE_CLIENT_SECRET,
                "auth_uri": (
                    "https://accounts.google.com/o/oauth2/auth"
                ),
                "token_uri": (
                    "https://oauth2.googleapis.com/token"
                ),
                "redirect_uris": [
                    "http://localhost"
                ]
            }
        }

        try:
            flow = InstalledAppFlow.from_client_config(
                client_config,
                scopes=self.SCOPES,
                autogenerate_code_verifier=True
            )

            credentials = flow.run_local_server(
                host="localhost",
                port=0,
                open_browser=True,
                success_message=(
                    "Google authentication completed. "
                    "You may close this browser window."
                )
            )

            if not credentials.id_token:
                raise RuntimeError(
                    "Google did not return an ID token."
                )

            return credentials

        except Exception as error:
            details = str(error).strip() or repr(error)

            cause = error.__cause__

            if cause:
                cause_details = (
                    f" | Cause: {type(cause).__name__}: "
                    f"{str(cause) or repr(cause)}"
                )
            else:
                cause_details = ""

            raise RuntimeError(
                f"Google OAuth failed "
                f"({type(error).__name__}): "
                f"{details}{cause_details}"
            ) from error

    def _exchange_token_with_firebase(self, google_id_token):
        """Exchange Google's ID token for a Firebase session."""

        url = (
            f"{FIREBASE_AUTH_URL}/accounts:signInWithIdp"
            f"?key={FIREBASE_API_KEY}"
        )

        payload = {
            "postBody": urlencode({
                "id_token": google_id_token,
                "providerId": "google.com"
            }),
            "requestUri": "http://localhost",
            "returnSecureToken": True,
            "returnIdpCredential": True
        }

        try:
            response = requests.post(
                url,
                json=payload,
                timeout=self.TIMEOUT
            )

        except requests.Timeout as error:
            raise ConnectionError(
                "Firebase request timed out."
            ) from error

        except requests.RequestException as error:
            raise ConnectionError(
                "Could not connect to Firebase. "
                "Check your internet connection."
            ) from error

        try:
            data = response.json()

        except ValueError as error:
            raise RuntimeError(
                "Firebase returned an invalid response."
            ) from error

        if not response.ok:
            firebase_error = (
                data.get("error", {}).get(
                    "message",
                    "UNKNOWN_ERROR"
                )
                if isinstance(data, dict)
                else "UNKNOWN_ERROR"
            )

            error_messages = {
                "OPERATION_NOT_ALLOWED": (
                    "Google sign-in is disabled in Firebase."
                ),
                "INVALID_IDP_RESPONSE": (
                    "Google returned an invalid or expired credential."
                ),
                "EMAIL_EXISTS": (
                    "This email is already registered using another provider."
                ),
                "FEDERATED_USER_ID_ALREADY_LINKED": (
                    "This Google account is already linked to another user."
                ),
                "INVALID_API_KEY": (
                    "Firebase API key is invalid."
                )
            }

            message = error_messages.get(
                firebase_error,
                f"Firebase authentication failed: {firebase_error}"
            )

            raise RuntimeError(message)

        required_fields = [
            "localId",
            "email",
            "idToken",
            "refreshToken",
            "expiresIn"
        ]

        for field in required_fields:
            if field not in data:
                raise RuntimeError(
                    f"Firebase response is missing: {field}"
                )

        return data

    def sign_in(self):
        """Perform Google sign-in and create a Firebase session."""

        self._validate_configuration()

        # Step 1: Authenticate with Google.
        credentials = self._get_google_credentials()

        # Step 2: Exchange Google token with Firebase.
        firebase_data = self._exchange_token_with_firebase(
            credentials.id_token
        )

        # Step 3: Store Firebase session.
        set_session(
            user_id=firebase_data["localId"],
            email=firebase_data["email"],
            id_token=firebase_data["idToken"],
            refresh_token=firebase_data["refreshToken"],
            expires_in=firebase_data["expiresIn"]
        )

        # Step 4: Return authenticated user information.
        return get_current_user()
