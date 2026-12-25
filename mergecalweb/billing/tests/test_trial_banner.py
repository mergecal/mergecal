from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

import pytest
from django.urls import reverse
from django.utils import timezone
from djstripe.models import PaymentMethod

from mergecalweb.users.models import User

if TYPE_CHECKING:
    from collections.abc import Callable

    from django.test import Client
    from djstripe.models import Subscription

pytestmark = pytest.mark.django_db


def in_days(days: float) -> int:
    return int((timezone.now() + timedelta(days=days)).timestamp())


@pytest.mark.parametrize(
    ("days", "expected"),
    [(0.5, "1 day left"), (13.9, "14 days left")],
)
def test_trial_banner_counts_the_last_day(
    client: Client,
    stored_subscription: Callable[..., Subscription],
    user: User,
    days: float,
    expected: str,
) -> None:
    stored_subscription(
        user,
        User.SubscriptionTier.BUSINESS,
        trial_end=in_days(days),
    )
    client.force_login(user)

    html = client.get(reverse("users:update")).content.decode()

    assert expected in html
    assert reverse("billing:add_card") in html


def test_no_trial_banner_once_a_card_is_saved_on_the_subscription(
    client: Client,
    stored_subscription: Callable[..., Subscription],
    user: User,
) -> None:
    subscription = stored_subscription(
        user,
        User.SubscriptionTier.BUSINESS,
        trial_end=in_days(5),
    )
    subscription.default_payment_method = PaymentMethod.objects.create(
        id="pm_card",
        type="card",
        customer=subscription.customer,
        billing_details={},
    )
    subscription.save()
    client.force_login(user)

    html = client.get(reverse("users:update")).content.decode()

    assert "Free trial:" not in html


def test_banner_does_not_promise_a_card_saves_a_cancelled_trial(
    client: Client,
    stored_subscription: Callable[..., Subscription],
    user: User,
) -> None:
    stored_subscription(
        user,
        User.SubscriptionTier.BUSINESS,
        trial_end=in_days(5),
        cancel_at_period_end=True,
    )
    client.force_login(user)

    html = client.get(reverse("users:update")).content.decode()

    assert reverse("billing:add_card") not in html
    assert reverse("pricing") in html


def test_banner_asks_for_a_new_card_after_a_failed_payment(
    client: Client,
    stored_subscription: Callable[..., Subscription],
    user: User,
) -> None:
    stored_subscription(user, User.SubscriptionTier.BUSINESS, status="past_due")
    client.force_login(user)

    html = client.get(reverse("users:update")).content.decode()

    assert "Your last payment didn't go through." in html
    assert reverse("billing:add_card") in html
