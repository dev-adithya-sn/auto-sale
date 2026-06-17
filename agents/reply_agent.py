from agents.base_agent import BaseAgent


class ReplyAgent(BaseAgent):
    def analyze(self, reply_body, product_name):
        system = (
            "You are an expert sales reply classifier. Given an email reply from a prospect, "
            "classify their buying intent and decide the next action. "
            "Respond ONLY with a valid JSON object containing 'intent' and 'next_action'."
        )

        user = f"""Analyze this prospect's reply regarding the product "{product_name}":

Reply:
{reply_body}

Classify the intent as one of:
- "hot": wants to buy, asks for payment link, shows strong interest
- "warm": interested, asking questions, wants more info or a demo
- "cold": not interested right now, maybe later, polite no
- "unsubscribe": wants to stop receiving emails, explicit opt-out

For next_action, choose one of:
- "send_payment_link": they want to buy, send Stripe checkout
- "send_more_info": they want details, answer their questions
- "nurture": maybe later, follow up in a few weeks
- "do_not_contact": they unsubscribed, mark as do not contact
- "handle_objection": they raised a specific objection (price, timing, competitor)

Return ONLY: {{"intent": "...", "next_action": "..."}}"""

        try:
            result = self.ask_gpt_json(system, user, temperature=0.3, max_tokens=200)
            return {
                "intent": result.get("intent", "cold"),
                "next_action": result.get("next_action", "nurture"),
            }
        except Exception:
            return {"intent": "cold", "next_action": "nurture"}