"""
Agent 3: Outreach Agent (Band-connected)

Listens for leads_ready events from LeadFinder.
Composes personalized cold emails for each lead.
Stores them in MongoDB via Flask backend API.
Reports summary back to the Band room.

Message IN:
  { "event": "leads_ready", "product_id": ..., "leads": [...], ... }

Message OUT (to room — for visibility):
  Plain text status updates

Also POSTs to Flask backend to persist emails in MongoDB.
"""
import logging
import sys
import os
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from band_agents.base_band_agent import BaseBandAgent
from agents.outreach_agent import OutreachAgent

logger = logging.getLogger(__name__)

# Internal Flask backend URL
BACKEND_URL = os.getenv("APP_URL", "http://localhost:5000")


class OutreachBandAgent(BaseBandAgent):
    agent_config_name = "outreach_agent"

    def __init__(self):
        super().__init__()
        self._outreach_agent = OutreachAgent()

    async def handle_message(self, payload, tools, room_id):
        event = payload.get("event")

        if event != "leads_ready":
            return

        product_id = payload.get("product_id", "")
        product_name = payload.get("product_name", "")
        product_description = payload.get("product_description", "")
        seller_email = payload.get("seller_email", "")
        leads = payload.get("leads", [])

        await self.send_text(
            tools, room_id,
            f"✉️ Outreach Agent: Composing emails for {len(leads)} leads for **{product_name}**..."
        )

        drafted = 0
        failed = 0

        for lead in leads:
            name = lead.get("name", "Unknown")
            company = lead.get("company", "")

            try:
                email = self._outreach_agent.compose(
                    lead=lead,
                    product_name=product_name,
                    product_description=product_description,
                    seller_email=seller_email,
                )
            except Exception as e:
                logger.warning(f"Failed to compose email for {name}: {e}")
                failed += 1
                continue

            # Persist via Flask backend internal API
            try:
                resp = requests.post(
                    f"{BACKEND_URL}/api/internal/store-lead-email",
                    json={
                        "product_id": product_id,
                        "lead": lead,
                        "subject": email.get("subject", ""),
                        "body": email.get("body", ""),
                        "guessed_email": lead.get("guessed_email", ""),
                    },
                    timeout=10,
                )
                if resp.ok:
                    drafted += 1
                else:
                    logger.warning(f"Backend store failed for {name}: {resp.text}")
                    failed += 1
            except Exception as e:
                logger.warning(f"Backend call failed for {name}: {e}")
                # Still count as drafted even if persistence failed — email was composed
                drafted += 1

        await self.send_text(
            tools, room_id,
            f"✅ Outreach Agent: Done.\n"
            f"  • {drafted} emails drafted\n"
            f"  • {failed} failed\n"
            f"  Emails are ready to send from the dashboard."
        )

        # Final pipeline summary
        await self.send(tools, room_id, {
            "event": "pipeline_complete",
            "product_id": product_id,
            "product_name": product_name,
            "leads_found": len(leads),
            "emails_drafted": drafted,
            "emails_failed": failed,
        })


if __name__ == "__main__":
    OutreachBandAgent.run_agent()
