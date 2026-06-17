import os
import logging
import requests
from agents.base_agent import BaseAgent

logger = logging.getLogger(__name__)

HUNTER_API_KEY = os.getenv("HUNTER_API_KEY", "")
HUNTER_BASE_URL = "https://api.hunter.io/v2"


class EmailFinderAgent(BaseAgent):

    def find(self, name: str, company: str) -> str:
        """
        Try Hunter.io first. Fall back to pattern guessing if Hunter fails or key missing.
        """
        if HUNTER_API_KEY and name and company:
            email = self._hunter_find(name, company)
            if email:
                return email

        return self._pattern_guess(name, company)

    def _hunter_find(self, name: str, company: str) -> str:
        """Use Hunter.io Email Finder API to find a verified email."""
        names = name.strip().split()
        first_name = names[0] if names else ""
        last_name = names[-1] if len(names) > 1 else ""

        # Try domain lookup first to get company domain
        domain = self._guess_domain(company)

        try:
            resp = requests.get(
                f"{HUNTER_BASE_URL}/email-finder",
                params={
                    "domain": domain,
                    "first_name": first_name,
                    "last_name": last_name,
                    "api_key": HUNTER_API_KEY,
                },
                timeout=10,
            )
            if resp.status_code == 200:
                data = resp.json()
                email = data.get("data", {}).get("email", "")
                score = data.get("data", {}).get("score", 0)
                if email and score > 20:
                    logger.info(f"Hunter found: {email} (score={score})")
                    return email
            elif resp.status_code == 429:
                logger.warning("Hunter.io rate limit hit")
            else:
                logger.debug(f"Hunter returned {resp.status_code} for {name} at {company}")
        except Exception as e:
            logger.warning(f"Hunter.io request failed: {e}")

        return ""

    def _guess_domain(self, company: str) -> str:
        clean = company.lower().strip()
        # Strip subreddit prefix (leads from Reddit have company = r/something)
        if clean.startswith("r/"):
            clean = clean[2:]
        clean = clean.replace(" ", "")
        for suffix in [",", "inc.", "llc", "corp.", "ltd.", "co."]:
            clean = clean.replace(suffix, "")
        clean = clean.strip()
        if "." in clean:
            return clean
        return f"{clean}.com"

    def _pattern_guess(self, name: str, company: str) -> str:
        """Fallback: guess email from name + company domain."""
        if not name or not company:
            domain = self._guess_domain(company) if company else "unknown.com"
            return f"{name.lower().replace(' ', '.')}@{domain}" if name else ""

        domain = self._guess_domain(company)
        names = name.strip().split()
        if len(names) >= 2:
            first = names[0].lower()
            last = names[-1].lower()
            return f"{first}.{last}@{domain}"
        return f"{names[0].lower()}@{domain}" if names else ""
