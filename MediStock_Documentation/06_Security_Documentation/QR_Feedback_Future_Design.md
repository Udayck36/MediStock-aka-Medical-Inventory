# Future-Ready Design: Public Customer Feedback QR Code Submission

## Security Assessment of Current MediStock v1.0.0 Infrastructure

MediStock currently includes:

1. **Local Mobile Bridge (`services/mobile_bridge.py`):**
   - Binds to `127.0.0.1:8765` by default (loopback only).
   - Serves unencrypted HTTP (no TLS certificates).
   - Protects read-only inventory, alerts, and sales endpoints with a single shared `X-MediStock-Token`.
   - **Risk if exposed directly:** Allowing public customer smartphones to hit the Mobile Bridge risks exposing store inventory/sales data, lacking HTTPS encryption, and having no spam/CSRF protection.

2. **Cloud Firestore (`firestore.rules`):**
   - Default-deny policy; every collection under `/users/{uid}/` enforces `isOwner(uid)`.
   - **Risk if opened directly:** Allowing unauthenticated writes to `users/{uid}/customer_feedback` exposes the collection to abuse/spam and violates strict per-owner access rules.

Because of these constraints, **public QR-based submission is intentionally NOT enabled in v1.0.0**, and no paid cloud services or Firebase Cloud Functions were added. Staff record customer feedback securely inside MediStock via **Customers → Customer Feedback**.

---

## Required Architecture for Future Public QR Feedback Intake

When ready to support smartphone QR feedback collection securely, introduce:

1. **Separate Public HTTPS Intake Endpoint:** A dedicated lightweight web endpoint (completely isolated from `MobileBridgeService` and without any pharmacy read token) hosted behind TLS (HTTPS).
2. **Write-Only Intake Queue:** Store public submissions in a separate quarantined intake table/collection with **zero read/list access** to medicines, sales, customers, or existing feedback.
3. **Store-Scoped Rotating QR Code Token:** Generate a public, revocable intake slug/token mapped to the target workspace UID—never embedding Firebase API keys, admin credentials, or the Mobile Bridge token in the QR URL.
4. **Abuse & Spam Protection:** Enforce strict payload size/field validation (rating `1–5`, allowed category enum, description length limit), per-IP rate limiting, and optional CAPTCHA / bot challenge.
5. **Authenticated Desktop Pull & Moderation:** Signed-in MediStock desktop app periodically pulls pending intake submissions over HTTPS into the local `customer_feedback` table with status `New` so staff review before inclusion in satisfaction analytics.
