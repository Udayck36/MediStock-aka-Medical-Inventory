<<<<<<< Updated upstream
"""Firebase Authentication REST API client for MediStock."""

import os
import re
import time
import webbrowser
from concurrent.futures import Future, ThreadPoolExecutor
from urllib.parse import urlencode

import requests
from google.auth.exceptions import GoogleAuthError
from google_auth_oauthlib.flow import WSGITimeoutError
from oauthlib.oauth2.rfc6749.errors import OAuth2Error

from config.settings import get_google_oauth_credentials
from firebase.firebase_config import (
    FIREBASE_API_KEY,
    FIREBASE_AUTH_BASE_URL,
    FIREBASE_TOKEN_BASE_URL,
)
from firebase.session_manager import session_manager


REQUEST_TIMEOUT = (5, 20)
AUTH_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="medistock-auth")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

_FIREBASE_ERRORS = {
    "EMAIL_EXISTS": "An account with this email address already exists.",
    "INVALID_EMAIL": "Enter a valid email address.",
    "WEAK_PASSWORD": "The password does not meet Firebase's password policy.",
    "INVALID_PASSWORD": "Email or password is incorrect.",
    "EMAIL_NOT_FOUND": "Email or password is incorrect.",
    "INVALID_LOGIN_CREDENTIALS": "Email or password is incorrect.",
    "USER_DISABLED": "This account has been disabled.",
    "TOO_MANY_ATTEMPTS_TRY_LATER": "Too many attempts. Please try again later.",
    "OPERATION_NOT_ALLOWED": "Email and password sign-in is disabled in Firebase.",
    "API_KEY_INVALID": "Firebase rejected the configured API key.",
    "INVALID_IDP_RESPONSE": "Google sign-in could not be verified by Firebase.",
}


class FirebaseAuthError(RuntimeError):
    """A safe, user-presentable authentication or connectivity error."""


class AuthenticationCancelled(FirebaseAuthError):
    """The user cancelled the Google OAuth flow."""


