from __future__ import annotations

from typing import TYPE_CHECKING

from djstripe.models import Subscription

if TYPE_CHECKING:
    from mergecalweb.users.models import User

LIVE_STATUSES = ["active", "trialing"]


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
