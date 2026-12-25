# ruff: noqa: ERA001

import logging

import stripe
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpRequest
from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.views.generic import RedirectView
from django.views.generic import TemplateView

from mergecalweb.billing.services import add_card_url
from mergecalweb.billing.services import live_subscription
from mergecalweb.billing.services import refresh_live_subscription
from mergecalweb.billing.signals import update_user_subscription_tier
from mergecalweb.core.logging_events import LogEvent
from mergecalweb.core.utils import english_date

logger = logging.getLogger(__name__)


stripe.api_key = settings.STRIPE_SECRET_KEY


class PricingTableView(TemplateView):
    template_name = "billing/pricing_table.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["price_table_id"] = settings.STRIPE_PRICE_TABLE_ID
        ctx["stripe_public_key"] = settings.STRIPE_PUBLIC_KEY
        if self.request.user.is_authenticated:
            customer = self.request.user.djstripe_customers.first()
            customer_session = stripe.CustomerSession.create(
                customer=customer.id,
                components={"pricing_table": {"enabled": True}},
            )
            ctx["customer_session_id"] = customer_session.client_secret

        user = self.request.user
        if user.is_authenticated:
            logger.info(
                "User accessed pricing table",
                extra={
                    "event": LogEvent.PAGE_VIEW,
                    "view_type": "pricing",
                    "user_id": user.pk,
                    "username": user.username,
                    "email": user.email,
                    "current_tier": user.subscription_tier,
                },
            )
        else:
            logger.info(
                "Anonymous user accessed pricing table",
                extra={"event": LogEvent.PAGE_VIEW, "view_type": "pricing"},
            )

        return ctx


class ManageBillingView(LoginRequiredMixin, RedirectView):
    def get_redirect_url(self, *args, **kwargs):
        customer = self.request.user.djstripe_customers.first()
        # if self.request.user.is_free_tier:
        #     return reverse("pricing")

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
