import os
from functools import wraps
from flask import Flask, request, jsonify, send_from_directory, session, redirect, url_for
from flask_cors import CORS
from datetime import datetime, timezone

# Allow OAuth over plain HTTP in local development
os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")

from flask_dance.contrib.google import make_google_blueprint
from flask_dance.consumer import oauth_authorized

from backend.config import (
    GOOGLE_CLIENT_ID,
    GOOGLE_CLIENT_SECRET,
    SECRET_KEY,
    INBOUND_WEBHOOK_SECRET,
)
from backend.models import (
    create_product,
    get_product,
    get_lead,
    store_icp,
    store_lead,
    store_email,
    store_reply,
    get_email_for_lead,
    update_email_status,
    verify_license_key,
    get_pipeline_stats,
    get_products_for_user,
    get_latest_product_for_user,
    update_lead_status,
    find_or_create_user,
    get_user_by_id,
    ensure_indexes,
)
from backend.email_sender import send_email
from agents.icp_agent import ICPAgent
from agents.lead_finder import LeadFinderAgent
from agents.email_finder import EmailFinderAgent
from agents.outreach_agent import OutreachAgent
from agents.reply_agent import ReplyAgent
from agents.closer_agent import CloserAgent
from payment.stripe_handler import StripeHandler
from band_agents.trigger import trigger_band_pipeline

# ── App setup ─────────────────────────────────────────────────
app = Flask(__name__, static_folder=None)
app.secret_key = SECRET_KEY
CORS(app)
from werkzeug.middleware.proxy_fix import ProxyFix
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)

# ── Google OAuth blueprint ────────────────────────────────────
google_bp = make_google_blueprint(
    client_id=GOOGLE_CLIENT_ID,
    client_secret=GOOGLE_CLIENT_SECRET,
    scope=[
        "openid",
        "https://www.googleapis.com/auth/userinfo.email",
        "https://www.googleapis.com/auth/userinfo.profile",
    ],
    redirect_to="onboard_page",
)
app.register_blueprint(google_bp, url_prefix="/auth")


@oauth_authorized.connect_via(google_bp)
def google_logged_in(blueprint, token):
    if not token:
        return False
    try:
        resp = blueprint.session.get("/oauth2/v2/userinfo")
        if not resp.ok:
            return False
        info = resp.json()
        user = find_or_create_user(
            google_id=info["id"],
            email=info["email"],
            name=info.get("name", ""),
            avatar=info.get("picture", ""),
        )
        session["user_id"] = user["_id"]
        session["user_name"] = info.get("name", "")
        session["user_email"] = info["email"]
        session["user_avatar"] = info.get("picture", "")
    except Exception as exc:
        import traceback
        traceback.print_exc()
        from flask import abort
        abort(500, description=f"Login failed: {exc}")
    return False


# ── Auth helpers ──────────────────────────────────────────────
def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            if request.method == "POST" and request.is_json:
                return jsonify({"error": "Authentication required"}), 401
            return redirect(url_for("google.login"))
        return f(*args, **kwargs)
    return decorated


# ── Agent / handler singletons ────────────────────────────────
icp_agent = ICPAgent()
lead_finder = LeadFinderAgent()
email_finder = EmailFinderAgent()
outreach_agent = OutreachAgent()
reply_agent = ReplyAgent()
closer_agent = CloserAgent()
stripe_handler = StripeHandler()

# Ensure DB indexes on startup
try:
    ensure_indexes()
except Exception as _exc:
    print(f"[startup] ensure_indexes skipped: {_exc}")


# ── Static pages ──────────────────────────────────────────────
@app.route("/")
def index():
    marketing_dir = os.path.join(os.path.dirname(__file__), "..", "marketing")
    return send_from_directory(marketing_dir, "index.html")


@app.route("/dashboard")
@login_required
def dashboard_page():
    frontend_dir = os.path.join(os.path.dirname(__file__), "..", "frontend")
    return send_from_directory(frontend_dir, "index.html")


@app.route("/onboard", methods=["GET"])
@login_required
def onboard_page():
    frontend_dir = os.path.join(os.path.dirname(__file__), "..", "frontend")
    return send_from_directory(frontend_dir, "onboard.html")


@app.route("/widget/widget.js")
def widget_script():
    widget_dir = os.path.join(os.path.dirname(__file__), "..", "widget")
    return send_from_directory(widget_dir, "widget.js")


# ── Auth routes ───────────────────────────────────────────────
@app.route("/me")
@login_required
def me():
    return jsonify({
        "name": session.get("user_name", ""),
        "email": session.get("user_email", ""),
        "avatar": session.get("user_avatar", ""),
    })


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


