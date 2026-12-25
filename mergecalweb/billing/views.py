import logging

import attrs
import stripe
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count
from django.db.models import Q
from django.http import HttpRequest
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.views.generic import RedirectView
from django.views.generic import TemplateView
from djstripe.models import Price

from mergecalweb.billing.services import PlanSwitchRefusedError
from mergecalweb.billing.services import add_card_url
from mergecalweb.billing.services import billing_customer
from mergecalweb.billing.services import checkout_url
from mergecalweb.billing.services import has_card
from mergecalweb.billing.services import live_subscription
from mergecalweb.billing.services import plan_prices
from mergecalweb.billing.services import refresh_live_subscription
from mergecalweb.billing.services import switch_plan_url
from mergecalweb.billing.signals import update_user_subscription_tier
from mergecalweb.calendars.models import Source
from mergecalweb.core.constants import CalendarLimits
from mergecalweb.core.constants import SourceLimits
from mergecalweb.core.logging_events import LogEvent
from mergecalweb.core.utils import english_date
from mergecalweb.users.models import User

logger = logging.getLogger(__name__)


stripe.api_key = settings.STRIPE_SECRET_KEY


@attrs.frozen
class PlanOffer:
    name: str
    price: Price
    amount: int
    features: list[str]
    is_current: bool
    is_current_plan_other_interval: bool
    is_over_limits: bool
    reveals_hidden_events: bool


PLANS = [
    (
        User.SubscriptionTier.PERSONAL,
        CalendarLimits.PERSONAL,
        SourceLimits.PERSONAL,
        [
            "2 merged calendars",
            "Up to 3 calendars in each",
            "Updates every 12 hours",
        ],
    ),
    (
        User.SubscriptionTier.BUSINESS,
        CalendarLimits.BUSINESS,
        SourceLimits.BUSINESS,
        [
            "5 merged calendars",
            "Up to 5 calendars in each",
            "Choose how often they update",
            "Event labels, titles and filters",
            "Option to remove MergeCal branding",
        ],
    ),
    (
        User.SubscriptionTier.SUPPORTER,
        CalendarLimits.SUPPORTER,
        SourceLimits.SUPPORTER,
        [
            "Unlimited merged calendars",
            "Unlimited calendars in each",
            "Embed them on your website",
            "Everything in Business",
        ],
    ),
]


class PricingView(TemplateView):
    template_name = "billing/pricing.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        interval = "year" if self.request.GET.get("billing") == "year" else "month"

        subscription = None
        calendar_count = 0
        most_sources = 0
        hides_events = False
        if user.is_authenticated:
            subscription = live_subscription(user)
            source_counts = [
                calendar.source_count
                for calendar in user.calendar_set.annotate(
                    source_count=Count("calendarOf"),
                )
            ]
            calendar_count = len(source_counts)
            most_sources = max(source_counts, default=0)
            hides_events = (
                Source.objects.filter(calendar__owner=user)
                .filter(
                    Q(include_title=False)
                    | Q(include_description=False)
                    | Q(include_location=False)
                    | ~Q(exclude_keywords=""),
                )
                .exists()
            )

        prices = {
            price.product.name: price
            for price in plan_prices()
            if price.recurring["interval"] == interval
        }
        offers = []
        for tier, calendar_limit, source_limit, features in PLANS:
            price = prices.get(tier.label)
            if not price:
                logger.error(
                    "Plan has no active price",
                    extra={
                        "event": LogEvent.BILLING_ERROR,
                        "error_type": "no-price",
                        "plan_name": tier.label,
                        "interval": interval,
                    },
                )
                continue
            on_this_product = bool(
                subscription and subscription.plan.product_id == price.product_id,
            )
            is_current = on_this_product and subscription.plan.id == price.id
            offers.append(
                PlanOffer(
                    name=tier.label.removesuffix(" Tier"),
                    price=price,
                    amount=price.unit_amount // 100,
                    features=features,
                    is_current=is_current,
                    is_current_plan_other_interval=on_this_product and not is_current,
                    is_over_limits=not on_this_product
                    and (
                        calendar_count > calendar_limit or most_sources > source_limit
                    ),
                    reveals_hidden_events=not on_this_product
                    and hides_events
                    and tier == User.SubscriptionTier.PERSONAL,
                ),
            )

        ctx["interval"] = interval
        ctx["offers"] = offers
        ctx["subscription"] = subscription
        ctx["plan_name"] = (
            subscription.plan.product.name.removesuffix(" Tier")
            if subscription
            else None
        )
        ctx["trial_ends"] = (
            english_date(subscription.trial_end)
            if subscription and subscription.trial_end
            else None
        )
        ctx["needs_card"] = bool(subscription and not has_card(subscription))
        logger.info(
            "Pricing page viewed",
            extra={
                "event": LogEvent.PAGE_VIEW,
                "view_type": "pricing",
                "user_id": user.pk,
                "email": user.email if user.is_authenticated else None,
                "subscription_status": subscription.status if subscription else None,
            },
        )
        return ctx


