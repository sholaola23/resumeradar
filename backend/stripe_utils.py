"""
ResumeRadar -- Stripe Checkout Utilities
Handles payment session creation and verification for the CV Builder.
"""

import os


def load_stripe():
    """The Stripe library, with its key set. Imported on first use, because it
    adds about 37MB to each web worker and payments are switched off."""
    import stripe
    stripe.api_key = os.getenv("STRIPE_SECRET_KEY")
    return stripe


def create_checkout_session(cv_token, template, success_url, cancel_url, delivery_email=None, format_choice="both", tier="standard"):
    """
    Create a Stripe Checkout session for a CV download.
    tier "standard" = £2 polish (STRIPE_PRICE_ID); "pro" = £5 Pro Review
    (STRIPE_PRICE_ID_PRO) — tier is resolved server-side from the CV token.

    Args:
        cv_token: UUID token identifying the generated CV in Redis
        template: chosen PDF template name (classic/modern/minimal)
        success_url: URL to redirect after successful payment
        cancel_url: URL to redirect if user cancels
        delivery_email: optional email to send PDF copy to (stored in metadata)
        format_choice: download format ("pdf", "docx", or "both")

    Returns:
        dict with session_id and checkout_url, or error
    """
    price_id = os.getenv("STRIPE_PRICE_ID_PRO") if tier == "pro" else os.getenv("STRIPE_PRICE_ID")
    if not price_id:
        return {"error": "Payment service not configured."}

    stripe = load_stripe()
    try:
        metadata = {
            "cv_token": cv_token,
            "template": template,
            "format": format_choice,
            "tier": tier,
        }
        if delivery_email:
            metadata["delivery_email"] = delivery_email

        session = stripe.checkout.Session.create(
            line_items=[{
                "price": price_id,
                "quantity": 1,
            }],
            mode="payment",
            success_url=success_url,
            cancel_url=cancel_url,
            metadata=metadata,
            # Copy metadata onto the PaymentIntent (and its Charge) so
            # charge.refunded / charge.dispute.created events can resolve
            # the cv_token without an extra API call.
            payment_intent_data={"metadata": metadata},
        )
        return {
            "session_id": session.id,
            "checkout_url": session.url,
        }
    except stripe.error.StripeError as e:
        print(f"Stripe checkout error: {str(e)}")
        return {"error": "Could not create payment session. Please try again."}


def verify_checkout_payment(session_id, expected_token):
    """
    Verify that a Stripe Checkout session was paid and matches the expected CV token.

    Args:
        session_id: Stripe Checkout session ID
        expected_token: the CV token we expect in the session metadata

    Returns:
        dict with verified=True/False and template choice
    """
    stripe = load_stripe()
    try:
        session = stripe.checkout.Session.retrieve(session_id)

        if session.payment_status != "paid":
            return {"verified": False, "reason": "Payment not completed."}

        token_in_metadata = session.metadata.get("cv_token", "")
        if token_in_metadata != expected_token:
            return {"verified": False, "reason": "Token mismatch."}

        return {
            "verified": True,
            "template": session.metadata.get("template", "classic"),
            "delivery_email": session.metadata.get("delivery_email", ""),
            "format": session.metadata.get("format", ""),
        }
    except stripe.error.StripeError as e:
        print(f"Stripe verify error: {str(e)}")
        return {"verified": False, "reason": "Could not verify payment."}


def create_bundle_checkout_session(plan, bundle_token, delivery_email, success_url, cancel_url):
    """
    Create a Stripe Checkout session for a bundle purchase.

    Args:
        plan: "jobhunt" or "sprint"
        bundle_token: pre-generated server-side token (stored in metadata, NOT returned to client)
        delivery_email: buyer's email (required for bundles)
        success_url: redirect after successful payment
        cancel_url: redirect if user cancels

    Returns:
        dict with session_id and checkout_url, or error
    """
    # Map plan to env var price IDs
    price_map = {
        "jobhunt": os.getenv("STRIPE_PRICE_ID_JOBHUNT"),
        "sprint": os.getenv("STRIPE_PRICE_ID_SPRINT"),
    }
    price_id = price_map.get(plan)
    if not price_id:
        return {"error": f"Bundle plan '{plan}' not configured."}

    stripe = load_stripe()
    try:
        metadata = {
            "bundle_token": bundle_token,
            "plan": plan,
            "delivery_email": delivery_email,
            "product_type": "bundle",  # distinguishes from single CV purchase in webhook
        }

        session = stripe.checkout.Session.create(
            line_items=[{
                "price": price_id,
                "quantity": 1,
            }],
            mode="payment",
            success_url=success_url,
            cancel_url=cancel_url,
            customer_email=delivery_email,
            metadata=metadata,
            # Copy metadata onto the PaymentIntent (and its Charge) so
            # refund/dispute events can resolve the bundle_token directly.
            payment_intent_data={"metadata": metadata},
        )
        return {
            "session_id": session.id,
            "checkout_url": session.url,
        }
    except stripe.error.StripeError as e:
        print(f"Stripe bundle checkout error: {str(e)}")
        return {"error": "Could not create payment session. Please try again."}


def verify_bundle_payment(session_id):
    """
    Verify a Stripe Checkout session for bundle payment.
    Returns bundle metadata if paid.

    Args:
        session_id: Stripe Checkout session ID

    Returns:
        dict with verified=True, bundle_token, plan, delivery_email or verified=False
    """
    stripe = load_stripe()
    try:
        session = stripe.checkout.Session.retrieve(session_id)

        if session.payment_status != "paid":
            return {"verified": False, "reason": "Payment not completed."}

        metadata = session.metadata or {}
        if metadata.get("product_type") != "bundle":
            return {"verified": False, "reason": "Not a bundle payment."}

        return {
            "verified": True,
            "bundle_token": metadata.get("bundle_token", ""),
            "plan": metadata.get("plan", ""),
            "delivery_email": metadata.get("delivery_email", ""),
        }
    except stripe.error.StripeError as e:
        print(f"Stripe bundle verify error: {str(e)}")
        return {"verified": False, "reason": "Could not verify payment."}


def verify_webhook_signature(payload, sig_header):
    """
    Validate a Stripe webhook signature.

    Args:
        payload: raw request body bytes
        sig_header: Stripe-Signature header value

    Returns:
        Stripe Event object if valid, None if invalid
    """
    webhook_secret = os.getenv("STRIPE_WEBHOOK_SECRET")
    if not webhook_secret:
        print("Stripe webhook secret not configured")
        return None

    stripe = load_stripe()
    try:
        event = stripe.Webhook.construct_event(
            payload, sig_header, webhook_secret
        )
        return event
    except (ValueError, stripe.error.SignatureVerificationError) as e:
        print(f"Stripe webhook verification failed: {str(e)}")
        return None
