import pytest
from django.urls import reverse

from mergecalweb.calendars.tests.factories import CalendarFactory
from mergecalweb.users.models import User


def panel_pages(client, tier):
    calendar = CalendarFactory()
    client.force_login(calendar.owner)
    User.objects.filter(pk=calendar.owner.pk).update(subscription_tier=tier)
    urls = [
        calendar.get_absolute_url(),
        reverse("calendars:source_add", kwargs={"uuid": calendar.uuid}),
    ]
    return [client.get(url).content.decode() for url in urls]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "tier",
    [User.SubscriptionTier.FREE, User.SubscriptionTier.PERSONAL],
)
def test_upgrade_panels_do_not_promise_another_trial(client, tier):
    for page in panel_pages(client, tier):
        assert "Start Trial" not in page
        assert "trial now" not in page


@pytest.mark.django_db
def test_people_with_a_plan_are_sent_to_change_it(client):
    for page in panel_pages(client, User.SubscriptionTier.PERSONAL):
        assert "Change plan" in page
        assert "See plans" not in page


@pytest.mark.django_db
def test_people_without_a_plan_are_sent_to_the_plans(client):
    for page in panel_pages(client, User.SubscriptionTier.FREE):
        assert "See plans" in page
        assert "Change plan" not in page