@login_required
@require_POST
def choose_plan(request: HttpRequest) -> HttpResponse:
    user = request.user
    price = get_object_or_404(plan_prices(), id=request.POST.get("price", ""))
    back_url = request.build_absolute_uri(reverse("pricing"))
    done_url = request.build_absolute_uri(reverse("billing:checkout_session_success"))

    subscription = refresh_live_subscription(user)
    logger.info(
        "User chose a plan",
        extra={
            "event": LogEvent.PLAN_CHOSEN,
            "user_id": user.pk,
            "email": user.email,
            "plan_name": price.product.name,
            "interval": price.recurring["interval"],
            "subscription_status": subscription.status if subscription else None,
        },
    )
    if not subscription:
        return redirect(
            checkout_url(user, price, back_url=back_url, done_url=done_url),
        )
    try:
        return redirect(
            switch_plan_url(
                subscription,
                price,
                back_url=back_url,
                done_url=done_url,
            ),
        )
    except PlanSwitchRefusedError:
        logger.exception(
            "Stripe refused to open a plan switch",
            extra={
                "event": LogEvent.BILLING_ERROR,
                "error_type": "switch-refused",
                "user_id": user.pk,
                "email": user.email,
                "subscription_id": subscription.id,
                "plan_name": price.product.name,
            },
        )
        return redirect("billing:manage_billing")


class ManageBillingView(LoginRequiredMixin, RedirectView):
    def get_redirect_url(self, *args, **kwargs):
        customer = billing_customer(self.request.user)

        return_url = self.request.build_absolute_uri(
            reverse("users:detail", kwargs={"username": self.request.user.username}),
        )

        user = self.request.user
        logger.info(
            "User accessing billing portal",
            extra={
                "event": LogEvent.PAGE_VIEW,
                "view_type": "billing-portal",
                "user_id": user.pk,
                "username": user.username,
                "email": user.email,
                "customer_id": customer.id,
                "current_tier": user.subscription_tier,
            },
        )

        portal_session = stripe.billing_portal.Session.create(
            customer=customer.id,
            return_url=return_url,
        )
        return portal_session.url


class AddCardView(LoginRequiredMixin, RedirectView):
    def get_redirect_url(self, *args, **kwargs):
        user = self.request.user
        subscription = live_subscription(user)
        if not subscription:
            return reverse("pricing")

        logger.info(
            "User adding a card",
            extra={
                "event": LogEvent.PAGE_VIEW,
                "view_type": "add-card",
                "user_id": user.pk,
                "email": user.email,
                "customer_id": subscription.customer_id,
                "subscription_status": subscription.status,
            },
        )
        return add_card_url(
            subscription,
            back_url=self.request.build_absolute_uri(
                reverse("calendars:calendar_list"),
            ),
            done_url=self.request.build_absolute_uri(
                reverse("billing:checkout_session_success"),
            ),
        )


def checkout_session_success(request: HttpRequest) -> HttpResponse:
    """Where Stripe sends people after they pay, add a card or switch plans."""
    user = request.user
    if not user.is_authenticated:
        messages.success(
            request,
            "Thank you! Now create your account with the same email you paid with.",
        )
        return redirect("account_signup")

    subscription = refresh_live_subscription(user)
    logger.info(
        "User returned from Stripe",
        extra={
            "event": LogEvent.PAGE_VIEW,
            "view_type": "checkout-success",
            "user_id": user.pk,
            "username": user.username,
            "email": user.email,
            "subscription_status": subscription.status if subscription else None,
        },
    )
    if not subscription:
        messages.warning(
            request,
            "We couldn't find your plan yet. If you just paid, "
            "give it a minute and refresh this page.",
        )
        return redirect("pricing")

    update_user_subscription_tier(user, subscription)
    plan_name = subscription.plan.product.name.removesuffix(" Tier")
    if subscription.status == "trialing":
        messages.success(
            request,
            f"Your card is saved. Your trial runs until "
            f"{english_date(subscription.trial_end)}, "
            "and you won't be charged before then.",
        )
    elif subscription.status == "past_due":
        messages.success(
            request,
            "Your card is saved. We'll use it the next time we try your payment.",
        )
    else:
        messages.success(request, f"You're on MergeCal {plan_name}. Thank you!")
    return redirect("calendars:calendar_list")
