from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

import pytest
from django.urls import reverse
from django.utils import timezone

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