class FirebaseAuthService:
    def __init__(self, http_client=None, session_store=None, api_key=None):
        self._http = http_client or requests
        self._sessions = session_store or session_manager
        self._api_key = api_key if api_key is not None else FIREBASE_API_KEY

    def register(self, email, password, confirm_password=None):
        email = self._validate_email(email)
        self._validate_password(password)
        if confirm_password is not None and password != confirm_password:
            raise FirebaseAuthError("The password and confirmation do not match.")

        result = self._firebase_request(
            "accounts:signUp",
            {"email": email, "password": password, "returnSecureToken": True},
        )
        return self._sessions.set_session(result, "password")

    def login(self, email, password):
        email = self._validate_email(email)
        if not isinstance(password, str) or not password:
            raise FirebaseAuthError("Enter your password.")

        result = self._firebase_request(
            "accounts:signInWithPassword",
            {"email": email, "password": password, "returnSecureToken": True},
        )
        return self._sessions.set_session(result, "password")

    def sign_in_with_google(self, flow_factory=None):
        credentials = get_google_oauth_credentials()
        client_id = credentials["client_id"]
        client_secret = credentials["client_secret"]
        if not client_id or not client_secret:
            raise FirebaseAuthError(
                "Google sign-in is not configured. Set GOOGLE_CLIENT_ID and "
                "GOOGLE_CLIENT_SECRET in the local .env file."
            )

        if flow_factory is None:
            try:
                from google_auth_oauthlib.flow import InstalledAppFlow
            except ImportError as error:
                raise FirebaseAuthError(
                    "Google sign-in requires google-auth-oauthlib."
                ) from error
            flow_factory = InstalledAppFlow.from_client_config

        client_config = {
            "installed": {
                "client_id": client_id,
                "client_secret": client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": ["http://localhost"],
            }
        }
        os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")
        try:
            flow = flow_factory(
                client_config,
                scopes=[
                    "openid",
                    "https://www.googleapis.com/auth/userinfo.email",
                    "https://www.googleapis.com/auth/userinfo.profile",
                ],
                autogenerate_code_verifier=True,
            )
        except (TypeError, ValueError) as error:
            raise FirebaseAuthError(
                "Google sign-in could not be initialized. Check the OAuth "
                "Desktop client configuration."
            ) from error

        try:
            google_credentials = flow.run_local_server(
                host="localhost",
                port=0,
                open_browser=True,
                authorization_prompt_message=None,
                timeout_seconds=180,
                code_challenge_method="S256",
            )
        except (TimeoutError, WSGITimeoutError) as error:
            raise AuthenticationCancelled(
                "Google sign-in timed out or was cancelled."
            ) from error
        except OSError as error:
            raise FirebaseAuthError(
                "Google sign-in could not start its localhost redirect listener."
            ) from error
        except OAuth2Error as error:
            raise AuthenticationCancelled(
                "Google sign-in was cancelled or denied."
            ) from error
        except webbrowser.Error as error:
            raise FirebaseAuthError(
                "Could not open the default browser for Google sign-in."
            ) from error
        except GoogleAuthError as error:
            raise FirebaseAuthError(
                "Google authentication could not be completed."
            ) from error

        google_id_token = getattr(google_credentials, "id_token", None)
        if not google_id_token:
            raise FirebaseAuthError(
                "Google did not return an ID token. Check that the OAuth "
                "consent screen includes the email and profile scopes."
            )

        result = self._firebase_request(
            "accounts:signInWithIdp",
            {
                "postBody": urlencode({
                    "id_token": google_id_token,
                    "providerId": "google.com",
                }),
                "requestUri": "http://localhost",
                "returnIdpCredential": True,
                "returnSecureToken": True,
            },
        )
        return self._sessions.set_session(result, "google.com")

    def refresh_session(self, force=False):
        current = self._sessions.get_session()
        if current is None:
            raise FirebaseAuthError("Sign in before refreshing the session.")
        return self.refresh_session_for(current, force=force)

    def refresh_session_for(self, session, force=False):
        if session is None:
            raise FirebaseAuthError("Sign in before refreshing the session.")
        if not force and session.id_token and session.expires_at > time.time() + 60:
            return session

        result = self._firebase_request(
            "token",
            {
                "grant_type": "refresh_token",
                "refresh_token": session.refresh_token,
            },
            token_endpoint=True,
        )
        result.setdefault("email", session.email)
        result.setdefault("displayName", getattr(session, "display_name", ""))
        result.setdefault("photoUrl", getattr(session, "photo_url", ""))
        return self._sessions.set_session(result, session.provider)

    def send_password_reset(self, email):
        email = self._validate_email(email)
        self._firebase_request(
            "accounts:sendOobCode",
            {"requestType": "PASSWORD_RESET", "email": email},
        )
        return email

    def get_valid_session(self):
        return self.refresh_session()

    def logout(self, forget_account=False):
        self._sessions.clear_session(remove_saved=forget_account)

    def send_password_reset_async(self, email):
        return self._submit(self.send_password_reset, email)

    def register_async(self, *args, **kwargs):
        return self._submit(self.register, *args, **kwargs)

    def login_async(self, *args, **kwargs):
        return self._submit(self.login, *args, **kwargs)

    def sign_in_with_google_async(self):
        return self._submit(self.sign_in_with_google)

    def refresh_session_async(self, force=False):
        return self._submit(self.refresh_session, force=force)

    @staticmethod
    def _submit(operation, *args, **kwargs) -> Future:
        """Run blocking network/OAuth work outside the PyQt event thread."""
        return AUTH_EXECUTOR.submit(operation, *args, **kwargs)

    @staticmethod
    def _validate_email(email):
        if not isinstance(email, str):
            raise FirebaseAuthError("Enter a valid email address.")
        email = email.strip()
        if len(email) > 254 or not EMAIL_PATTERN.fullmatch(email):
            raise FirebaseAuthError("Enter a valid email address.")
        return email

    @staticmethod
    def _validate_password(password):
        if not isinstance(password, str) or len(password) < 6:
            raise FirebaseAuthError("Password must contain at least 6 characters.")
        if len(password) > 4096:
            raise FirebaseAuthError("Password is too long.")

    def _firebase_request(self, operation, payload, token_endpoint=False):
        if not self._api_key:
            raise FirebaseAuthError("Firebase authentication is not configured.")

        base_url = FIREBASE_TOKEN_BASE_URL if token_endpoint else FIREBASE_AUTH_BASE_URL
        url = f"{base_url}/{operation}"
        try:
            response = self._http.post(
                url,
                params={"key": self._api_key},
                data=payload if token_endpoint else None,
                json=None if token_endpoint else payload,
                timeout=REQUEST_TIMEOUT,
            )
        except requests.RequestException as error:
            raise FirebaseAuthError(
                "Could not reach Firebase Authentication. Check your internet "
                "connection and try again."
            ) from error

        try:
            result = response.json()
        except (ValueError, AttributeError) as error:
            raise FirebaseAuthError(
                "Firebase returned an unreadable authentication response."
            ) from error

        if not isinstance(result, dict):
            raise FirebaseAuthError(
                "Firebase returned an invalid authentication response."
            )
        if getattr(response, "status_code", 200) >= 400 or "error" in result:
            self._raise_firebase_error(result)
        return result

    @staticmethod
    def _raise_firebase_error(result):
        error = result.get("error", {})
        message = error.get("message", "") if isinstance(error, dict) else ""
        code = message.split(":", 1)[0].split()[0] if message else ""
        friendly_message = _FIREBASE_ERRORS.get(
            code, "Firebase could not complete authentication. Please try again."
        )
        raise FirebaseAuthError(friendly_message)


