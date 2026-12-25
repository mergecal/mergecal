"""User-related signals for handling signup and lifecycle events."""

import logging

from allauth.account.signals import user_signed_up
from django.dispatch import receiver

from mergecalweb.core.logging_events import LogEvent

logger = logging.getLogger(__name__)


@receiver(user_signed_up)
def handle_new_user_signup(sender, request, user, **kwargs):
    logger.info(
        "New user signed up",
        extra={
            "event": LogEvent.USER_SIGNUP,
            "user_id": user.id,
            "username": user.username,
            "email": user.email,
        },
    )
