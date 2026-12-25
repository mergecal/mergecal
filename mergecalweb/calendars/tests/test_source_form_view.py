import pytest
from django.urls import reverse

from mergecalweb.calendars.tests.factories import CalendarFactory
from mergecalweb.users.models import User
from mergecalweb.users.tests.factories import UserFactory

UPSELL = "Premium Features"
CUSTOMIZING_NEEDS_A_PLAN = "Customizing comes with the Business and Supporter plans."


def add_source_page(client, tier):
    owner = UserFactory()
    client.force_login(owner)
    owner.subscription_tier = tier
    owner.save()
    calendar = CalendarFactory(owner=owner)
    url = reverse("calendars:source_add", kwargs={"uuid": calendar.uuid})
    return client.get(url).content.decode()


@pytest.mark.django_db
@pytest.mark.parametrize(
    "tier",
    [User.SubscriptionTier.BUSINESS, User.SubscriptionTier.SUPPORTER],
)
def test_add_source_skips_upsell_for_paid_tiers(client, tier):
    assert UPSELL not in add_source_page(client, tier)


@pytest.mark.django_db
def test_add_source_shows_upsell_to_personal_tier(client):
    assert UPSELL in add_source_page(client, User.SubscriptionTier.PERSONAL)


@pytest.mark.django_db
def test_add_source_asks_for_a_calendar_link(client):
    page = add_source_page(client, User.SubscriptionTier.BUSINESS)

    assert "Calendar link" in page
    assert "Feed URL" not in page


@pytest.mark.django_db
def test_add_source_shows_where_to_find_the_link(client):
    page = add_source_page(client, User.SubscriptionTier.BUSINESS)

    assert 'href="#find-your-link"' in page
    assert 'id="find-your-link"' in page
    assert "Secret address in iCal format" in page
    assert "Publish a calendar" in page
    assert "Public Calendar" in page
    assert "Connect to another website" in page
    assert "Sync Calendar / Export" in page
    assert reverse("meetup") in page


@pytest.mark.django_db
def test_a_link_that_fails_points_to_the_steps(client):
    calendar = CalendarFactory()
    client.force_login(calendar.owner)
    url = reverse("calendars:source_add", kwargs={"uuid": calendar.uuid})

    page = client.post(url, {"name": "Work", "url": "not a link"}).content.decode()

    assert "That link didn't work" in page


@pytest.mark.django_db
def test_customizing_has_its_own_section(client):
    page = add_source_page(client, User.SubscriptionTier.BUSINESS)

    assert "Make it yours" in page
    assert "Work: Team lunch" in page
    assert CUSTOMIZING_NEEDS_A_PLAN not in page


@pytest.mark.django_db
def test_personal_tier_is_told_once_that_customizing_needs_a_plan(client):
    page = add_source_page(client, User.SubscriptionTier.PERSONAL)

    assert page.count(CUSTOMIZING_NEEDS_A_PLAN) == 1


@pytest.mark.django_db
def test_add_page_talks_about_calendars_not_sources(client):
    page = add_source_page(client, User.SubscriptionTier.BUSINESS)

    assert "Add a calendar" in page
    assert 'value="Add calendar"' in page
    assert "Source Details" not in page
