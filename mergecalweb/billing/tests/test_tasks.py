from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from djstripe.models import Customer

from mergecalweb.billing.tasks import update_all_users_from_stripe_customers
from mergecalweb.billing.tasks import update_stripe_subscription
from mergecalweb.users.models import User
from mergecalweb.users.tests.factories import UserFactory

if TYPE_CHECKING:
    from collections.abc import Callable

    from djstripe.models import Subscription

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "tier",
    [
        User.SubscriptionTier.PERSONAL,
        User.SubscriptionTier.BUSINESS,
        User.SubscriptionTier.SUPPORTER,
    ],
)
def test_update_stripe_subscription_sets_tier_from_trialing_subscription(
    stored_subscription: Callable[..., Subscription],
    user: User,
    tier: User.SubscriptionTier,
) -> None:
    stored_subscription(user, tier, "customer.subscription.created")

    update_stripe_subscription(user.id)

    user.refresh_from_db()
    assert user.subscription_tier == tier


def test_update_stripe_subscription_keeps_tier_when_only_subscription_is_canceled(
    stored_subscription: Callable[..., Subscription],
    user: User,
) -> None:
    stored_subscription(
        user,
        User.SubscriptionTier.BUSINESS,
        "customer.subscription.deleted",
    )
    user.subscription_tier = User.SubscriptionTier.BUSINESS
    user.save()

    update_stripe_subscription(user.id)

    user.refresh_from_db()
    assert user.subscription_tier == User.SubscriptionTier.BUSINESS


def test_update_stripe_subscription_without_customer_keeps_tier(user: User) -> None:
    user.subscription_tier = User.SubscriptionTier.PERSONAL
    user.save()

    update_stripe_subscription(user.id)

    user.refresh_from_db()
    assert user.subscription_tier == User.SubscriptionTier.PERSONAL


def test_update_all_users_syncs_each_customer_with_a_user(
    settings,
    stored_subscription: Callable[..., Subscription],
    user: User,
) -> None:
    settings.CELERY_TASK_ALWAYS_EAGER = True
    stored_subscription(
        user,
        User.SubscriptionTier.SUPPORTER,
        "customer.subscription.created",
    )
    Customer.objects.create(id="cus_without_user", subscriber=None)
    other_user = UserFactory()

    update_all_users_from_stripe_customers()

    user.refresh_from_db()
    other_user.refresh_from_db()
    assert user.subscription_tier == User.SubscriptionTier.SUPPORTER
    assert other_user.subscription_tier == User.SubscriptionTier.FREE
