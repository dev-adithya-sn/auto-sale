"""
Run all 3 Band agents concurrently in a single process.
Each agent maintains its own WebSocket connection to Band.

Usage:
    python run_band_agents.py

Or run individually for debugging:
    python -m band_agents.icp_band_agent
    python -m band_agents.lead_finder_band_agent
    python -m band_agents.outreach_band_agent
"""
import asyncio
import logging
import os

from dotenv import load_dotenv
from band import Agent
from band.config import load_agent_config

from band_agents.icp_band_agent import ICPBandAgent
from band_agents.lead_finder_band_agent import LeadFinderBandAgent
from band_agents.outreach_band_agent import OutreachBandAgent

load_dotenv()
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def run_all():
    agents_config = [
        ("icp_agent", ICPBandAgent()),
        ("lead_finder_agent", LeadFinderBandAgent()),
        ("outreach_agent", OutreachBandAgent()),
    ]

    runners = []
    for config_name, adapter in agents_config:
        agent_id, api_key = load_agent_config(config_name)
        agent = Agent.create(
            adapter=adapter,
            agent_id=agent_id,
            api_key=api_key,
        )
        runners.append(agent.run())
        logger.info(f"✅ Registered: {config_name}")

    logger.info("🚀 All 3 Band agents running. Press Ctrl+C to stop.")
    await asyncio.gather(*runners)


if __name__ == "__main__":
    asyncio.run(run_all())
