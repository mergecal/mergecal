from __future__ import annotations

from typing import TYPE_CHECKING

import stripe
from djstripe.models import Customer
from djstripe.models import Subscription

if TYPE_CHECKING:
    from mergecalweb.users.models import User

# Stripe keeps retrying the card for about two weeks while a subscription is
# past_due, then cancels it. Access ends with the cancellation.
LIVE_STATUSES = ["active", "trialing", "past_due"]


def billing_customer(user: User) -> Customer:
    return user.djstripe_customers.first() or Customer.get_or_create(subscriber=user)[0]


def live_subscription(user: User) -> Subscription | None:
    return (
        Subscription.objects.filter(
            customer__subscriber=user,
            status__in=LIVE_STATUSES,
        )
        .select_related("customer", "plan__product")
        .order_by("-created")
        .first()
    )


def has_card(subscription: Subscription) -> bool:
    return bool(
        subscription.default_payment_method_id
        or subscription.customer.default_payment_method_id
        or subscription.customer.default_source_id,
    )


def refresh_live_subscription(user: User) -> Subscription | None:
    """Copy the user's billing state from Stripe without waiting for webhooks."""
    for customer in user.djstripe_customers.all():
        api_key = customer.default_api_key
        Customer.sync_from_stripe_data(customer.api_retrieve(), api_key=api_key)
        for data in Subscription.api_list(
            customer=customer.id,
            status="all",
            api_key=api_key,
        ):
            Subscription.sync_from_stripe_data(data, api_key=api_key)
    return live_subscription(user)


def add_card_url(subscription: Subscription, *, back_url: str, done_url: str) -> str:
    session = stripe.billing_portal.Session.create(
        customer=subscription.customer_id,
        return_url=back_url,
        flow_data={
            "type": "payment_method_update",
            "after_completion": {
                "type": "redirect",
                "redirect": {"return_url": done_url},
            },
        },
    )
    return session.url
