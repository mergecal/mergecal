from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING
from unittest.mock import patch
from urllib.parse import parse_qs

import pytest
from django.urls import reverse
from djstripe.models import Customer

if TYPE_CHECKING:
    import responses
    from django.test import Client

    from mergecalweb.users.models import User


@pytest.mark.django_db
def test_manage_billing_redirects_to_stripe_portal(
    client: Client,
    http: responses.RequestsMock,
    user: User,
) -> None:
    customer = Customer.objects.create(id="cus_portal_test", subscriber=user)
    client.force_login(user)
    portal_url = "https://billing.stripe.com/p/session/test_portal"
    sessions = http.post(
        "https://api.stripe.com/v1/billing_portal/sessions",
        json={"object": "billing_portal.session", "url": portal_url},
    )

    response = client.post(reverse("billing:manage_billing"))

    assert response.status_code == HTTPStatus.FOUND
    assert response.url == portal_url
    sent = parse_qs(sessions.calls[0].request.body)
    assert sent["customer"] == [customer.id]
    assert sent["return_url"] == [
        "http://testserver"
        + reverse("users:detail", kwargs={"username": user.username}),
    ]


@pytest.mark.django_db
def test_manage_billing_creates_a_missing_stripe_customer(
    client: Client,
    http: responses.RequestsMock,
    user: User,
) -> None:
    client.force_login(user)
    sessions = http.post(
        "https://api.stripe.com/v1/billing_portal/sessions",
        json={"object": "billing_portal.session", "url": "https://billing.stripe.com"},
    )

    with patch.object(
        Customer,
        "get_or_create",
        return_value=(Customer(id="cus_new"), True),
    ):
        client.post(reverse("billing:manage_billing"))

    assert parse_qs(sessions.calls[0].request.body)["customer"] == ["cus_new"]


@pytest.mark.django_db
def test_manage_billing_sends_anonymous_user_to_login(client: Client) -> None:
    response = client.post(reverse("billing:manage_billing"))

    assert response.status_code == HTTPStatus.FOUND
    assert response.url.startswith(reverse("account_login"))
