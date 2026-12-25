from __future__ import annotations

from typing import TYPE_CHECKING

import stripe
from djstripe.models import Customer
from djstripe.models import Price
from djstripe.models import Subscription

from mergecalweb.users.models import User

if TYPE_CHECKING:
    from django.db.models import QuerySet

# Stripe keeps retrying the card for about two weeks while a subscription is
# past_due, then cancels it. Access ends with the cancellation.
LIVE_STATUSES = ["active", "trialing", "past_due"]


class PlanSwitchRefusedError(Exception):
    """Stripe won't open its confirm page for this change."""


def plan_prices() -> QuerySet[Price]:
    return Price.objects.filter(
        active=True,
        type="recurring",
        product__active=True,
        product__name__in=[
            User.SubscriptionTier.PERSONAL.label,
            User.SubscriptionTier.BUSINESS.label,
            User.SubscriptionTier.SUPPORTER.label,
        ],
    ).select_related("product")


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


def switch_plan_url(
    subscription: Subscription,
    price: Price,
    *,
    back_url: str,
    done_url: str,
) -> str:
    try:
        session = stripe.billing_portal.Session.create(
            customer=subscription.customer_id,
            return_url=back_url,
            flow_data={
                "type": "subscription_update_confirm",
                "subscription_update_confirm": {
                    "subscription": subscription.id,
                    "items": [
                        {
                            "id": subscription.items.get().id,
                            "price": price.id,
                            "quantity": 1,
                        },
                    ],
                },
                "after_completion": {
                    "type": "redirect",
                    "redirect": {"return_url": done_url},
                },
            },
        )
    except stripe.InvalidRequestError as error:
        raise PlanSwitchRefusedError from error
    return session.url


def checkout_url(user: User, price: Price, *, back_url: str, done_url: str) -> str:
    session = stripe.checkout.Session.create(
        mode="subscription",
        customer=billing_customer(user).id,
        line_items=[{"price": price.id, "quantity": 1}],
        allow_promotion_codes=True,
        success_url=done_url,
        cancel_url=back_url,
    )
    return session.url
