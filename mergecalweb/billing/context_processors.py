from __future__ import annotations

from typing import TYPE_CHECKING
from typing import Any

from django.utils import timezone

from mergecalweb.billing.services import live_subscription

if TYPE_CHECKING:
    from django.http import HttpRequest


def trial_status(request: HttpRequest) -> dict[str, Any]:
    if not request.user.is_authenticated:
        return {}
    subscription = live_subscription(request.user)
    if not subscription:
        return {}
    if (
        subscription.status != "trialing"
        or subscription.customer.default_payment_method
    ):
        return {}
    days_left = (subscription.trial_end - timezone.now()).days
    if days_left <= 0:
        return {}
    return {"is_trial": True, "trial_days_left": days_left}
