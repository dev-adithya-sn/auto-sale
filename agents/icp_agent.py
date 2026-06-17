from agents.base_agent import BaseAgent


class ICPAgent(BaseAgent):
    def generate(self, product_name, product_description):
        system_prompt = (
            "You are an expert B2B sales strategist specializing in Ideal Customer Profile (ICP) analysis. "
            "Your job is to identify exactly who would buy a digital product and where to find them online. "
            "Respond ONLY with valid JSON. No markdown, no explanation outside the JSON."
        )
        user_prompt = f"""Analyze this digital product and generate an Ideal Customer Profile.

Product Name: {product_name}
Product Description: {product_description}

Return a JSON object with these keys:
- "job_titles": array of 5-8 specific job titles of people who would buy this (be specific, not generic like "manager")
- "platforms": array of 3-5 online platforms where these buyers hang out (LinkedIn, Twitter/X, Reddit, niche forums, GitHub, ProductHunt, IndieHackers, etc.)
- "pain_points": array of 3-5 specific pain points this product solves
- "buyer_personas": array of 2-3 objects, each with "title" (persona name), "description" (1-2 sentences), and "where_to_find" (specific search query to find them)

Output only the JSON object."""

        raw = self.ask_gpt(system_prompt, user_prompt, temperature=0.7, max_tokens=1500)
        try:
            result = self.ask_gpt_json(system_prompt, user_prompt, temperature=0.7, max_tokens=1500)
        except Exception:
            result = {
                "job_titles": [],
                "platforms": [],
                "pain_points": [],
                "buyer_personas": [],
            }
        result["raw_response"] = raw
        return result