"""Server-side check of Google Play purchases (Android app).

Needs a Google Cloud service account that has been invited in Play Console
(Users and permissions) with access to financial data and order management.
"""
import json
import os

PACKAGE = os.environ.get("ANDROID_PACKAGE", "team.mela.nicheradar")
PRODUCT = os.environ.get("PLAY_PRODUCT_ID", "full_report")
API = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications"


class NotConfigured(Exception):
    pass


class Invalid(Exception):
    pass


def _session():
    raw = os.environ.get("GOOGLE_PLAY_SERVICE_ACCOUNT_JSON", "")
    if not raw:
        raise NotConfigured()
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2 import service_account
    creds = service_account.Credentials.from_service_account_info(
        json.loads(raw), scopes=["https://www.googleapis.com/auth/androidpublisher"])
    return AuthorizedSession(creds)


def _url(token: str) -> str:
    return f"{API}/{PACKAGE}/purchases/products/{PRODUCT}/tokens/{token}"


def verify(token: str) -> str:
    """Returns the report id the purchase was made for. Raises Invalid if it is not a paid purchase."""
    r = _session().get(_url(token), timeout=20)
    if r.status_code != 200:
        raise Invalid("Purchase not found.")
    p = r.json()
    if p.get("purchaseState") != 0:  # 0 = purchased, 1 = cancelled, 2 = pending
        raise Invalid("Purchase is not completed.")
    rid = p.get("obfuscatedExternalAccountId", "")
    if not rid:
        raise Invalid("Purchase is not linked to a report.")
    return rid


def consume(token: str) -> None:
    try:
        _session().post(_url(token) + ":consume", timeout=20)
    except Exception:
        pass  # the report is already unlocked; the app also consumes on its side
