import stripe
from backend.config import STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET, APP_URL
from backend.models import (
    create_checkout_session,
    update_checkout_session_status,
    store_license_key,
    get_checkout_session,
    get_product,
)
from backend.email_sender import send_email

stripe.api_key = STRIPE_SECRET_KEY


class StripeHandler:
    def create_checkout_session(self, product_name, amount_cents, product_id, lead_id, lead_email):
        try:
            session = stripe.checkout.Session.create(
                payment_method_types=["card"],
                line_items=[{
                    "price_data": {
                        "currency": "usd",
                        "product_data": {
                            "name": product_name,
                        },
                        "unit_amount": amount_cents,
                    },
                    "quantity": 1,
                }],
                mode="payment",
                customer_email=lead_email,
                success_url=f"{APP_URL}/payment-success?session_id={{CHECKOUT_SESSION_ID}}",
                cancel_url=f"{APP_URL}/payment-cancelled",
                metadata={
                    "product_id": product_id,
                    "lead_id": lead_id,
                },
            )

            create_checkout_session(
                session_id=session.id,
                product_id=product_id,
                lead_id=lead_id,
                amount_cents=amount_cents,
                stripe_session_id=session.id,
            )

            return {"url": session.url, "session_id": session.id}
        except stripe.error.StripeError as e:
            return {"error": str(e)}

    def handle_webhook(self, payload, sig_header):
        try:
            event = stripe.Webhook.construct_event(
                payload, sig_header, STRIPE_WEBHOOK_SECRET
            )
        except ValueError:
            return {"status": "invalid_payload"}, 400
        except stripe.error.SignatureVerificationError:
            return {"status": "invalid_signature"}, 400

        if event["type"] == "checkout.session.completed":
            session = event["data"]["object"]
            session_id = session["id"]
            customer_email = session.get("customer_email", "")
            metadata = session.get("metadata", {})
            product_id = metadata.get("product_id", "")
            lead_id = metadata.get("lead_id", "")

            existing = get_checkout_session(session_id)
            if not existing:
                return {"status": "session_not_found"}, 404

            update_checkout_session_status(session_id, "completed")

            license_doc = store_license_key(
                product_id=product_id,
                lead_id=lead_id,
                email=customer_email,
            )

            # Email the license key to the buyer
            try:
                product = get_product(product_id)
                product_name = product["name"] if product else "your product"
                send_email(
                    customer_email,
                    f"Your license key for {product_name}",
                    (
                        f"Hi,\n\n"
                        f"Thank you for your purchase!\n\n"
                        f"Your license key is:\n\n"
                        f"  {license_doc['key']}\n\n"
                        f"Keep this safe — you'll need it to activate {product_name}.\n\n"
                        f"Thanks,\nThe Team"
                    ),
                )
            except Exception as e:
                print(f"[webhook] license key email failed: {e}")

            return {
                "status": "ok",
                "license_key": license_doc["key"],
            }, 200

        return {"status": "unhandled_event"}, 200

    def generate_license_key(self, product_id, lead_id, email):
        return store_license_key(product_id, lead_id, email)
