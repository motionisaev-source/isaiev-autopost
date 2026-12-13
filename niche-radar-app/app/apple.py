"""Server-side check of App Store purchases (iOS app).

Asks Apple's App Store Server API about a transaction id. Needs an In-App Purchase key from
App Store Connect (Users and Access > Integrations > In-App Purchase): issuer id, key id, .p8 file.
"""
import base64
import json
import os
import time
import uuid

BUNDLE = os.environ.get("APPLE_BUNDLE_ID", "team.mela.nicheradar")
PRODUCT = os.environ.get("APPLE_PRODUCT_ID", "full_report")
HOSTS = ("https://api.storekit.itunes.apple.com",          # production first, as Apple advises,
         "https://api.storekit-sandbox.itunes.apple.com")  # then sandbox (TestFlight, App Review)


class NotConfigured(Exception):
    pass


class Invalid(Exception):
    pass


def app_token(rid: str) -> str:
    """StoreKit only accepts a UUID as the buyer token. A report id is 16 random bytes, so it maps
    to a UUID and back without a lookup table."""
    return str(uuid.UUID(bytes=base64.urlsafe_b64decode(rid + "==")))


def rid_from_token(token: str) -> str:
    return base64.urlsafe_b64encode(uuid.UUID(token).bytes).decode().rstrip("=")


def _bearer() -> str:
    issuer, kid, key = (os.environ.get(k, "") for k in ("APPLE_ISSUER_ID", "APPLE_KEY_ID", "APPLE_PRIVATE_KEY"))
    if not (issuer and kid and key):
        raise NotConfigured()
    import jwt
    now = int(time.time())
    return jwt.encode({"iss": issuer, "iat": now, "exp": now + 600, "aud": "appstoreconnect-v1", "bid": BUNDLE},
                      key.replace("\\n", "\n"), algorithm="ES256", headers={"kid": kid, "typ": "JWT"})


def _fetch(transaction_id: str) -> dict:
    """The transaction as Apple records it. The answer comes straight from Apple over TLS,
    so its signed payload is read without re-checking the signature."""
    import requests
    auth = {"Authorization": "Bearer " + _bearer()}
    for host in HOSTS:
        r = requests.get(f"{host}/inApps/v1/transactions/{transaction_id}", headers=auth, timeout=20)
        if r.status_code == 200:
            payload = r.json()["signedTransactionInfo"].split(".")[1]
            return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if r.status_code == 401:
            raise NotConfigured()
    raise Invalid("Purchase not found.")


def verify(transaction_id: str) -> str:
    """Returns the report id the purchase was made for. Raises Invalid if it is not a valid purchase."""
    if not transaction_id.isdigit():
        raise Invalid("Purchase not found.")
    tx = _fetch(transaction_id)
    if tx.get("bundleId") != BUNDLE or tx.get("productId") != PRODUCT:
        raise Invalid("Purchase is for a different product.")
    if tx.get("revocationDate"):
        raise Invalid("Purchase was refunded.")
    try:
        return rid_from_token(tx.get("appAccountToken") or "")
    except ValueError:
        raise Invalid("Purchase is not linked to a report.")
