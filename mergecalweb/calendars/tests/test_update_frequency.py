import pytest
from django.urls import reverse

from mergecalweb.calendars.forms import CalendarForm
from mergecalweb.calendars.tests.factories import CalendarFactory

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("seconds", "label"),
    [
        (43200, "12 hours"),
        (3600, "1 hour"),
        (1800, "30 minutes"),
        (60, "1 minute"),
        (10, "10 seconds"),
    ],
)
def test_calendar_list_says_how_often_a_calendar_updates(
    authenticated_client,
    business_user,
    seconds,
    label,
):
    CalendarFactory(owner=business_user, update_frequency_seconds=seconds)

    page = authenticated_client.get(reverse("calendars:calendar_list"))

    assert f"</strong> {label}" in " ".join(page.content.decode().split())


def save(calendar, **changes):
    data = {"name": calendar.name, "timezone": calendar.timezone, **changes}
    form = CalendarForm(data, instance=calendar, user=calendar.owner)
    if form.is_valid():
        form.save()
    calendar.refresh_from_db()
    return form


def test_owner_picks_a_frequency(calendar):
    save(calendar, update_frequency_seconds="1800")

    assert calendar.update_frequency_seconds == 1800  # noqa: PLR2004


def test_a_frequency_typed_before_there_was_a_list_is_kept(business_user):
    calendar = CalendarFactory(owner=business_user, update_frequency_seconds=4320)

    form = save(calendar, name="Renamed", update_frequency_seconds="4320")

    assert form.is_valid()
    assert calendar.name == "Renamed"
    assert calendar.update_frequency_seconds == 4320  # noqa: PLR2004


def test_a_frequency_that_is_not_listed_is_refused(calendar):
    form = save(calendar, update_frequency_seconds="1")

    assert "update_frequency_seconds" in form.errors
