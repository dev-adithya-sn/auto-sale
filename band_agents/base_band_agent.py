import asyncio
import json
import logging
import re

from band import Agent
from band.core.simple_adapter import SimpleAdapter
from band.core.protocols import AgentToolsProtocol
from band.config import load_agent_config

logger = logging.getLogger(__name__)


class BaseBandAgent(SimpleAdapter[list]):
    agent_config_name: str

    def __init__(self):
        super().__init__(history_converter=None)

    def _get_mentions(self, tools):
        result = []
        for p in tools.participants:
            handle = p["handle"] if isinstance(p, dict) else getattr(p, "handle", None)
            if not handle:
                continue
            agent_handle = f"srivatsunaga8/{self.agent_config_name.replace('_', '-')}"
            if handle == agent_handle:
                continue
            result.append(handle)
        return result

    async def on_message(self, msg, tools, history, participants_msg=None, contacts_msg=None, *, is_session_bootstrap=False, room_id):
        logger.info(f"[{self.agent_config_name}] bootstrap={is_session_bootstrap} content={msg.content[:60] if msg.content else None}")
        if is_session_bootstrap:
            return
        content = msg.content or ""
        sender = msg.sender_name or "unknown"
        content = re.sub(r"^(@\[\[[^\]]+\]\]\s*)+", "", content).strip()
        content = re.sub(r"^@\S+\s*", "", content).strip()
        logger.info(f"[{self.agent_config_name}] from {sender}: {content[:80]}")
        try:
            payload = json.loads(content)
        except (json.JSONDecodeError, TypeError):
            payload = {"text": content, "sender": sender}
        await self.handle_message(payload, tools, room_id)

    async def handle_message(self, payload, tools, room_id):
        raise NotImplementedError

    async def send(self, tools, room_id, data):
        mentions = self._get_mentions(tools)
        await tools.send_message(content=json.dumps(data), mentions=mentions)

    async def send_text(self, tools, room_id, text):
        mentions = self._get_mentions(tools)
        await tools.send_message(content=text, mentions=mentions)

    @classmethod
    def run_agent(cls):
        from dotenv import load_dotenv
        load_dotenv()
        logging.basicConfig(level=logging.INFO)
        agent_id, api_key = load_agent_config(cls.agent_config_name)
        adapter = cls()
        agent = Agent.create(adapter=adapter, agent_id=agent_id, api_key=api_key)
        logger.info(f"[{cls.agent_config_name}] Running...")
        asyncio.run(agent.run())
