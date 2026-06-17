from agents.base_agent import BaseAgent


class OutreachAgent(BaseAgent):
    def compose(self, lead, product_name, product_description, seller_email):
        system = (
            "You are an expert cold outreach copywriter for B2B sales. "
            "Write emails that are brief, personal, and value-focused — never spammy or generic. "
            "The email should sound like it was written by a real person, not a marketing template. "
            "Respond ONLY with a JSON object containing 'subject' (string) and 'body' (string)."
        )
        user = f"""Write a cold outreach email for the following:

Product: {product_name}
Product Description: {product_description}
Seller Email: {seller_email}

Lead Info:
- Name: {lead.get('name', 'Unknown')}
- Company: {lead.get('company', 'Unknown')}
- Title: {lead.get('title', 'Unknown')}
- Found on: {lead.get('platform_found', 'web')}

Requirements:
- Keep it under 150 words
- Mention something specific about their role or company
- Explain the product's value in 1-2 sentences
- End with a soft CTA (not pushy)
- Sound like a human, not a robot
- Use the seller email as the from address context

Return ONLY: {{"subject": "...", "body": "..."}}"""

        try:
            result = self.ask_gpt_json(system, user, temperature=0.8, max_tokens=800)
            return {
                "subject": result.get("subject", f"Quick question about {product_name}"),
                "body": result.get("body", ""),
            }
        except Exception:
            return {
                "subject": f"Quick question about {product_name}",
                "body": f"Hi {lead.get('name', 'there')},\n\nI noticed your work at {lead.get('company', 'your company')} and thought {product_name} might be relevant.\n\n{product_description}\n\nWould you be open to a quick look?\n\nBest,\n{seller_email}",
            }