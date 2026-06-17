"""
Band pipeline trigger.

Called by the Flask /onboard route after product creation.
Posts a "product_onboarded" event into the Band room via the Band REST API.

We post using the LEAD FINDER agent's credentials (not ICP), so that the
message can @mention the ICP agent without triggering the
"cannot_mention_self" validation error (an agent cannot mention itself).

The ICP agent receives the mention, runs ICP analysis, and the rest of the
pipeline (LeadFinder -> Outreach) proceeds as normal.
"""
import os
import json
import logging
import requests

logger = logging.getLogger(__name__)

BAND_REST_URL = os.getenv("BAND_REST_URL", "https://app.band.ai")
BAND_ROOM_ID = os.getenv("BAND_ROOM_ID", "")

# We post as the Lead Finder agent so it can mention the ICP agent
POSTER_API_KEY = os.getenv("BAND_LEAD_FINDER_AGENT_API_KEY", "")
POSTER_ID = os.getenv("BAND_LEAD_FINDER_AGENT_ID", "")

# The ICP agent we want to wake up
ICP_AGENT_ID = os.getenv("BAND_ICP_AGENT_ID", "")
ICP_AGENT_HANDLE = os.getenv("BAND_ICP_AGENT_HANDLE", "srivatsunaga8/icp-agent")


def trigger_band_pipeline(
    product_id: str,
    product_name: str,
    product_description: str,
    seller_email: str,
    price_cents: int = 9900,
) -> dict:
    if not BAND_ROOM_ID or not POSTER_API_KEY or not ICP_AGENT_ID:
        logger.warning(
            "Band not configured (need BAND_ROOM_ID, "
            "BAND_LEAD_FINDER_AGENT_API_KEY, BAND_ICP_AGENT_ID). "
            "Skipping pipeline trigger."
        )
        return {"ok": False, "error": "Band not configured"}

    event_payload = json.dumps({
        "event": "product_onboarded",
        "product_id": str(product_id),
        "product_name": product_name,
        "product_description": product_description,
        "seller_email": seller_email,
        "price_cents": price_cents,
    })

    # Prepend an @mention of the ICP agent so Band routes it there.
    content = f"@[[{ICP_AGENT_ID}]] {event_payload}"

    body = {
        "message": {
            "content": content,
            "mentions": [
                {"id": ICP_AGENT_ID, "handle": ICP_AGENT_HANDLE}
            ],
        }
    }

    try:
        resp = requests.post(
            f"{BAND_REST_URL}/api/v1/agent/chats/{BAND_ROOM_ID}/messages",
            json=body,
            headers={
                "X-API-Key": POSTER_API_KEY,
                "Content-Type": "application/json",
            },
            timeout=10,
        )
        if resp.ok:
            print(f"✅ Band pipeline triggered for product {product_id}", flush=True)
            logger.info(f"Band pipeline triggered for product {product_id}")
            return {"ok": True}
        else:
            print(f"❌ Band trigger failed: {resp.status_code} {resp.text}", flush=True)
            logger.warning(f"Band trigger failed: {resp.status_code} {resp.text}")
    except Exception as e:
        logger.exception("Band trigger exception")
        return {"ok": False, "error": str(e)}
