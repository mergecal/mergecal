from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING
from typing import Any

from django.utils import timezone

from mergecalweb.billing.services import has_card
from mergecalweb.billing.services import live_subscription

if TYPE_CHECKING:
    from django.http import HttpRequest


def trial_status(request: HttpRequest) -> dict[str, Any]:
    if not request.user.is_authenticated:
        return {}
    subscription = live_subscription(request.user)
    if not subscription:
        return {}
    if subscription.status == "past_due":
        return {"payment_failed": True}
    if subscription.status != "trialing" or has_card(subscription):
        return {}
    time_left = subscription.trial_end - timezone.now()
    if time_left <= timedelta(0):
        return {}
    return {
        "is_trial": True,
        "trial_days_left": time_left.days + 1,
        "trial_cancelled": subscription.cancel_at_period_end,
    }
