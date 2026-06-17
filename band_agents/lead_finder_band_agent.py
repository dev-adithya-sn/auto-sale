"""
Agent 2: LeadFinder Agent (Band-connected)

Listens for icp_ready events from ICP Agent.
Finds leads via Reddit/DuckDuckGo scraping.
Finds email patterns via EmailFinder.
Sends lead list to Outreach agent via Band room.

Message IN:
  { "event": "icp_ready", "product_id": ..., "icp": {...}, ... }

Message OUT:
  {
    "event": "leads_ready",
    "product_id": "...",
    "product_name": "...",
    "product_description": "...",
    "seller_email": "...",
    "leads": [
      {
        "name": "...",
        "company": "...",
        "title": "...",
        "platform_found": "...",
        "guessed_email": "..."
      },
      ...
    ]
  }
"""
import logging
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from band_agents.base_band_agent import BaseBandAgent
from agents.lead_finder import LeadFinderAgent
from agents.email_finder import EmailFinderAgent

logger = logging.getLogger(__name__)

MAX_LEADS = 10


class LeadFinderBandAgent(BaseBandAgent):
    agent_config_name = "lead_finder_agent"

    def __init__(self):
        super().__init__()
        self._lead_finder = LeadFinderAgent()
        self._email_finder = EmailFinderAgent()

    async def handle_message(self, payload, tools, room_id):
        event = payload.get("event")

        if event != "icp_ready":
            return

        product_id = payload.get("product_id", "")
        product_name = payload.get("product_name", "")
        product_description = payload.get("product_description", "")
        seller_email = payload.get("seller_email", "")
        icp = payload.get("icp", {})

        await self.send_text(tools, room_id, f"🔎 LeadFinder: Searching for leads for **{product_name}**...")

        # Find leads
        try:
            raw_leads = self._lead_finder.search(icp, max_leads=MAX_LEADS)
        except Exception as e:
            logger.exception("Lead search failed")
            await self.send_text(tools, room_id, f"❌ LeadFinder: search failed — {e}")
            return

        # Enrich each lead with guessed email
        enriched_leads = []
        for lead in raw_leads:
            name = lead.get("name", "")
            company = lead.get("company", "")
            try:
                guessed_email = self._email_finder.find(name, company)
            except Exception:
                guessed_email = ""
            lead["guessed_email"] = guessed_email
            enriched_leads.append(lead)

        await self.send_text(
            tools, room_id,
            f"✅ LeadFinder: Found {len(enriched_leads)} leads.\n"
            f"  Passing to Outreach Agent..."
        )

        await self.send(tools, room_id, {
            "event": "leads_ready",
            "product_id": product_id,
            "product_name": product_name,
            "product_description": product_description,
            "seller_email": seller_email,
            "leads": enriched_leads,
        })


if __name__ == "__main__":
    LeadFinderBandAgent.run_agent()
