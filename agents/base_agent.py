import json
import os
import itertools
from openai import OpenAI
from backend.config import FEATHERLESS_BASE_URL, LLM_MODEL

_keys = [k for k in [
    os.getenv("FEATHERLESS_API_KEY", ""),
    os.getenv("FEATHERLESS_API_KEY_2", ""),
    os.getenv("FEATHERLESS_API_KEY_3", ""),
] if k]
_key_cycle = itertools.cycle(_keys)


class BaseAgent:
    def __init__(self):
        self.client = OpenAI(
            api_key=next(_key_cycle),
            base_url=FEATHERLESS_BASE_URL,
        )
        self.model = LLM_MODEL

    def ask_gpt(self, system_prompt, user_prompt, temperature=0.7, max_tokens=2000):
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return response.choices[0].message.content

    def ask_gpt_json(self, system_prompt, user_prompt, temperature=0.7, max_tokens=2000):
        content = self.ask_gpt(system_prompt, user_prompt, temperature, max_tokens)
        content = content.strip()
        if content.startswith("```"):
            lines = content.split("\n")
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines[-1].strip() == "```":
                lines = lines[:-1]
            content = "\n".join(lines)
        return json.loads(content)