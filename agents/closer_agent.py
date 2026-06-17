from agents.base_agent import BaseAgent


class CloserAgent(BaseAgent):
    def generate_closing_message(self, lead, product_name, product_description, checkout_url):
        system = (
            "You are an expert sales closer. You handle the final step of converting a prospect into a buyer. "
            "Write a brief, persuasive message that includes the payment link naturally. "
            "Respond ONLY with a JSON object containing 'subject' (string) and 'body' (string)."
        )
        user = f"""Write a closing email for:

Product: {product_name}
Product Description: {product_description}
Checkout URL: {checkout_url}

Lead:
- Name: {lead.get('name', 'there')}
- Company: {lead.get('company', '')}
- Title: {lead.get('title', '')}

Requirements:
- Friendly and confident tone
- Naturally insert the checkout link
- Make it clear what they get after purchase (instant license key delivery)
- Keep it under 100 words
- Return only JSON: {{"subject": "...", "body": "..."}}"""

        try:
            result = self.ask_gpt_json(system, user, temperature=0.8, max_tokens=600)
            return {
                "subject": result.get("subject", f"Here's your link for {product_name}"),
                "body": result.get("body", f"Here you go: {checkout_url}"),
            }
        except Exception:
            return {
                "subject": f"Here's your link for {product_name}",
                "body": f"Thanks for your interest in {product_name}! Here's your secure checkout link:\n\n{checkout_url}\n\nOnce paid, you'll receive your license key instantly.",
            }

    def handle_objection(self, lead, product_name, product_description, objection_text, checkout_url):
        system = (
            "You are an expert sales closer handling objections. Address the prospect's concern directly and try to close. "
            "Respond ONLY with a JSON object containing 'subject' (string) and 'body' (string)."
        )
        user = f"""Handle this objection for:

Product: {product_name} (${product_description})
Checkout URL: {checkout_url}

Lead: {lead.get('name', 'there')} at {lead.get('company', '')}
Their objection: {objection_text}

Requirements:
- Acknowledge their concern empathetically
- Address it with a specific counter-point or reassurance
- Include the checkout link naturally
- Keep under 120 words
- Return only JSON: {{"subject": "...", "body": "..."}}"""

        try:
            result = self.ask_gpt_json(system, user, temperature=0.8, max_tokens=600)
            return {
                "subject": result.get("subject", f"Re: {product_name}"),
                "body": result.get("body", f"I understand your concern. Here's the link if you change your mind: {checkout_url}"),
            }
        except Exception:
            return {
                "subject": f"Re: {product_name}",
                "body": f"I understand your concern. Here's the link if you decide to give it a try: {checkout_url}",
            }