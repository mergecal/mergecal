"""Tests for core functionality."""

import datetime as dt
import json
import logging

import pytest
from django.core import mail
from django.urls import reverse
from django.utils import timezone

from mergecalweb.billing.emails import downgrade_subscription_email
from mergecalweb.billing.emails import send_trial_ending_email
from mergecalweb.billing.emails import upgrade_subscription_email
from mergecalweb.core.emails import send_email
from mergecalweb.core.log_formatter import RailwayJsonFormatter
from mergecalweb.core.request_context import RequestContextFilter
from mergecalweb.core.request_context import request_context
from mergecalweb.users.models import User


@pytest.mark.django_db
class TestEmailSystem:
    """Test that email system works correctly."""

    def test_send_email_basic(self, user: User):
        """Test basic email sending."""
        send_email(
            to_users=[user],
            subject="Test Subject",
            bodies=["This is a test email.", "Second paragraph."],
            ps="Test P.S.",
            from_email="test@mergecal.org",
        )

        # Check that one message has been sent
        assert len(mail.outbox) == 1

        # Verify email details
        sent_email = mail.outbox[0]
        assert sent_email.subject == "Test Subject"
        assert user.email in sent_email.to
        assert "test@mergecal.org" in sent_email.from_email

        # Check that HTML alternative is present
        assert len(sent_email.alternatives) == 1
        html_content, content_type = sent_email.alternatives[0]
        assert content_type == "text/html"
        assert "MergeCal" in html_content
        assert "This is a test email." in html_content
        assert "Test P.S." in html_content

    def test_upgrade_subscription_email_new_user(self, user: User):
        """Test upgrade email for new user skips (welcome sent via signup)."""
        # User was just created, so should skip sending
        result = upgrade_subscription_email(user, User.SubscriptionTier.PERSONAL)

        # Should return 0 (no email sent)
        assert result == 0
        # No email should be sent (welcome is handled by allauth signal)
        assert len(mail.outbox) == 0

    def test_upgrade_subscription_email_existing_user(self, user: User):
        """Test upgrade email for existing user."""
        # Make user appear to be created over 2 hours ago
        user.date_joined = timezone.now() - dt.timedelta(hours=2)
        user.save()

        upgrade_subscription_email(user, User.SubscriptionTier.PERSONAL)

        assert len(mail.outbox) == 1
        sent_email = mail.outbox[0]

        # Should receive tier change email
        assert "Personal" in sent_email.subject
        assert user.email in sent_email.to
        assert "abe@mergecal.org" in sent_email.from_email

        html_content = sent_email.alternatives[0][0]
        assert "upgrade" in html_content.lower() or "active" in html_content.lower()
        assert "Abe Hanoka" in html_content
        assert "linkedin.com/in/abe101" in html_content

    def test_downgrade_subscription_email(self, user: User):
        """Test downgrade subscription email sends correctly."""
        downgrade_subscription_email(user)

        assert len(mail.outbox) == 1
        sent_email = mail.outbox[0]
        assert "subscription has been updated" in sent_email.subject
        assert user.email in sent_email.to
        assert len(sent_email.alternatives) == 1

    def test_trial_ending_email(self, user: User):
        """Test trial ending email sends correctly."""
        send_trial_ending_email(user)

        assert len(mail.outbox) == 1
        sent_email = mail.outbox[0]
        assert "trial is ending soon" in sent_email.subject
        assert user.email in sent_email.to
        assert len(sent_email.alternatives) == 1

    def test_email_has_plain_text_fallback(self, user: User):
        """Test that emails include plain text fallback."""
        # Make user appear to be created over 2 hours ago
        user.date_joined = timezone.now() - dt.timedelta(hours=2)
        user.save()

        upgrade_subscription_email(user, User.SubscriptionTier.SUPPORTER)

        sent_email = mail.outbox[0]
        # Plain text body should not be empty
        assert sent_email.body
        assert len(sent_email.body) > 0

    def test_email_signature_format(self, user: User):
        """Test that email signature has the correct format."""
        send_email(
            to_users=[user],
            subject="Test",
            bodies=["Test body"],
            from_email="abe@mergecal.org",
        )

        sent_email = mail.outbox[0]
        html_content = sent_email.alternatives[0][0]

        # Check signature components in HTML
        assert "Best regards," in html_content
        assert "Abe Hanoka" in html_content
        assert "MergeCal.org" in html_content
        assert "abe@mergecal.org" in html_content
        assert "linkedin.com/in/abe101" in html_content

        # Check signature components in plain text
        assert "Best regards," in sent_email.body
        assert "Abe Hanoka" in sent_email.body
        assert "MergeCal.org" in sent_email.body
        assert "abe@mergecal.org" in sent_email.body
        assert "linkedin.com/in/abe101" in sent_email.body

    def test_email_logo_in_html(self, user: User):
        """Test that email includes logo image."""
        send_email(
            to_users=[user],
            subject="Test",
            bodies=["Test body"],
            from_email="abe@mergecal.org",
        )

        sent_email = mail.outbox[0]
        html_content = sent_email.alternatives[0][0]

        # Check logo image is present
        assert "favicon-no-boarder.png" in html_content
        assert 'alt="MergeCal"' in html_content


