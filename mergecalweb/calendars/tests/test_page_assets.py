from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from django.urls import reverse

if TYPE_CHECKING:
    from django.test import Client

    from mergecalweb.calendars.models import Calendar

FULLCALENDAR = "fullcalendar-7.1.5"


@pytest.fixture(autouse=True)
def _uncompressed_assets(settings) -> None:
    settings.COMPRESS_ENABLED = False


@pytest.mark.django_db
def test_calendar_dashboard_loads_calendar_scripts(
    authenticated_client: Client,
    calendar: Calendar,
) -> None:
    url = reverse("calendars:calendar_update", kwargs={"uuid": calendar.uuid})

    response = authenticated_client.get(url)

    assert FULLCALENDAR in response.content.decode()


@pytest.mark.django_db
def test_embed_loads_ical_before_the_scripts_that_read_it(
    client: Client,
    calendar: Calendar,
) -> None:
    url = reverse("calendars:calendar_iframe", kwargs={"uuid": calendar.uuid})

    html = client.get(url).content.decode()

    assert (
        html.index("window.ICAL = ICAL")
        < html.index("js/ical.timezones.js")
        < html.index(f"{FULLCALENDAR}/all/global.js")
        < html.index("fullcalendar-icalendar-7.1.5/global.js")
    )


@pytest.mark.django_db
def test_embed_keeps_a_readable_height_in_short_frames(
    client: Client,
    calendar: Calendar,
) -> None:
    url = reverse("calendars:calendar_iframe", kwargs={"uuid": calendar.uuid})

    html = client.get(url).content.decode()

    assert 'fixedHeight = "max(100vh, 500px)"' in html


@pytest.mark.django_db
def test_home_page_skips_calendar_scripts(client: Client) -> None:
    response = client.get(reverse("home"))

    assert FULLCALENDAR not in response.content.decode()


@pytest.mark.django_db
def test_calendar_dashboard_has_the_toast_container_project_js_writes_to(
    authenticated_client: Client,
    calendar: Calendar,
) -> None:
    url = reverse("calendars:calendar_update", kwargs={"uuid": calendar.uuid})

    response = authenticated_client.get(url)

    assert 'id="toasts"' in response.content.decode()
