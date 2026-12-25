from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from django.contrib.messages import get_messages
from django.urls import reverse

from mergecalweb.users.models import User

if TYPE_CHECKING:
    from collections.abc import Callable

    from django.test import Client
    from djstripe.models import Subscription

pytestmark = pytest.mark.django_db


def test_returning_from_stripe_updates_the_plan_before_the_webhook(
    client: Client,
    stored_subscription: Callable[..., Subscription],
    stripe_state: Callable[..., None],
    user: User,
) -> None:
    subscription = stored_subscription(user, User.SubscriptionTier.SUPPORTER)
    stripe_state(
        subscription.customer_id,
        subscription.stripe_data | {"status": "active"},
    )
    client.force_login(user)

    response = client.get(reverse("billing:checkout_session_success"))

    assert response.url == reverse("calendars:calendar_list")
    user.refresh_from_db()
    assert user.subscription_tier == User.SubscriptionTier.SUPPORTER
    assert [str(m) for m in get_messages(response.wsgi_request)] == [
        "You're on MergeCal Supporter. Thank you!",
    ]


def test_returning_from_stripe_during_a_trial_says_when_it_charges(
    client: Client,
    stored_subscription: Callable[..., Subscription],
    stripe_state: Callable[..., None],
    user: User,
) -> None:
    subscription = stored_subscription(
        user,
        User.SubscriptionTier.BUSINESS,
        trial_end=1799323200,
    )
    stripe_state(subscription.customer_id, subscription.stripe_data)
    client.force_login(user)

    response = client.get(reverse("billing:checkout_session_success"))

    assert [str(m) for m in get_messages(response.wsgi_request)] == [
        (
            "Your card is saved. Your trial runs until January 7, "
            "and you won't be charged before then."
        ),
    ]


def test_returning_from_stripe_without_a_subscription_goes_to_pricing(
    client: Client,
    user: User,
) -> None:
    client.force_login(user)

    response = client.get(reverse("billing:checkout_session_success"))

    assert response.url == reverse("pricing")


def test_someone_who_paid_without_an_account_is_sent_to_sign_up(
    client: Client,
) -> None:
    response = client.get(reverse("billing:checkout_session_success"))

    assert response.url == reverse("account_signup")
    assert [str(m) for m in get_messages(response.wsgi_request)] == [
        "Thank you! Now create your account with the same email you paid with.",
    ]