@pytest.mark.django_db
class TestNavbarLinks:
    def test_official_host_links_stay_relative(self, client, settings):
        settings.DEBUG = False
        settings.ALLOWED_HOSTS = ["mergecal.org"]

        response = client.get(reverse("about"), HTTP_HOST="mergecal.org")

        assert 'href="/pricing/"' in response.content.decode()

    def test_other_host_links_to_mergecal(self, client, settings):
        settings.DEBUG = False
        settings.ALLOWED_HOSTS = ["calendars.example.com"]

        response = client.get(reverse("about"), HTTP_HOST="calendars.example.com")

        assert 'href="https://mergecal.org/pricing/"' in response.content.decode()

    def test_debug_links_stay_relative(self, client, settings):
        settings.DEBUG = True
        settings.ALLOWED_HOSTS = ["localhost"]

        response = client.get(reverse("about"), HTTP_HOST="localhost")

        assert 'href="/pricing/"' in response.content.decode()


def pricing_view_records(client, caplog, **headers):
    caplog.handler.addFilter(RequestContextFilter())
    with caplog.at_level("INFO", logger="mergecalweb.billing"):
        client.get(reverse("pricing"), headers=headers)
    return [r for r in caplog.records if r.name == "mergecalweb.billing.views"]


@pytest.mark.django_db
def test_logs_carry_the_railway_request_id(client, caplog):
    [record] = pricing_view_records(client, caplog, **{"X-Railway-Request-Id": "req-1"})

    assert record.request_id == "req-1"


@pytest.mark.django_db
def test_logs_get_a_request_id_without_railway(client, caplog):
    [record] = pricing_view_records(client, caplog)

    assert record.request_id


@pytest.mark.django_db
def test_logs_outside_a_request_have_no_request_id(caplog):
    caplog.handler.addFilter(RequestContextFilter())

    logging.getLogger("mergecalweb.test").warning("outside a request")

    assert caplog.records[-1].request_id is None


def test_filter_fills_user_id_without_overwriting_an_explicit_one(caplog):
    caplog.handler.addFilter(RequestContextFilter())
    context_user, explicit_user = 7, 99
    token = request_context.set({"request_id": "req-2", "user_id": context_user})
    try:
        logger = logging.getLogger("mergecalweb.test")
        logger.warning("implicit user")
        logger.warning("explicit user", extra={"user_id": explicit_user})
    finally:
        request_context.reset(token)

    implicit, explicit = caplog.records[-2:]
    assert implicit.user_id == context_user
    assert explicit.user_id == explicit_user


@pytest.mark.parametrize(
    ("level", "railway_level"),
    [
        (logging.DEBUG, "debug"),
        (logging.INFO, "info"),
        (logging.WARNING, "warn"),
        (logging.ERROR, "error"),
        (logging.CRITICAL, "error"),
    ],
)
def test_json_logs_carry_the_level_railway_reads(level, railway_level):
    record = logging.LogRecord("mergecalweb.test", level, __file__, 1, "hi", None, None)

    line = json.loads(RailwayJsonFormatter("%(levelname)s %(message)s").format(record))

    assert line["level"] == railway_level
    assert line["message"] == "hi"
