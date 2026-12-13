"""Niche Radar: a paid competitor-analysis app for any niche.

Flow: form -> free preview (shallow agent run) -> Stripe Checkout -> full report (deep agent run).
"""
import json
import os
import secrets
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import stripe
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from fastapi.middleware.cors import CORSMiddleware

from . import agent, apple, play

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = os.environ.get("DB_PATH", str(ROOT / "radar.db"))
BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000").rstrip("/")
PRICE_CENTS = int(os.environ.get("PRICE_CENTS", "2900"))
CURRENCY = os.environ.get("CURRENCY", "eur").lower()
FREE_PER_DAY = int(os.environ.get("FREE_PER_DAY", "3"))
DEV_PAY = os.environ.get("DEV_PAY") == "1"
stripe.api_key = os.environ.get("STRIPE_SECRET_KEY", "")
WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")

app = FastAPI(title="Niche Radar", docs_url=None, redoc_url=None)
# The mobile apps load their UI from the device, so they call this API cross-origin.
app.add_middleware(CORSMiddleware, allow_origins=["https://localhost", "capacitor://localhost"],
                   allow_methods=["*"], allow_headers=["*"])
pool = ThreadPoolExecutor(max_workers=4)
lock = threading.Lock()


def db():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS reports(
            id TEXT PRIMARY KEY, created REAL, ip TEXT, lang TEXT, email TEXT, input TEXT,
            paid INTEGER DEFAULT 0, stripe_session TEXT,
            preview_status TEXT DEFAULT 'queued', preview TEXT,
            full_status TEXT DEFAULT 'none', full TEXT,
            stage TEXT DEFAULT '', error TEXT DEFAULT '');
        CREATE INDEX IF NOT EXISTS reports_ip ON reports(ip, created);
        CREATE TABLE IF NOT EXISTS store_purchases(token TEXT PRIMARY KEY, store TEXT, rid TEXT, created REAL);
        CREATE TABLE IF NOT EXISTS flags(id INTEGER PRIMARY KEY, rid TEXT, reason TEXT, created REAL);
        """)
        # Work interrupted by a restart: run it again.
        rows = con.execute("SELECT id, preview_status, full_status FROM reports "
                           "WHERE preview_status IN ('queued','running') OR full_status IN ('queued','running')").fetchall()
    for r in rows:
        if r["full_status"] in ("queued", "running"):
            pool.submit(work, r["id"], "full")
        else:
            pool.submit(work, r["id"], "preview")


def update(rid: str, **fields):
    sets = ", ".join(f"{k}=?" for k in fields)
    with lock, db() as con:
        con.execute(f"UPDATE reports SET {sets} WHERE id=?", (*fields.values(), rid))


def get(rid: str):
    with db() as con:
        row = con.execute("SELECT * FROM reports WHERE id=?", (rid,)).fetchone()
    if not row:
        raise HTTPException(404, "Report not found")
    return row


def work(rid: str, depth: str):
    col = f"{depth}_status"
    update(rid, **{col: "running"}, stage="search", error="")
    row = get(rid)
    try:
        report = agent.run(json.loads(row["input"]), depth, row["lang"],
                           on_stage=lambda s: update(rid, stage=s))
        update(rid, **{col: "done", depth: json.dumps(report, ensure_ascii=False)}, stage="")
    except agent.AgentError as e:
        update(rid, **{col: "failed"}, error=str(e), stage="")
    except Exception:  # unexpected: never leave a report stuck in "running"
        update(rid, **{col: "failed"}, error="Something went wrong while building the report.", stage="")
        raise


def mark_paid(rid: str, session_id: str = ""):
    """Idempotent: the webhook and the return page may both call this."""
    with lock, db() as con:
        cur = con.execute("UPDATE reports SET paid=1, stripe_session=?, full_status='queued' "
                          "WHERE id=? AND paid=0", (session_id, rid))
        started = cur.rowcount == 1
    if started:
        pool.submit(work, rid, "full")


def client_ip(request: Request) -> str:
    if os.environ.get("TRUST_PROXY") == "1":
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class NewReport(BaseModel):
    name: str = Field("", max_length=120)
    niche: str = Field(min_length=3, max_length=200)
    location: str = Field(min_length=2, max_length=120)
    website: str = Field("", max_length=300)
    about: str = Field("", max_length=1500)
    goal: str = Field("", max_length=500)
    email: str = Field("", max_length=200)
    lang: str = "en"


@app.post("/api/reports")
def create_report(body: NewReport, request: Request):
    ip = client_ip(request)
    with db() as con:
        used = con.execute("SELECT COUNT(*) FROM reports WHERE ip=? AND created>?",
                           (ip, time.time() - 86400)).fetchone()[0]
    if used >= FREE_PER_DAY:
        raise HTTPException(429, "Free preview limit for today is reached.")
    lang = body.lang if body.lang in agent.LANGS else "en"
    rid = secrets.token_urlsafe(16)  # unguessable: the link is the access key
    inp = body.model_dump(exclude={"email", "lang"})
    with lock, db() as con:
        con.execute("INSERT INTO reports(id, created, ip, lang, email, input) VALUES(?,?,?,?,?,?)",
                    (rid, time.time(), ip, lang, body.email.strip(), json.dumps(inp, ensure_ascii=False)))
    pool.submit(work, rid, "preview")
    return {"id": rid}


def teaser(preview: dict) -> dict:
    """What an unpaid visitor sees: enough to judge the quality, not the whole answer."""
    comps = [{"name": c["name"], "url": c["url"], "positioning": c["positioning"],
              "threat": c["threat"], "strengths": c["strengths"][:1]}
             for c in preview["competitors"]]
    return {
        "summary": preview["summary"],
        "competitors": comps,
        "recommendations": preview["recommendations"][:1],
        "locked": {"recommendations": max(0, len(preview["recommendations"]) - 1),
                   "gaps": len(preview["gaps"])},
    }


@app.get("/api/reports/{rid}")
def read_report(rid: str):
    r = get(rid)
    out = {"id": rid, "paid": bool(r["paid"]), "stage": r["stage"], "error": r["error"],
           "input": json.loads(r["input"]), "lang": r["lang"],
           "preview_status": r["preview_status"], "full_status": r["full_status"],
           "price": {"cents": PRICE_CENTS, "currency": CURRENCY}}
    try:
        out["app_token"] = apple.app_token(rid)  # buyer token for the iOS purchase
    except ValueError:
        pass
    if r["paid"] and r["full_status"] == "done":
        out["report"] = json.loads(r["full"])
    elif r["preview_status"] == "done":
        out["teaser"] = teaser(json.loads(r["preview"]))
    return out


@app.post("/api/reports/{rid}/checkout")
def checkout(rid: str):
    r = get(rid)
    if r["paid"]:
        return {"paid": True}
    if not stripe.api_key:
        if DEV_PAY:
            mark_paid(rid, "dev")
            return {"paid": True}
        raise HTTPException(503, "Payments are not configured yet.")
    inp = json.loads(r["input"])
    session = stripe.checkout.Session.create(
        mode="payment",
        line_items=[{"quantity": 1, "price_data": {
            "currency": CURRENCY, "unit_amount": PRICE_CENTS,
            "product_data": {"name": "Niche Radar: full competitor report",
                             "description": (inp.get("name") or inp["niche"])[:200]}}}],
        client_reference_id=rid,
        customer_email=r["email"] or None,
        success_url=f"{BASE_URL}/r/{rid}?session_id={{CHECKOUT_SESSION_ID}}",
        cancel_url=f"{BASE_URL}/r/{rid}",
    )
    return {"url": session.url}


@app.post("/api/reports/{rid}/confirm")
def confirm(rid: str, session_id: str):
    """Called when the buyer returns from Stripe, in case the webhook is late."""
    get(rid)
    if not stripe.api_key:
        raise HTTPException(503, "Payments are not configured yet.")
    try:
        session = stripe.checkout.Session.retrieve(session_id)
    except stripe.StripeError:
        raise HTTPException(400, "Unknown payment session")
    if session.client_reference_id == rid and session.payment_status == "paid":
        mark_paid(rid, session.id)
    return {"paid": bool(get(rid)["paid"])}


@app.post("/api/stripe/webhook")
async def stripe_webhook(request: Request):
    payload = await request.body()
    try:
        event = stripe.Webhook.construct_event(payload, request.headers.get("stripe-signature", ""), WEBHOOK_SECRET)
    except (ValueError, stripe.SignatureVerificationError):
        raise HTTPException(400, "Bad signature")
    if event["type"] in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        s = event["data"]["object"]
        if s["payment_status"] == "paid" and s["client_reference_id"]:
            mark_paid(s["client_reference_id"], s["id"])
    return {"ok": True}


class PlayPurchase(BaseModel):
    purchase_token: str = Field(min_length=10, max_length=2000)


@app.post("/api/play/verify")
def play_verify(body: PlayPurchase):
    """Android app: confirm a Google Play purchase and unlock the report it was bought for.
    The report id comes from Google's record of the purchase, not from the caller."""
    try:
        rid = play.verify(body.purchase_token)
    except play.NotConfigured:
        raise HTTPException(503, "Payments are not configured yet.")
    except play.Invalid as e:
        raise HTTPException(400, str(e))
    get(rid)
    with lock, db() as con:
        con.execute("INSERT OR IGNORE INTO store_purchases(token, store, rid, created) VALUES(?,?,?,?)",
                    (body.purchase_token, "play", rid, time.time()))
    mark_paid(rid, "play")
    play.consume(body.purchase_token)  # lets the same person buy another report later
    return {"paid": True, "id": rid}


