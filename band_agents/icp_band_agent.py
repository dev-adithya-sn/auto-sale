import json
import logging
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from band_agents.base_band_agent import BaseBandAgent
from agents.icp_agent import ICPAgent

logger = logging.getLogger(__name__)


class ICPBandAgent(BaseBandAgent):
    agent_config_name = "icp_agent"

    def __init__(self):
        super().__init__()
        self._icp_agent = ICPAgent()

    async def handle_message(self, payload, tools, room_id):
        event = payload.get("event")

        if event != "product_onboarded":
            return

        product_id = payload.get("product_id", "")
        product_name = payload.get("product_name", "")
        product_description = payload.get("product_description", "")
        seller_email = payload.get("seller_email", "")
        price_cents = payload.get("price_cents", 9900)

        if not product_name or not product_description:
            await self.send_text(tools, room_id, "ICP Agent: missing product_name or product_description")
            return

        await self.send_text(tools, room_id, f"ICP Agent: Analyzing ideal customer for {product_name}...")

        try:
            icp = self._icp_agent.generate(product_name, product_description)
        except Exception as e:
            logger.exception("ICP generation failed")
            await self.send_text(tools, room_id, f"ICP Agent: generation failed - {e}")
            return

        icp.pop("raw_response", None)

        job_titles = icp.get("job_titles", [])
        platforms = icp.get("platforms", [])
        await self.send_text(
            tools, room_id,
            f"ICP Agent: Profile ready.\n"
            f"  Target titles: {', '.join(job_titles[:3])}\n"
            f"  Platforms: {', '.join(platforms[:3])}\n"
            f"  Passing to LeadFinder..."
        )

        await self.send(tools, room_id, {
            "event": "icp_ready",
            "product_id": product_id,
            "product_name": product_name,
            "product_description": product_description,
            "seller_email": seller_email,
            "price_cents": price_cents,
            "icp": icp,
        })


if __name__ == "__main__":
    ICPBandAgent.run_agent()