# ── Pipeline API ──────────────────────────────────────────────
@app.route("/onboard", methods=["POST"])
@login_required
def onboard():
    data = request.get_json()
    if not data:
        return jsonify({"error": "JSON body required"}), 400

    name = data.get("name", "").strip()
    description = data.get("description", "").strip()
    price_cents = int(data.get("price_cents", 9900))
    seller_email = data.get("seller_email", "").strip()

    if not name or not description or not seller_email:
        return jsonify({"error": "name, description, and seller_email are required"}), 400

    product = create_product(name, description, price_cents, seller_email, user_id=session["user_id"])
    product_id = product["_id"]

    try:
        icp = icp_agent.generate(name, description)
    except Exception as e:
        return jsonify({
            "error": f"ICP generation failed: {str(e)}",
            "product": product,
        }), 500

    store_icp(product_id, icp)

    # Trigger Band agent pipeline (async via Band rooms)
    trigger_band_pipeline(
        product_id=str(product_id),
        product_name=name,
        product_description=description,
        seller_email=seller_email,
        price_cents=price_cents,
    )

    try:
        leads = lead_finder.search(icp, max_leads=10)
    except Exception:
        leads = []

    stored_leads = []
    for lead in leads:
        stored = store_lead(product_id, lead)
        stored_leads.append(stored)

        try:
            guessed_email = email_finder.find(lead.get("name", ""), lead.get("company", ""))
        except Exception:
            guessed_email = ""

        try:
            outreach = outreach_agent.compose(lead, name, description, seller_email)
        except Exception:
            outreach = {"subject": "", "body": ""}

        store_email(
            str(stored["_id"]),
            product_id,
            guessed_email,
            outreach.get("subject", ""),
            outreach.get("body", ""),
        )
        update_lead_status(str(stored["_id"]), "outreach_drafted")

    stats = get_pipeline_stats(product_id)

    return jsonify({
        "product": product,
        "icp_profile": icp,
        "leads_found": len(stored_leads),
        "stats": {
            "total_leads": stats["total_leads"],
            "emails_draft": stats["emails_draft"],
        },
    }), 200


@app.route("/api/leads/<lead_id>/send-email", methods=["POST"])
@login_required
def send_lead_email(lead_id):
    """Manually trigger sending the drafted outreach email for a lead."""
    lead = get_lead(lead_id)
    if not lead:
        return jsonify({"error": "lead not found"}), 404

    product = get_product(lead.get("product_id"))
    if not product or product.get("user_id") != session["user_id"]:
        return jsonify({"error": "lead not found"}), 404

    email_doc = get_email_for_lead(lead_id)
    if not email_doc:
        return jsonify({"error": "no drafted email for this lead"}), 404
    if email_doc.get("status") == "sent":
        return jsonify({"error": "email already sent", "status": "sent"}), 409

    to_email = email_doc.get("guessed_email", "")
    if not to_email:
        return jsonify({"error": "no recipient email for this lead"}), 400

    result = send_email(
        to_email,
        email_doc.get("subject", ""),
        email_doc.get("body", ""),
        from_email=product.get("seller_email"),
    )
    if not result.get("sent"):
        return jsonify({"error": "email delivery failed", "detail": result}), 502

    update_email_status(email_doc["_id"], "sent")
    update_lead_status(lead_id, "outreach_sent")
    return jsonify({"status": "sent", "to": to_email, "delivery": result}), 200


