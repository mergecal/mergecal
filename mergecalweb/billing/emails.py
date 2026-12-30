"""Billing-related email notifications."""

import logging

from django.urls import reverse
from django.utils import timezone

from mergecalweb.core.emails import send_email
from mergecalweb.core.logging_events import LogEvent
from mergecalweb.core.utils import get_site_url
from mergecalweb.users.models import User

logger = logging.getLogger(__name__)


def send_welcome_email(user: User) -> int:
    create_url = get_site_url() + reverse("calendars:calendar_create")

    return send_email(
        to_users=[user],
        subject="Welcome to MergeCal! Here's how to start",
        bodies=[
            (
                "Your 14-day free trial has started. It includes everything in "
                "the Business plan, and you don't need a card."
            ),
            (
                "Start by making your merged calendar, then add the calendars "
                "you want in it: "
                f'<a href="{create_url}">{create_url}</a>'
            ),
            (
                "For each one you'll need its calendar link. Google, Outlook, "
                "Apple, Airbnb and most other calendar apps have one."
            ),
        ],
        ps=(
            "Can't find a link? Reply and tell me which app you use, and I'll help you."
        ),
        from_email="Abe <abe@mergecal.org>",
    )


def upgrade_subscription_email(
    user: User,
    tier: User.SubscriptionTier,
) -> int:
    """
    Send subscription upgrade/change confirmation email.
    Skips sending if user just signed up (within 1 hour), since the
    welcome email covers the start of the trial.
    """
    # Check if user signed up recently (within 1 hour)
    one_hour_seconds = 3600
    time_since_signup = timezone.now() - user.date_joined
    is_new_user = time_since_signup.total_seconds() < one_hour_seconds

    if is_new_user:
        logger.info(
            "Skipping subscription email for new user (welcome already sent)",
            extra={
                "event": LogEvent.EMAIL_SEND,
                "email_type": "subscription",
                "status": "skipped",
                "user_id": user.id,
                "username": user.username,
                "tier": tier,
            },
        )
        return 0

    # Existing user changing subscription
    subject = f"Your MergeCal {tier.label} subscription is active"

    base_url = get_site_url()
    account_url = base_url + reverse("calendars:calendar_list")

    bodies = {
        User.SubscriptionTier.PERSONAL: [
            (
                f"Your upgrade to MergeCal Personal is now active. "
                f"You can manage your calendars at your "
                f'<a href="{account_url}">calendar dashboard</a>.'
            ),
            "If you have any questions, reply to this email.",
        ],
        User.SubscriptionTier.BUSINESS: [
            (
                f"Your upgrade to MergeCal Business is now active. "
                f"You can manage your calendars at your "
                f'<a href="{account_url}">calendar dashboard</a>.'
            ),
            "If you need assistance, reply to this email.",
        ],
        User.SubscriptionTier.SUPPORTER: [
            (
                f"Your MergeCal Supporter subscription is now active. "
                f"You can manage your calendars at your "
                f'<a href="{account_url}">calendar dashboard</a>.'
            ),
            (
                "If you'd like to join our Discord community, reply with "
                "your Discord username and I'll send you an invite."
            ),
        ],
    }

    body_list = bodies.get(tier, [])
    ps = "Thanks for your support!"

    return send_email(
        to_users=[user],
        subject=subject,
        bodies=body_list,
        ps=ps,
        from_email="Abe <abe@mergecal.org>",
    )


def downgrade_subscription_email(user: User) -> int:
    """Send subscription downgrade notification email."""
    subject = "Your MergeCal subscription has been updated"

    bodies = [
        "Your MergeCal subscription has been downgraded.",
        (
            "You can upgrade at any time from your account settings if you'd "
            "like to regain access to premium features."
        ),
    ]

    return send_email(
        to_users=[user],
        subject=subject,
        bodies=bodies,
        from_email="Abe <abe@mergecal.org>",
    )


def send_trial_ending_email(user: User) -> int:
    """Send trial ending reminder email."""
    subject = "Your MergeCal trial is ending soon"

    bodies = [
        "Your MergeCal trial will end in a few days.",
        "To continue using MergeCal, please add a payment method to your account.",
        "If you have questions, reply to this email.",
    ]

    ps = "If you need help with pricing, let me know and we can work something out."

    return send_email(
        to_users=[user],
        subject=subject,
        bodies=bodies,
        ps=ps,
        from_email="Abe <abe@mergecal.org>",
    )


def send_trial_ended_email(user: User) -> int:
    # Stripe can't tell whose account a signed-out payment is for.
    pricing_url = (
        f"{get_site_url()}{reverse('account_login')}?next={reverse('pricing')}"
    )

    return send_email(
        to_users=[user],
        subject="Your MergeCal trial has ended",
        bodies=[
            (
                "Your free trial is over, so your merged calendars have stopped "
                "updating. Everything you set up is still saved."
            ),
            (
                "Pick a plan and they'll start again right away. "
                "Plans start at $2 a month: "
                f'<a href="{pricing_url}">{pricing_url}</a>'
            ),
        ],
        ps=(
            "If MergeCal wasn't what you needed, I'd love to know why. "
            "Just reply to this email."
        ),
        from_email="Abe <abe@mergecal.org>",
    )
