import re

import pytest
from django.contrib.auth import SESSION_KEY
from django.core import mail
from django.urls import reverse


@pytest.mark.django_db
def test_confirming_email_after_signup_signs_the_user_in(client):
    client.post(
        reverse("account_signup"),
        {
            "email": "new-user@example.com",
            "password1": "a-long-test-passphrase",
        },
    )
    assert SESSION_KEY not in client.session
    [confirmation_url] = re.findall(
        r"https?://\S+/confirm-email/\S+/",
        "\n".join(message.body for message in mail.outbox),
    )

    client.post(confirmation_url)

    assert SESSION_KEY in client.session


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
