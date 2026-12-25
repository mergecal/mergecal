from __future__ import annotations

import hmac
import json
import time
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import stripe
from django.urls import reverse
from djstripe.enums import APIKeyType
from djstripe.models import Account
from djstripe.models import APIKey
from djstripe.models import Customer
from djstripe.models import Product
from djstripe.models import Subscription
from djstripe.models import WebhookEndpoint

if TYPE_CHECKING:
    from collections.abc import Callable

    import responses
    from django.http import HttpResponse
    from django.test import Client

    from mergecalweb.users.models import User

STRIPE_EVENTS_DIR = Path(__file__).parent / "stripe_events"


@pytest.fixture
def stripe_event() -> Callable[[str], dict]:
    """Load a scrubbed Stripe sandbox event by type, e.g. "invoice.paid"."""

    def load(event_type: str) -> dict:
        return json.loads((STRIPE_EVENTS_DIR / f"{event_type}.json").read_text())

    return load


@pytest.fixture
def stripe_api_key(db) -> APIKey:
    """A test-mode Stripe account and secret key that dj-stripe can sync against."""
    account = Account.objects.create(
        id="acct_mergecal_test",
        charges_enabled=True,
        details_submitted=True,
    )
    return APIKey.objects.create(
        secret="sk_test_mergecalPlaceholderKey123",  # noqa: S106
        type=APIKeyType.secret,
        livemode=False,
        djstripe_owner_account=account,
    )


@pytest.fixture
def stored_subscription(
    stripe_api_key: APIKey,
    stripe_event: Callable[[str], dict],
) -> Callable[..., Subscription]:
    """Store a Stripe subscription for `user` on a product named after `tier`."""

    def store(
        user: User,
        tier: User.SubscriptionTier,
        event_type: str = "customer.subscription.created",
        **changes: object,
    ) -> Subscription:
        data = stripe_event(event_type)["data"]["object"]
        # Objects these tests don't need; dj-stripe would fetch each from the API.
        data["default_payment_method"] = None
        data["latest_invoice"] = None
        data["pending_setup_intent"] = None
        data |= changes
        product_id = f"prod_{tier.value}"
        price_id = f"price_{tier.value}"
        data["plan"] |= {"id": price_id, "product": product_id}
        for item in data["items"]["data"]:
            item |= {"id": f"si_{data['id']}", "subscription": data["id"]}
            item["plan"] = data["plan"]
            item["price"] |= {"id": price_id, "product": product_id}
        Customer.objects.get_or_create(
            id=data["customer"],
            defaults={
                "subscriber": user,
                "djstripe_owner_account": stripe_api_key.djstripe_owner_account,
            },
        )
        Product.objects.get_or_create(
            id=product_id,
            defaults={"name": tier.label, "active": True},
        )
        return Subscription.sync_from_stripe_data(
            stripe.Subscription.construct_from(data, stripe_api_key.secret),
            api_key=stripe_api_key.secret,
        )

    return store


@pytest.fixture
def stripe_state(
    http: responses.RequestsMock,
    stripe_event: Callable[[str], dict],
) -> Callable[..., None]:
    """Serve one customer and their subscriptions the way Stripe has them now."""

    def serve(customer_id: str, *subscriptions: dict) -> None:
        customer = stripe_event("customer.created")["data"]["object"]
        customer["id"] = customer_id
        http.get(f"https://api.stripe.com/v1/customers/{customer_id}", json=customer)
        http.get(
            "https://api.stripe.com/v1/subscriptions",
            json={
                "object": "list",
                "url": "/v1/subscriptions",
                "has_more": False,
                "data": list(subscriptions),
            },
        )

    return serve


@pytest.fixture
def send_stripe_webhook(
    client: Client,
    stripe_api_key: APIKey,
) -> Callable[[dict], HttpResponse]:
    """POST an event to the dj-stripe webhook endpoint with a valid signature."""
    endpoint = WebhookEndpoint.objects.create(
        id="we_mergecal_test",
        secret="whsec_mergecal_test",  # noqa: S106
        enabled_events=["*"],
        djstripe_owner_account=stripe_api_key.djstripe_owner_account,
    )

    def send(event: dict) -> HttpResponse:
        timestamp = int(time.time())
        payload = json.dumps(event)
        signature = hmac.digest(
            endpoint.secret.encode(),
            f"{timestamp}.{payload}".encode(),
            "sha256",
        ).hex()
        return client.post(
            reverse("djstripe:djstripe_webhook_by_uuid", args=[endpoint.djstripe_uuid]),
            data=payload,
            content_type="application/json",
            headers={"Stripe-Signature": f"t={timestamp},v1={signature}"},
        )

    return send
