<<<<<<< Updated upstream
"""Firebase web configuration for MediStock cloud integration.

The values below are public Firebase client configuration, not service-account
credentials. Server secrets must still be stored outside the repository.
"""

FIREBASE_CONFIG = {
    "apiKey": "AIzaSyDGsPLDOoA7eMS4eA-LVcbXPpzYDJ2beIo",
    "authDomain": "medistock-8217.firebaseapp.com",
    "projectId": "medistock-8217",
    "storageBucket": "medistock-8217.firebasestorage.app",
    "messagingSenderId": "128228770635",
    "appId": "1:128228770635:web:7b4800e03530b997cedece",
}

FIREBASE_API_KEY = FIREBASE_CONFIG["apiKey"]
FIREBASE_AUTH_DOMAIN = FIREBASE_CONFIG["authDomain"]
FIREBASE_PROJECT_ID = FIREBASE_CONFIG["projectId"]
FIREBASE_STORAGE_BUCKET = FIREBASE_CONFIG["storageBucket"]
FIREBASE_MESSAGING_SENDER_ID = FIREBASE_CONFIG["messagingSenderId"]
FIREBASE_APP_ID = FIREBASE_CONFIG["appId"]

FIREBASE_AUTH_BASE_URL = "https://identitytoolkit.googleapis.com/v1"
FIREBASE_TOKEN_BASE_URL = "https://securetoken.googleapis.com/v1"
FIREBASE_FIRESTORE_BASE_URL = (
    "https://firestore.googleapis.com/v1/"
    f"projects/{FIREBASE_PROJECT_ID}/databases/(default)/documents"
=======
"""Firebase web configuration for MediStock cloud integration.

The values below are public Firebase client configuration, not service-account
credentials. Server secrets must still be stored outside the repository.
"""

FIREBASE_CONFIG = {
    "apiKey": "AIzaSyDGsPLDOoA7eMS4eA-LVcbXPpzYDJ2beIo",
    "authDomain": "medistock-8217.firebaseapp.com",
    "projectId": "medistock-8217",
    "storageBucket": "medistock-8217.firebasestorage.app",
    "messagingSenderId": "128228770635",
    "appId": "1:128228770635:web:7b4800e03530b997cedece",
}

FIREBASE_API_KEY = FIREBASE_CONFIG["apiKey"]
FIREBASE_AUTH_DOMAIN = FIREBASE_CONFIG["authDomain"]
FIREBASE_PROJECT_ID = FIREBASE_CONFIG["projectId"]
FIREBASE_STORAGE_BUCKET = FIREBASE_CONFIG["storageBucket"]
FIREBASE_MESSAGING_SENDER_ID = FIREBASE_CONFIG["messagingSenderId"]
FIREBASE_APP_ID = FIREBASE_CONFIG["appId"]

FIREBASE_AUTH_BASE_URL = "https://identitytoolkit.googleapis.com/v1"
FIREBASE_TOKEN_BASE_URL = "https://securetoken.googleapis.com/v1"
FIREBASE_FIRESTORE_BASE_URL = (
    "https://firestore.googleapis.com/v1/"
    f"projects/{FIREBASE_PROJECT_ID}/databases/(default)/documents"
>>>>>>> Stashed changes
)