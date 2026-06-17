from agents.base_agent import BaseAgent


class EmailFinderAgent(BaseAgent):
    def find(self, name, company):
        if not name or not company:
            return self._fallback(name, company)

        company_domain = self._guess_domain(company)

        names = name.strip().split()
        if len(names) >= 2:
            first = names[0].lower()
            last = names[-1].lower()
            first_initial = first[0]
            last_initial = last[0]
        else:
            first = names[0].lower() if names else ""
            last = ""
            first_initial = first[0] if first else ""
            last_initial = ""

        patterns = []
        if first and last:
            patterns = [
                f"{first}.{last}@{company_domain}",
                f"{first}{last}@{company_domain}",
                f"{first_initial}{last}@{company_domain}",
                f"{first}@{company_domain}",
                f"{first}_{last}@{company_domain}",
                f"{first_initial}.{last}@{company_domain}",
                f"{first}{last_initial}@{company_domain}",
            ]
        else:
            patterns = [f"{first}@{company_domain}"]

        system = (
            "You are an email address expert. Given a person's name, company, and a list of possible email patterns, "
            "rank them and return the single most likely email address. "
            "Return ONLY a JSON object with keys: 'best_guess' (string) and 'ranked' (array of all patterns in order of likelihood)."
        )
        user = f"Name: {name}\nCompany: {company}\nDomain: {company_domain}\nPatterns: {', '.join(patterns)}"

        try:
            result = self.ask_gpt_json(system, user, temperature=0.3, max_tokens=500)
            return result.get("best_guess", patterns[0])
        except Exception:
            return patterns[0] if patterns else ""

    def _guess_domain(self, company):
        clean = company.lower().strip()
        clean = clean.replace(" ", "")
        clean = clean.replace(",", "")
        clean = clean.replace("inc.", "")
        clean = clean.replace("llc", "")
        clean = clean.replace("corp.", "")
        clean = clean.replace("ltd.", "")
        clean = clean.strip()
        if "." in clean:
            return clean
        return f"{clean}.com"

    def _fallback(self, name, company):
        domain = self._guess_domain(company) if company else "unknown.com"
        return f"{name.lower().replace(' ', '.')}@{domain}" if name else ""