@app.route("/inbound-reply", methods=["POST"])
def inbound_reply():
    """Receive an inbound email reply, classify it, and act on the intent.

    Public endpoint — called by an inbound-email webhook (SendGrid Inbound
    Parse, Mailgun routes, etc.). Protected by X-Webhook-Secret header when
    INBOUND_WEBHOOK_SECRET is configured.
    """
    # ── Verify webhook secret ─────────────────────────────────
    if INBOUND_WEBHOOK_SECRET:
        secret = request.headers.get("X-Webhook-Secret", "")
        if secret != INBOUND_WEBHOOK_SECRET:
            return jsonify({"error": "unauthorized"}), 401

    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "JSON body required"}), 400

    lead_id = str(data.get("lead_id", "")).strip()
    from_email = data.get("from_email", "").strip()
    body = data.get("body", "").strip()

    if not lead_id or not body:
        return jsonify({"error": "lead_id and body are required"}), 400

    lead = get_lead(lead_id)
    if not lead:
        return jsonify({"error": "lead not found"}), 404

    product = get_product(lead.get("product_id"))
    if not product:
        return jsonify({"error": "product not found"}), 404

    product_id = str(product["_id"])
    product_name = product.get("name", "")
    product_description = product.get("description", "")
    price_cents = product.get("price_cents", 9900)
    seller_email = product.get("seller_email", "")

    email_doc = get_email_for_lead(lead_id)
    email_id = email_doc["_id"] if email_doc else ""
    if not from_email and email_doc:
        from_email = email_doc.get("guessed_email", "")

    analysis = reply_agent.analyze(body, product_name)
    intent = analysis.get("intent", "cold")
    next_action = analysis.get("next_action", "nurture")

    store_reply(lead_id, email_id, product_id, from_email, body, intent, next_action)

    response = {
        "lead_id": lead_id,
        "intent": intent,
        "next_action": next_action,
        "action_taken": "stored",
    }

    # Buying signal or objection → create Stripe checkout and send closing email
    if next_action in ("send_payment_link", "handle_objection"):
        checkout = stripe_handler.create_checkout_session(
            product_name=product_name,
            amount_cents=price_cents,
            product_id=product_id,
            lead_id=lead_id,
            lead_email=from_email,
        )

        checkout_url = checkout.get("url")
        if not checkout_url:
            update_lead_status(lead_id, "closing_failed")
            response["action_taken"] = "checkout_failed"
            response["detail"] = checkout.get("error", "could not create checkout session")
            return jsonify(response), 502

        if next_action == "handle_objection":
            message = closer_agent.handle_objection(
                lead, product_name, product_description, body, checkout_url
            )
        else:
            message = closer_agent.generate_closing_message(
                lead, product_name, product_description, checkout_url
            )

        delivery = {"sent": False, "error": "no recipient email"}
        if from_email:
            delivery = send_email(
                from_email,
                message.get("subject", ""),
                message.get("body", ""),
                from_email=seller_email,
            )

        update_lead_status(lead_id, "closing_sent")
        response.update({
            "action_taken": "closing_sent",
            "checkout_url": checkout_url,
            "delivery": delivery,
        })
        return jsonify(response), 200

    # Non-buying intents
    status_map = {
        "do_not_contact": "do_not_contact",
        "nurture": "nurture",
        "send_more_info": "info_requested",
    }
    update_lead_status(lead_id, status_map.get(next_action, "replied"))
    return jsonify(response), 200


# ── Payment pages ─────────────────────────────────────────────
@app.route("/payment-success", methods=["GET"])
def payment_success():
    session_id = request.args.get("session_id", "")
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>Payment successful</title>"
        "<style>"
        "*, *::before, *::after{box-sizing:border-box;margin:0;padding:0}"
        "body{font-family:system-ui,sans-serif;background:#0d1117;color:#e6edf3;"
        "display:flex;align-items:center;justify-content:center;min-height:100vh;padding:1rem;text-align:center}"
        ".box{max-width:480px;width:100%;background:#161b22;border:1px solid #30363d;"
        "border-radius:12px;padding:2.5rem 2rem}"
        "h1{color:#3fb950;margin-bottom:.75rem}"
        "p{color:#8b949e;line-height:1.6;margin-bottom:.5rem}"
        ".ref{margin-top:1.5rem;font-size:.8rem;color:#484f58}"
        "</style></head>"
        "<body><div class='box'>"
        "<h1>Payment successful 🎉</h1>"
        "<p>Thank you for your purchase!</p>"
        "<p>Your license key has been emailed to you.</p>"
        f"<p class='ref'>Reference: {session_id}</p>"
        "</div></body></html>"
    ), 200


@app.route("/payment-cancelled", methods=["GET"])
def payment_cancelled():
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>Payment cancelled</title>"
        "<style>"
        "*, *::before, *::after{box-sizing:border-box;margin:0;padding:0}"
        "body{font-family:system-ui,sans-serif;background:#0d1117;color:#e6edf3;"
        "display:flex;align-items:center;justify-content:center;min-height:100vh;padding:1rem;text-align:center}"
        ".box{max-width:480px;width:100%;background:#161b22;border:1px solid #30363d;"
        "border-radius:12px;padding:2.5rem 2rem}"
        "h1{color:#f85149;margin-bottom:.75rem}"
        "p{color:#8b949e;line-height:1.6}"
        "</style></head>"
        "<body><div class='box'>"
        "<h1>Payment cancelled</h1>"
        "<p>You have not been charged.<br>"
        "You can return to the checkout link any time to complete your purchase.</p>"
        "</div></body></html>"
    ), 200


