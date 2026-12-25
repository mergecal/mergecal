from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING
from urllib.parse import parse_qs

import pytest
from django.urls import reverse

from mergecalweb.users.models import User

if TYPE_CHECKING:
    from collections.abc import Callable

    import responses
    from django.test import Client
    from djstripe.models import Subscription

pytestmark = pytest.mark.django_db

PORTAL_URL = "https://billing.stripe.com/p/session/test_portal"


def test_add_card_opens_the_card_form_and_comes_back(
    client: Client,
    http: responses.RequestsMock,
    stored_subscription: Callable[..., Subscription],
    user: User,
) -> None:
    subscription = stored_subscription(user, User.SubscriptionTier.BUSINESS)
    client.force_login(user)
    sessions = http.post(
        "https://api.stripe.com/v1/billing_portal/sessions",
        json={"object": "billing_portal.session", "url": PORTAL_URL},
    )

    response = client.get(reverse("billing:add_card"))

    assert response.status_code == HTTPStatus.FOUND
    assert response.url == PORTAL_URL
    sent = parse_qs(sessions.calls[0].request.body)
    assert sent["customer"] == [subscription.customer_id]
    assert sent["flow_data[type]"] == ["payment_method_update"]
    assert sent["flow_data[after_completion][redirect][return_url]"] == [
        "http://testserver" + reverse("billing:checkout_session_success"),
    ]


def test_add_card_without_a_subscription_goes_to_pricing(
    client: Client,
    user: User,
) -> None:
    client.force_login(user)

    response = client.get(reverse("billing:add_card"))

    assert response.status_code == HTTPStatus.FOUND
    assert response.url == reverse("pricing")


def test_add_card_asks_anonymous_user_to_sign_in_first(client: Client) -> None:
    response = client.get(reverse("billing:add_card"))

    assert response.url == (
        f"{reverse('account_login')}?next={reverse('billing:add_card')}"
    )
