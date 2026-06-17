from pymongo import MongoClient
from bson.objectid import ObjectId
from backend.config import MONGO_URI, MONGO_DB
import uuid
from datetime import datetime, timezone

_client = None


def get_db():
    global _client
    if _client is None:
        _client = MongoClient(MONGO_URI)
    return _client[MONGO_DB]


def create_product(name, description, price_cents, seller_email, user_id=None):
    db = get_db()
    doc = {
        "name": name,
        "description": description,
        "price_cents": price_cents,
        "seller_email": seller_email,
        "user_id": user_id,
        "created_at": datetime.now(timezone.utc),
    }
    result = db.products.insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    return doc


def get_product(product_id):
    db = get_db()
    try:
        return db.products.find_one({"_id": ObjectId(product_id)})
    except Exception:
        return None


def get_latest_product_for_user(user_id):
    """Return the most recently created product for a user, or None.

    Replaces the old process-global LAST_PRODUCT_ID so dashboards are scoped
    per user instead of shared across everyone.
    """
    db = get_db()
    doc = db.products.find_one({"user_id": user_id}, sort=[("created_at", -1)])
    if doc:
        doc["_id"] = str(doc["_id"])
    return doc


def get_lead(lead_id):
    db = get_db()
    try:
        doc = db.leads.find_one({"_id": ObjectId(lead_id)})
        if doc:
            doc["_id"] = str(doc["_id"])
        return doc
    except Exception:
        return None


def store_icp(product_id, icp_data):
    db = get_db()
    doc = {
        "product_id": product_id,
        "job_titles": icp_data.get("job_titles", []),
        "platforms": icp_data.get("platforms", []),
        "pain_points": icp_data.get("pain_points", []),
        "buyer_personas": icp_data.get("buyer_personas", []),
        "raw_response": icp_data.get("raw_response", ""),
        "created_at": datetime.now(timezone.utc),
    }
    result = db.icp_profiles.insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    return doc


def store_lead(product_id, lead):
    db = get_db()
    doc = {
        "product_id": product_id,
        "name": lead.get("name", ""),
        "company": lead.get("company", ""),
        "title": lead.get("title", ""),
        "platform_found": lead.get("platform_found", ""),
        "url": lead.get("url", ""),
        "status": "new",
        "created_at": datetime.now(timezone.utc),
    }
    result = db.leads.insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    return doc


def update_lead_status(lead_id, status):
    db = get_db()
    db.leads.update_one(
        {"_id": ObjectId(lead_id)}, {"$set": {"status": status}}
    )


def store_email(lead_id, product_id, guessed_email, subject, body):
    db = get_db()
    doc = {
        "lead_id": lead_id,
        "product_id": product_id,
        "guessed_email": guessed_email,
        "subject": subject,
        "body": body,
        "status": "draft",
        "created_at": datetime.now(timezone.utc),
    }
    result = db.emails.insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    return doc


def get_email_for_lead(lead_id):
    """Return the most recent email draft/sent record for a lead, or None."""
    db = get_db()
    doc = db.emails.find_one({"lead_id": str(lead_id)}, sort=[("created_at", -1)])
    if doc:
        doc["_id"] = str(doc["_id"])
    return doc


def update_email_status(email_id, status):
    db = get_db()
    update = {"status": status}
    if status == "sent":
        update["sent_at"] = datetime.now(timezone.utc)
    db.emails.update_one({"_id": ObjectId(email_id)}, {"$set": update})


def store_reply(lead_id, email_id, product_id, from_email, body, intent, next_action):
    db = get_db()
    doc = {
        "lead_id": lead_id,
        "email_id": email_id,
        "product_id": product_id,
        "from_email": from_email,
        "body": body,
        "intent": intent,
        "next_action": next_action,
        "created_at": datetime.now(timezone.utc),
    }
    result = db.replies.insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    return doc


def store_license_key(product_id, lead_id, email):
    db = get_db()
    key = str(uuid.uuid4())
    doc = {
        "key": key,
        "product_id": product_id,
        "lead_id": lead_id,
        "email": email,
        "status": "active",
        "created_at": datetime.now(timezone.utc),
    }
    db.license_keys.insert_one(doc)
    return doc


def verify_license_key(key):
    db = get_db()
    doc = db.license_keys.find_one({"key": key, "status": "active"})
    if not doc:
        return None
    product = db.products.find_one({"_id": ObjectId(doc["product_id"])})
    return {
        "valid": True,
        "product_name": product["name"] if product else "Unknown",
        "email": doc["email"],
        "created_at": doc["created_at"].isoformat(),
    }


