from urllib.parse import parse_qs

import pytest
import requests
from oauthlib.oauth2.rfc6749.errors import OAuth2Error

from firebase.auth_service import (
    AuthenticationCancelled,
    FirebaseAuthError,
    FirebaseAuthService,
)
from firebase.session_manager import SessionManager
from services.mode_manager import AuthenticationRequiredError, ModeManager


class FakeResponse:
    def __init__(self, body, status_code=200):
        self._body = body
        self.status_code = status_code

    def json(self):
        return self._body


class FakeHTTP:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def firebase_response(**overrides):
    result = {
        "localId": "firebase-user-1",
        "email": "person@example.com",
        "idToken": "firebase-id-token",
        "refreshToken": "firebase-refresh-token",
        "expiresIn": "3600",
    }
    result.update(overrides)
    return result


def test_email_registration_validates_and_stores_firebase_session():
    http = FakeHTTP(FakeResponse(firebase_response()))
    sessions = SessionManager()
    service = FirebaseAuthService(http_client=http, session_store=sessions)

    session = service.register(
        " person@example.com ", "correct-horse", "correct-horse"
    )

    assert session.uid == "firebase-user-1"
    assert session.email == "person@example.com"
    assert session.provider == "password"
    assert http.calls[0][0].endswith("/accounts:signUp")
    assert http.calls[0][1]["json"]["returnSecureToken"] is True
    assert sessions.get_session() == session


def test_registration_rejects_bad_email_short_password_and_mismatch():
    http = FakeHTTP()
    service = FirebaseAuthService(http_client=http, session_store=SessionManager())

    with pytest.raises(FirebaseAuthError, match="valid email"):
        service.register("not-an-email", "long-enough")
    with pytest.raises(FirebaseAuthError, match="at least 6"):
        service.register("person@example.com", "short")
    with pytest.raises(FirebaseAuthError, match="do not match"):
        service.register("person@example.com", "password1", "password2")
    assert not http.calls


@pytest.mark.parametrize(
    ("firebase_error", "message"),
    [
        ("EMAIL_EXISTS", "already exists"),
        ("INVALID_PASSWORD", "incorrect"),
        ("INVALID_LOGIN_CREDENTIALS", "incorrect"),
    ],
)
def test_firebase_auth_errors_are_mapped_without_leaking_server_details(
    firebase_error, message
):
    http = FakeHTTP(
        FakeResponse({"error": {"message": f"{firebase_error} : private detail"}}, 400)
    )
    service = FirebaseAuthService(http_client=http, session_store=SessionManager())

    if firebase_error == "EMAIL_EXISTS":
        operation = lambda: service.register("person@example.com", "password1")
    else:
        operation = lambda: service.login("person@example.com", "wrong")
    with pytest.raises(FirebaseAuthError, match=message) as error:
        operation()
    assert "private detail" not in str(error.value)


def test_login_network_error_does_not_expose_request_details():
    http = FakeHTTP(requests.ConnectionError("private network detail"))
    service = FirebaseAuthService(http_client=http, session_store=SessionManager())

    with pytest.raises(FirebaseAuthError, match="internet connection") as error:
        service.login("person@example.com", "password1")
    assert "private network detail" not in str(error.value)


def test_google_oauth_id_token_is_exchanged_for_firebase_session(monkeypatch):
    import firebase.auth_service as auth_module

    monkeypatch.setattr(
        auth_module,
        "get_google_oauth_credentials",
        lambda: {"client_id": "desktop-client-id", "client_secret": "local-secret"},
    )

    class Credentials:
        id_token = "google-id-token"
        token = "google-access-token"

    class Flow:
        def run_local_server(self, **kwargs):
            assert kwargs["host"] == "localhost"
            assert kwargs["port"] == 0
            assert kwargs["code_challenge_method"] == "S256"
            return Credentials()

    flow_arguments = {}

    def flow_factory(config, **kwargs):
        flow_arguments.update(config=config, options=kwargs)
        return Flow()

    http = FakeHTTP(FakeResponse(firebase_response()))
    sessions = SessionManager()
    service = FirebaseAuthService(http_client=http, session_store=sessions)

    session = service.sign_in_with_google(flow_factory=flow_factory)

    assert flow_arguments["options"]["autogenerate_code_verifier"] is True
    assert "https://www.googleapis.com/auth/userinfo.email" in flow_arguments["options"]["scopes"]
    assert "https://www.googleapis.com/auth/userinfo.profile" in flow_arguments["options"]["scopes"]
    assert session.provider == "google.com"
    assert http.calls[0][0].endswith("/accounts:signInWithIdp")
    payload = http.calls[0][1]["json"]
    post_body = parse_qs(payload["postBody"])
    assert post_body == {
        "id_token": ["google-id-token"],
        "providerId": ["google.com"],
    }
    assert "google-access-token" not in payload["postBody"]


def test_cancelled_google_oauth_is_reported(monkeypatch):
    import firebase.auth_service as auth_module

    monkeypatch.setattr(
        auth_module,
        "get_google_oauth_credentials",
        lambda: {"client_id": "desktop-client-id", "client_secret": "local-secret"},
    )

    class Flow:
        def run_local_server(self, **kwargs):
            raise OAuth2Error(description="access_denied")

    service = FirebaseAuthService(session_store=SessionManager())
    with pytest.raises(AuthenticationCancelled, match="cancelled or denied"):
        service.sign_in_with_google(flow_factory=lambda *_args, **_kwargs: Flow())


def test_expired_firebase_session_refreshes_and_logout_clears_tokens():
    http = FakeHTTP(
        FakeResponse(firebase_response(expiresIn="0")),
        FakeResponse({
            "user_id": "firebase-user-1",
            "id_token": "refreshed-id-token",
            "refresh_token": "rotated-refresh-token",
            "expires_in": "3600",
        }),
    )
    sessions = SessionManager()
    service = FirebaseAuthService(http_client=http, session_store=sessions)
    service.login("person@example.com", "password1")

    refreshed = service.get_valid_session()

    assert refreshed.id_token == "refreshed-id-token"
    assert refreshed.refresh_token == "rotated-refresh-token"
    assert refreshed.email == "person@example.com"
    assert http.calls[1][0].startswith(
        "https://securetoken.googleapis.com/v1/token"
    )
    assert http.calls[1][1]["data"]["grant_type"] == "refresh_token"

    service.logout()
    assert sessions.get_session() is None
    assert not sessions.is_authenticated()


def test_online_mode_requires_session_but_offline_does_not(monkeypatch):
    import services.mode_manager as mode_module

    settings = {"mode": "offline"}
    sessions = SessionManager()
    saved_settings = []
    monkeypatch.setattr(
        mode_module,
        "save_settings",
        lambda value: saved_settings.append(value) is None,
    )
    manager = ModeManager(
        settings_loader=lambda: settings.copy(),
        session_store=sessions,
    )

    assert manager.get_mode() == "offline"
    with pytest.raises(AuthenticationRequiredError):
        manager.set_mode("online")

    sessions.set_session(firebase_response(), "password")
    assert manager.set_mode("online") == "online"
    assert saved_settings[-1]["mode"] == "online"

    online_manager = ModeManager(
        settings_loader=lambda: {"mode": "online"},
        session_store=SessionManager(),
    )
    with pytest.raises(AuthenticationRequiredError):
        online_manager.get_mode()