class ApplePurchase(BaseModel):
    transaction_id: str = Field(min_length=1, max_length=40)


@app.post("/api/apple/verify")
def apple_verify(body: ApplePurchase):
    """iOS app: confirm an App Store purchase and unlock the report it was bought for.
    The report id comes from Apple's record of the transaction, not from the caller."""
    try:
        rid = apple.verify(body.transaction_id)
    except apple.NotConfigured:
        raise HTTPException(503, "Payments are not configured yet.")
    except apple.Invalid as e:
        raise HTTPException(400, str(e))
    get(rid)
    with lock, db() as con:
        con.execute("INSERT OR IGNORE INTO store_purchases(token, store, rid, created) VALUES(?,?,?,?)",
                    (body.transaction_id, "apple", rid, time.time()))
    mark_paid(rid, "apple")
    return {"paid": True, "id": rid}


class Flag(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


@app.post("/api/reports/{rid}/flag")
def flag(rid: str, body: Flag):
    """Report a problem with AI-generated content (Google Play's AI content policy asks for this)."""
    get(rid)
    with lock, db() as con:
        con.execute("INSERT INTO flags(rid, reason, created) VALUES(?,?,?)", (rid, body.reason, time.time()))
    return {"ok": True}


@app.delete("/api/reports/{rid}")
def delete_report(rid: str):
    """Lets a person erase their report and the business details they entered."""
    get(rid)
    with lock, db() as con:
        con.execute("DELETE FROM reports WHERE id=?", (rid,))
    return {"ok": True}


@app.post("/api/reports/{rid}/retry")
def retry(rid: str):
    """Re-run a failed step. A paid report can always be retried at no charge."""
    r = get(rid)
    if r["paid"] and r["full_status"] == "failed":
        update(rid, full_status="queued")
        pool.submit(work, rid, "full")
    elif not r["paid"] and r["preview_status"] == "failed":
        update(rid, preview_status="queued")
        pool.submit(work, rid, "preview")
    else:
        raise HTTPException(409, "Nothing to retry")
    return {"ok": True}


@app.get("/api/config")
def config():
    return {"price": {"cents": PRICE_CENTS, "currency": CURRENCY}, "langs": list(agent.LANGS)}


@app.exception_handler(HTTPException)
async def http_error(_, exc: HTTPException):
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)


@app.get("/privacy")
def privacy():
    return FileResponse(ROOT / "static" / "privacy.html")


@app.get("/terms")
def terms():
    return FileResponse(ROOT / "static" / "terms.html")


@app.get("/")
@app.get("/r/{rid}")
def page(rid: str = ""):
    return FileResponse(ROOT / "static" / "index.html")


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
init_db()