@app.route("/webhook", methods=["POST"])
def webhook():
    payload = request.get_data(as_text=True)
    sig_header = request.headers.get("Stripe-Signature", "")
    result, status_code = stripe_handler.handle_webhook(payload, sig_header)
    return jsonify(result), status_code


@app.route("/verify-key", methods=["POST"])
def verify_key_endpoint():
    data = request.get_json()
    if not data:
        return jsonify({"valid": False, "error": "JSON body required"}), 400

    key = data.get("key", "").strip()
    if not key:
        return jsonify({"valid": False, "error": "key is required"}), 400

    result = verify_license_key(key)
    if result is None:
        return jsonify({"valid": False, "error": "invalid or revoked key"}), 200
    return jsonify(result), 200


# ── Dashboard stats API ───────────────────────────────────────
@app.route("/api/stats", methods=["GET"])
@login_required
def api_stats():
    user_id = session["user_id"]
    product_id = request.args.get("product_id", "").strip()

    if product_id:
        product = get_product(product_id)
        if not product or product.get("user_id") != user_id:
            return jsonify({"error": "product not found"}), 404
        stats = get_pipeline_stats(product_id)
        return jsonify({"product_id": product_id, **stats}), 200

    latest = get_latest_product_for_user(user_id)
    if not latest:
        return jsonify({
            "product_id": None,
            "total_leads": 0,
            "emails_sent": 0,
            "emails_draft": 0,
            "replies": 0,
            "hot": 0,
            "warm": 0,
            "cold": 0,
            "unsubscribes": 0,
            "payments": 0,
            "leads": [],
            "license_keys": [],
        })

    stats = get_pipeline_stats(latest["_id"])
    return jsonify({"product_id": latest["_id"], **stats}), 200


@app.route("/api/products", methods=["GET"])
@login_required
def api_products():
    products = get_products_for_user(session["user_id"])
    return jsonify(products), 200


@app.route("/widget/verify", methods=["POST"])
def widget_verify():
    data = request.get_json()
    if not data:
        return jsonify({"valid": False, "error": "JSON body required"}), 400
    key = data.get("key", "").strip()
    if not key:
        return jsonify({"valid": False, "error": "key is required"}), 400
    result = verify_license_key(key)
    if result is None:
        return jsonify({"valid": False}), 200
    return jsonify(result), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)


@app.route("/api/internal/store-lead-email", methods=["POST"])
def internal_store_lead_email():
    """Internal endpoint called by Band OutreachAgent to persist emails."""
    data = request.get_json()
    if not data:
        return jsonify({"error": "JSON required"}), 400

    product_id = data.get("product_id", "")
    lead_data = data.get("lead", {})
    subject = data.get("subject", "")
    body = data.get("body", "")
    guessed_email = data.get("guessed_email", "")

    if not product_id or not lead_data:
        return jsonify({"error": "product_id and lead required"}), 400

    stored_lead = store_lead(product_id, lead_data)
    lead_id = str(stored_lead["_id"])

    store_email(lead_id, product_id, guessed_email, subject, body)
    update_lead_status(lead_id, "outreach_drafted")

    return jsonify({"ok": True, "lead_id": lead_id}), 200

# ── Conversational onboard routes ─────────────────────────────────────────────

DISCOVERY_SYSTEM_PROMPT = """You are an onboarding assistant for an autonomous AI sales platform.
Your job is to gather information about the user's product through friendly conversation.
Ask ONE question at a time. You need to collect:
1. Product name and what it does
2. Target audience (who buys it)
3. Sector/industry
4. Key benefit or unique value
5. Preferred style/tone for marketing (professional, casual, fun, etc.)

Once you have all 5 pieces of information, respond with a JSON object like this (and ONLY this JSON, no other text):
{
  "complete": true,
  "reply": "Great! I have everything I need. Let me set up your pipeline...",
  "recommendation": {
    "price": 49,
    "reasoning": "Based on your SaaS tool targeting developers, $49/mo is a competitive entry price.",
    "summary": {
      "product_name": "...",
      "target_audience": "...",
      "sector": "...",
      "key_benefit": "...",
      "style": "..."
    }
  }
}

Until you have all info, respond with plain JSON like:
{"complete": false, "reply": "Your next question here"}

Always respond with valid JSON only. No markdown, no code blocks."""