def create_checkout_session(session_id, product_id, lead_id, amount_cents, stripe_session_id):
    db = get_db()
    doc = {
        "session_id": session_id,
        "product_id": product_id,
        "lead_id": lead_id,
        "amount_cents": amount_cents,
        "status": "pending",
        "stripe_session_id": stripe_session_id,
        "created_at": datetime.now(timezone.utc),
    }
    db.checkout_sessions.insert_one(doc)
    return doc


def get_checkout_session(session_id):
    db = get_db()
    return db.checkout_sessions.find_one({"session_id": session_id})


def update_checkout_session_status(session_id, status):
    db = get_db()
    db.checkout_sessions.update_one(
        {"session_id": session_id}, {"$set": {"status": status}}
    )


def get_pipeline_stats(product_id):
    db = get_db()
    total_leads = db.leads.count_documents({"product_id": product_id})
    emails_sent = db.emails.count_documents({"product_id": product_id, "status": "sent"})
    emails_draft = db.emails.count_documents({"product_id": product_id, "status": "draft"})
    replies = db.replies.count_documents({"product_id": product_id})
    hot = db.replies.count_documents({"product_id": product_id, "intent": "hot"})
    warm = db.replies.count_documents({"product_id": product_id, "intent": "warm"})
    cold = db.replies.count_documents({"product_id": product_id, "intent": "cold"})
    unsubscribes = db.replies.count_documents({"product_id": product_id, "intent": "unsubscribe"})
    payments = db.license_keys.count_documents({"product_id": product_id})

    leads = list(db.leads.find({"product_id": product_id}).sort("created_at", -1).limit(20))
    for lead in leads:
        lead["_id"] = str(lead["_id"])
        email_doc = db.emails.find_one({"lead_id": str(lead["_id"])})
        lead["email_sent"] = email_doc is not None
        if email_doc:
            lead["email_status"] = email_doc.get("status", "draft")
        reply_doc = db.replies.find_one({"lead_id": str(lead["_id"])})
        lead["has_replied"] = reply_doc is not None
        if reply_doc:
            lead["reply_intent"] = reply_doc.get("intent", "")
        key_doc = db.license_keys.find_one({"lead_id": str(lead["_id"])})
        lead["has_license"] = key_doc is not None
        if key_doc:
            lead["license_key"] = key_doc["key"]

    license_keys = list(db.license_keys.find({"product_id": product_id}).sort("created_at", -1).limit(50))
    for k in license_keys:
        k["_id"] = str(k["_id"])

    return {
        "total_leads": total_leads,
        "emails_sent": emails_sent,
        "emails_draft": emails_draft,
        "replies": replies,
        "hot": hot,
        "warm": warm,
        "cold": cold,
        "unsubscribes": unsubscribes,
        "payments": payments,
        "leads": leads,
        "license_keys": license_keys,
    }


def get_all_products():
    db = get_db()
    products = list(db.products.find().sort("created_at", -1))
    for p in products:
        p["_id"] = str(p["_id"])
    return products


def get_products_for_user(user_id):
    db = get_db()
    products = list(db.products.find({"user_id": user_id}).sort("created_at", -1))
    for p in products:
        p["_id"] = str(p["_id"])
    return products


def ensure_indexes():
    """Create indexes for the hot query paths. Idempotent — safe to call on
    every startup. createIndex is a no-op when the index already exists."""
    db = get_db()
    db.products.create_index("user_id")
    db.products.create_index([("user_id", 1), ("created_at", -1)])
    db.leads.create_index("product_id")
    db.icp_profiles.create_index("product_id")
    db.emails.create_index("lead_id")
    db.emails.create_index([("product_id", 1), ("status", 1)])
    db.replies.create_index("lead_id")
    db.replies.create_index([("product_id", 1), ("intent", 1)])
    db.license_keys.create_index("key", unique=True)
    db.license_keys.create_index("lead_id")
    db.license_keys.create_index("product_id")
    db.checkout_sessions.create_index("session_id", unique=True)
    db.users.create_index("google_id", unique=True)


def find_or_create_user(google_id, email, name, avatar):
    db = get_db()
    now = datetime.now(timezone.utc)
    existing = db.users.find_one({"google_id": google_id})
    if existing:
        db.users.update_one(
            {"google_id": google_id},
            {"$set": {"email": email, "name": name, "avatar": avatar, "last_login": now}},
        )
        existing = db.users.find_one({"google_id": google_id})
        existing["_id"] = str(existing["_id"])
        return existing
    doc = {
        "google_id": google_id,
        "email": email,
        "name": name,
        "avatar": avatar,
        "created_at": now,
        "last_login": now,
    }
    result = db.users.insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    return doc


def get_user_by_id(user_id):
    db = get_db()
    try:
        doc = db.users.find_one({"_id": ObjectId(user_id)})
        if doc:
            doc["_id"] = str(doc["_id"])
        return doc
    except Exception:
        return None


