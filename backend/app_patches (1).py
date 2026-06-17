# ─────────────────────────────────────────────────────────────────────────────
# PATCH 1: Add this import near the top of backend/app.py
#          (after the existing agent imports)
# ─────────────────────────────────────────────────────────────────────────────
from band_agents.trigger import trigger_band_pipeline


# ─────────────────────────────────────────────────────────────────────────────
# PATCH 2: In the /onboard POST route, after store_icp(product_id, icp),
#          ADD this block before the leads loop:
# ─────────────────────────────────────────────────────────────────────────────

    # ── Trigger Band agent pipeline ───────────────────────────────────────
    band_result = trigger_band_pipeline(
        product_id=str(product_id),
        product_name=name,
        product_description=description,
        seller_email=seller_email,
        price_cents=price_cents,
    )
    # Pipeline runs async via Band — existing sync fallback still runs below


# ─────────────────────────────────────────────────────────────────────────────
# PATCH 3: Add this NEW route to backend/app.py
#          Internal endpoint called by OutreachBandAgent to persist emails
# ─────────────────────────────────────────────────────────────────────────────

@app.route("/api/internal/store-lead-email", methods=["POST"])
def internal_store_lead_email():
    """
    Internal endpoint — called by the Band OutreachAgent to persist
    a composed email + lead into MongoDB. Not exposed externally.
    """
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

    # Store the lead
    stored_lead = store_lead(product_id, lead_data)
    lead_id = str(stored_lead["_id"])

    # Store the drafted email
    store_email(lead_id, product_id, guessed_email, subject, body)
    update_lead_status(lead_id, "outreach_drafted")

    return jsonify({"ok": True, "lead_id": lead_id}), 200