=======
"""Firebase Authentication REST API client for MediStock."""

import os
import re
import time
import webbrowser
from concurrent.futures import Future, ThreadPoolExecutor
from urllib.parse import urlencode

import requests
from google.auth.exceptions import GoogleAuthError
from google_auth_oauthlib.flow import WSGITimeoutError
from oauthlib.oauth2.rfc6749.errors import OAuth2Error

from config.settings import get_google_oauth_credentials
from firebase.firebase_config import (
    FIREBASE_API_KEY,
    FIREBASE_AUTH_BASE_URL,
    FIREBASE_TOKEN_BASE_URL,
)
from firebase.session_manager import session_manager


REQUEST_TIMEOUT = (5, 20)
AUTH_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="medistock-auth")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

_FIREBASE_ERRORS = {
    "EMAIL_EXISTS": "An account with this email address already exists.",
    "INVALID_EMAIL": "Enter a valid email address.",
    "WEAK_PASSWORD": "The password does not meet Firebase's password policy.",
    "INVALID_PASSWORD": "Email or password is incorrect.",
    "EMAIL_NOT_FOUND": "Email or password is incorrect.",
    "INVALID_LOGIN_CREDENTIALS": "Email or password is incorrect.",
    "USER_DISABLED": "This account has been disabled.",
    "TOO_MANY_ATTEMPTS_TRY_LATER": "Too many attempts. Please try again later.",
    "OPERATION_NOT_ALLOWED": "Email and password sign-in is disabled in Firebase.",
    "API_KEY_INVALID": "Firebase rejected the configured API key.",
    "INVALID_IDP_RESPONSE": "Google sign-in could not be verified by Firebase.",
}


class FirebaseAuthError(RuntimeError):
    """A safe, user-presentable authentication or connectivity error."""


class AuthenticationCancelled(FirebaseAuthError):
    """The user cancelled the Google OAuth flow."""