@app.route("/onboard/chat", methods=["POST"])
@login_required
def onboard_chat():
    data = request.get_json()
    if not data:
        return jsonify({"error": "JSON required"}), 400

    messages = data.get("messages", [])
    if not messages:
        return jsonify({"error": "messages required"}), 400

    try:
        from openai import OpenAI
        from backend.config import FEATHERLESS_API_KEY, FEATHERLESS_BASE_URL, LLM_MODEL

        client = OpenAI(
            api_key=FEATHERLESS_API_KEY,
            base_url=FEATHERLESS_BASE_URL,
        )

        response = client.chat.completions.create(
            model=LLM_MODEL,
            messages=[
                {"role": "system", "content": DISCOVERY_SYSTEM_PROMPT},
                *messages,
            ],
            temperature=0.7,
            max_tokens=800,
        )

        content = response.choices[0].message.content.strip()

        # Strip markdown code fences if present
        if content.startswith("```"):
            lines = content.split("\n")
            content = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])

        import json as _json
        parsed = _json.loads(content)
        return jsonify(parsed), 200

    except Exception as e:
        app.logger.exception("onboard_chat failed")
        return jsonify({"error": str(e)}), 500


SITE_GEN_SYSTEM_PROMPT = """You are an expert web developer. Generate a complete, beautiful, single-page HTML product landing page.
The page must include:
- A hero section with product name, tagline, and a "Buy Now" button
- A features/benefits section
- A pricing section showing the price
- A footer
- The "Buy Now" button should have id="buy-now-btn"
- Modern, clean design with CSS included inline in a <style> tag
- No external dependencies except Google Fonts (optional)
- Fully self-contained single HTML file

Return ONLY the raw HTML. No markdown, no explanation, no code fences."""


@app.route("/onboard/generate-site", methods=["POST"])
@login_required
def onboard_generate_site():
    data = request.get_json()
    if not data:
        return jsonify({"error": "JSON required"}), 400

    summary = data.get("summary", {})
    product_name = data.get("product_name", summary.get("product_name", "Product"))
    price = data.get("price", 49)

    user_prompt = f"""Create a landing page for:
Product: {product_name}
Target audience: {summary.get('target_audience', 'professionals')}
Sector: {summary.get('sector', 'technology')}
Key benefit: {summary.get('key_benefit', 'saves time')}
Style: {summary.get('style', 'professional')}
Price: ${price}

Make it look premium and conversion-optimized."""

    try:
        from openai import OpenAI
        from backend.config import FEATHERLESS_API_KEY, FEATHERLESS_BASE_URL, LLM_MODEL

        client = OpenAI(
            api_key=FEATHERLESS_API_KEY,
            base_url=FEATHERLESS_BASE_URL,
        )

        response = client.chat.completions.create(
            model=LLM_MODEL,
            messages=[
                {"role": "system", "content": SITE_GEN_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.7,
            max_tokens=4000,
        )

        html = response.choices[0].message.content.strip()

        # Strip markdown code fences
        if html.startswith("```"):
            lines = html.split("\n")
            html = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])

        return jsonify({"html": html}), 200

    except Exception as e:
        app.logger.exception("generate_site failed")
        return jsonify({"error": str(e)}), 500


SITE_REFINE_SYSTEM_PROMPT = """You are an expert web developer. The user will give you an existing HTML page and an instruction to modify it.
Apply the instruction and return the COMPLETE updated HTML file.
Return ONLY the raw HTML. No markdown, no explanation, no code fences."""


@app.route("/onboard/refine-site", methods=["POST"])
@login_required
def onboard_refine_site():
    data = request.get_json()
    if not data:
        return jsonify({"error": "JSON required"}), 400

    html = data.get("html", "")
    instruction = data.get("instruction", "")

    if not html or not instruction:
        return jsonify({"error": "html and instruction required"}), 400

    try:
        from openai import OpenAI
        from backend.config import FEATHERLESS_API_KEY, FEATHERLESS_BASE_URL, LLM_MODEL

        client = OpenAI(
            api_key=FEATHERLESS_API_KEY,
            base_url=FEATHERLESS_BASE_URL,
        )

        response = client.chat.completions.create(
            model=LLM_MODEL,
            messages=[
                {"role": "system", "content": SITE_REFINE_SYSTEM_PROMPT},
                {"role": "user", "content": f"Instruction: {instruction}\n\nHTML:\n{html}"},
            ],
            temperature=0.5,
            max_tokens=4000,
        )

        refined = response.choices[0].message.content.strip()

        if refined.startswith("```"):
            lines = refined.split("\n")
            refined = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])

        return jsonify({"html": refined}), 200

    except Exception as e:
        app.logger.exception("refine_site failed")
        return jsonify({"error": str(e)}), 500
