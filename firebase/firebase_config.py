
# ==========================================
# MediStock - Firebase Configuration
# ==========================================

import os

import requests
from dotenv import load_dotenv


# Load environment variables from the project root.
BASE_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

ENV_FILE = os.path.join(BASE_DIR, ".env")
load_dotenv(ENV_FILE)


FIREBASE_API_KEY = os.getenv("FIREBASE_API_KEY", "").strip()

FIREBASE_PROJECT_ID = os.getenv(
    "FIREBASE_PROJECT_ID", ""
).strip()

GOOGLE_CLIENT_ID = os.getenv(
    "GOOGLE_CLIENT_ID", ""
).strip()

GOOGLE_CLIENT_SECRET = os.getenv(
    "GOOGLE_CLIENT_SECRET", ""
).strip()

FIREBASE_AUTH_URL = (
    "https://identitytoolkit.googleapis.com/v1"
)

FIRESTORE_BASE_URL = (
    "https://firestore.googleapis.com/v1"
)


def is_firebase_configured():
    """Check whether the required Firebase settings exist."""

    return bool(
        FIREBASE_API_KEY
        and FIREBASE_PROJECT_ID
    )


def get_firebase_config():
    """Return Firebase configuration without exposing secrets."""

    return {
        "configured": is_firebase_configured(),
        "project_id": FIREBASE_PROJECT_ID or None,
        "auth_url": FIREBASE_AUTH_URL,
        "firestore_url": (
            f"{FIRESTORE_BASE_URL}/projects/"
            f"{FIREBASE_PROJECT_ID}/databases/(default)/documents"
            if FIREBASE_PROJECT_ID
            else None
        )
    }


def initialize_firebase():
    """Validate Firebase configuration.

    This checks configuration only. It does not authenticate a user
    or verify network connectivity.
    """

    if not FIREBASE_API_KEY:
        raise RuntimeError(
            "FIREBASE_API_KEY is missing from the .env file."
        )

    if not FIREBASE_PROJECT_ID:
        raise RuntimeError(
            "FIREBASE_PROJECT_ID is missing from the .env file."
        )

    return True