class FirebaseAuthService:
    def __init__(self, http_client=None, session_store=None, api_key=None):
        self._http = http_client or requests
        self._sessions = session_store or session_manager
        self._api_key = api_key if api_key is not None else FIREBASE_API_KEY

    def register(self, email, password, confirm_password=None):
        email = self._validate_email(email)
        self._validate_password(password)
        if confirm_password is not None and password != confirm_password:
            raise FirebaseAuthError("The password and confirmation do not match.")

        result = self._firebase_request(
            "accounts:signUp",
            {"email": email, "password": password, "returnSecureToken": True},
        )
        return self._sessions.set_session(result, "password")

    def login(self, email, password):
        email = self._validate_email(email)
        if not isinstance(password, str) or not password:
            raise FirebaseAuthError("Enter your password.")

        result = self._firebase_request(
            "accounts:signInWithPassword",
            {"email": email, "password": password, "returnSecureToken": True},
        )
        return self._sessions.set_session(result, "password")

    def sign_in_with_google(self, flow_factory=None):
        credentials = get_google_oauth_credentials()
        client_id = credentials["client_id"]
        client_secret = credentials["client_secret"]
        if not client_id or not client_secret:
            raise FirebaseAuthError(
                "Google sign-in is not configured. Set GOOGLE_CLIENT_ID and "
                "GOOGLE_CLIENT_SECRET in the local .env file."
            )

        if flow_factory is None:
            try:
                from google_auth_oauthlib.flow import InstalledAppFlow
            except ImportError as error:
                raise FirebaseAuthError(
                    "Google sign-in requires google-auth-oauthlib."
                ) from error
            flow_factory = InstalledAppFlow.from_client_config

        client_config = {
            "installed": {
                "client_id": client_id,
                "client_secret": client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": ["http://localhost"],
            }
        }
        os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")
        try:
            flow = flow_factory(
                client_config,
                scopes=[
                    "openid",
                    "https://www.googleapis.com/auth/userinfo.email",
                    "https://www.googleapis.com/auth/userinfo.profile",
                ],
                autogenerate_code_verifier=True,
            )
        except (TypeError, ValueError) as error:
            raise FirebaseAuthError(
                "Google sign-in could not be initialized. Check the OAuth "
                "Desktop client configuration."
            ) from error

        try:
            google_credentials = flow.run_local_server(
                host="localhost",
                port=0,
                open_browser=True,
                authorization_prompt_message=None,
                timeout_seconds=180,
                code_challenge_method="S256",
            )
        except (TimeoutError, WSGITimeoutError) as error:
            raise AuthenticationCancelled(
                "Google sign-in timed out or was cancelled."
            ) from error
        except OSError as error:
            raise FirebaseAuthError(
                "Google sign-in could not start its localhost redirect listener."
            ) from error
        except OAuth2Error as error:
            raise AuthenticationCancelled(
                "Google sign-in was cancelled or denied."
            ) from error
        except webbrowser.Error as error:
            raise FirebaseAuthError(
                "Could not open the default browser for Google sign-in."
            ) from error
        except GoogleAuthError as error:
            raise FirebaseAuthError(
                "Google authentication could not be completed."
            ) from error

        google_id_token = getattr(google_credentials, "id_token", None)
        if not google_id_token:
            raise FirebaseAuthError(
                "Google did not return an ID token. Check that the OAuth "
                "consent screen includes the email and profile scopes."
            )

        result = self._firebase_request(
            "accounts:signInWithIdp",
            {
                "postBody": urlencode({
                    "id_token": google_id_token,
                    "providerId": "google.com",
                }),
                "requestUri": "http://localhost",
                "returnIdpCredential": True,
                "returnSecureToken": True,
            },
        )
        return self._sessions.set_session(result, "google.com")

    def refresh_session(self, force=False):
        current = self._sessions.get_session()
        if current is None:
            raise FirebaseAuthError("Sign in before refreshing the session.")
        return self.refresh_session_for(current, force=force)

    def refresh_session_for(self, session, force=False):
        if session is None:
            raise FirebaseAuthError("Sign in before refreshing the session.")
        if not force and session.id_token and session.expires_at > time.time() + 60:
            return session

        result = self._firebase_request(
            "token",
            {
                "grant_type": "refresh_token",
                "refresh_token": session.refresh_token,
            },
            token_endpoint=True,
        )
        result.setdefault("email", session.email)
        result.setdefault("displayName", getattr(session, "display_name", ""))
        result.setdefault("photoUrl", getattr(session, "photo_url", ""))
        return self._sessions.set_session(result, session.provider)

    def send_password_reset(self, email):
        email = self._validate_email(email)
        self._firebase_request(
            "accounts:sendOobCode",
            {"requestType": "PASSWORD_RESET", "email": email},
        )
        return email

    def get_valid_session(self):
        return self.refresh_session()

    def logout(self, forget_account=False):
        self._sessions.clear_session(remove_saved=forget_account)

    def send_password_reset_async(self, email):
        return self._submit(self.send_password_reset, email)

    def register_async(self, *args, **kwargs):
        return self._submit(self.register, *args, **kwargs)

    def login_async(self, *args, **kwargs):
        return self._submit(self.login, *args, **kwargs)

    def sign_in_with_google_async(self):
        return self._submit(self.sign_in_with_google)

    def refresh_session_async(self, force=False):
        return self._submit(self.refresh_session, force=force)

    @staticmethod
    def _submit(operation, *args, **kwargs) -> Future:
        """Run blocking network/OAuth work outside the PyQt event thread."""
        return AUTH_EXECUTOR.submit(operation, *args, **kwargs)

    @staticmethod
    def _validate_email(email):
        if not isinstance(email, str):
            raise FirebaseAuthError("Enter a valid email address.")
        email = email.strip()
        if len(email) > 254 or not EMAIL_PATTERN.fullmatch(email):
            raise FirebaseAuthError("Enter a valid email address.")
        return email

    @staticmethod
    def _validate_password(password):
        if not isinstance(password, str) or len(password) < 6:
            raise FirebaseAuthError("Password must contain at least 6 characters.")
        if len(password) > 4096:
            raise FirebaseAuthError("Password is too long.")

    def _firebase_request(self, operation, payload, token_endpoint=False):
        if not self._api_key:
            raise FirebaseAuthError("Firebase authentication is not configured.")

        base_url = FIREBASE_TOKEN_BASE_URL if token_endpoint else FIREBASE_AUTH_BASE_URL
        url = f"{base_url}/{operation}"
        try:
            response = self._http.post(
                url,
                params={"key": self._api_key},
                data=payload if token_endpoint else None,
                json=None if token_endpoint else payload,
                timeout=REQUEST_TIMEOUT,
            )
        except requests.RequestException as error:
            raise FirebaseAuthError(
                "Could not reach Firebase Authentication. Check your internet "
                "connection and try again."
            ) from error

        try:
            result = response.json()
        except (ValueError, AttributeError) as error:
            raise FirebaseAuthError(
                "Firebase returned an unreadable authentication response."
            ) from error

        if not isinstance(result, dict):
            raise FirebaseAuthError(
                "Firebase returned an invalid authentication response."
            )
        if getattr(response, "status_code", 200) >= 400 or "error" in result:
            self._raise_firebase_error(result)
        return result

    @staticmethod
    def _raise_firebase_error(result):
        error = result.get("error", {})
        message = error.get("message", "") if isinstance(error, dict) else ""
        code = message.split(":", 1)[0].split()[0] if message else ""
        friendly_message = _FIREBASE_ERRORS.get(
            code, "Firebase could not complete authentication. Please try again."
        )
        raise FirebaseAuthError(friendly_message)


>>>>>>> Stashed changes
auth_service = FirebaseAuthService()