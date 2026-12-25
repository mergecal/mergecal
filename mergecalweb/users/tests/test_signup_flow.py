import re

import pytest
from django.contrib.auth import SESSION_KEY
from django.core import mail
from django.urls import reverse

from mergecalweb.users.models import User


@pytest.mark.django_db
def test_confirming_email_after_signup_signs_the_user_in(
    client,
    django_capture_on_commit_callbacks,
):
    client.post(
        reverse("account_signup"),
        {
            "email": "new-user@example.com",
            "password1": "a-long-test-passphrase",
        },
    )
    assert SESSION_KEY not in client.session
    assert len(mail.outbox) == 1
    [confirmation_url] = re.findall(
        r"https?://\S+/confirm-email/\S+/",
        "\n".join(message.body for message in mail.outbox),
    )

    with django_capture_on_commit_callbacks(execute=True):
        client.post(confirmation_url)

    assert SESSION_KEY in client.session
    welcome = mail.outbox[-1]
    assert welcome.subject == "Welcome to MergeCal! Here's how to start"
    assert reverse("calendars:calendar_create") in welcome.body


@pytest.mark.django_db
def test_failed_welcome_email_does_not_stop_the_first_login(
    client,
    user,
    settings,
    django_capture_on_commit_callbacks,
):
    settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    settings.EMAIL_HOST = "127.0.0.1"
    settings.EMAIL_PORT = 1

    with django_capture_on_commit_callbacks(execute=True):
        client.force_login(user)

    user.refresh_from_db()
    assert user.subscription_tier == User.SubscriptionTier.BUSINESS


@pytest.mark.django_db
def test_signup_page_asks_for_little(client):
    response = client.get(reverse("account_signup"))

    visible = [
        field.name
        for field in response.context["form"].visible_fields()
        if field.name != "phone_number"
    ]
    assert visible == ["email", "password1"]


@pytest.mark.django_db
def test_signup_page_says_what_it_costs(client):
    html = client.get(reverse("account_signup")).content.decode()

    assert "14-day free trial" in html
    assert "from $2 a month" in html
