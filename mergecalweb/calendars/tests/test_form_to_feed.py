from __future__ import annotations

from datetime import UTC
from datetime import datetime
from http import HTTPStatus
from typing import TYPE_CHECKING

import pytest
from django.urls import reverse
from icalendar import Calendar as ICalendar

from mergecalweb.calendars.models import Calendar
from mergecalweb.calendars.models import Source

if TYPE_CHECKING:
    from datetime import date
    from pathlib import Path

    import responses
    from django.test import Client

    from mergecalweb.users.models import User

pytestmark = pytest.mark.django_db

FEED_URL = "https://feeds.example.test/calendar.ics"

TWO_EVENTS = b"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Test//EN
BEGIN:VEVENT
UID:lunch@example.test
DTSTART:20240102T120000Z
SUMMARY:Team lunch
DESCRIPTION:Bring a friend
LOCATION:Cafe
END:VEVENT
BEGIN:VEVENT
UID:review@example.test
DTSTART:20240103T120000Z
SUMMARY:Design review
DESCRIPTION:Bring notes
LOCATION:Room 4
END:VEVENT
END:VCALENDAR
"""


def create_calendar(client: Client) -> Calendar:
    client.post(
        reverse("calendars:calendar_create"),
        {"name": "Team", "timezone": "America/New_York"},
    )
    calendar = Calendar.objects.get()
    calendar.remove_branding = True
    calendar.save()
    return calendar


def save_source(client: Client, url: str, **changes: str) -> None:
    data = {
        "name": "Work",
        "url": FEED_URL,
        "include_title": "on",
        "include_description": "on",
        "include_location": "on",
    }
    response = client.post(url, data | changes)
    assert response.status_code == HTTPStatus.FOUND


def merged_events(client: Client, calendar: Calendar) -> list[tuple]:
    client.logout()
    response = client.get(
        reverse("calendars:calendar_file_ics", args=[calendar.uuid]),
    )
    return events_in(response.content)


def in_utc(start: date) -> str:
    if isinstance(start, datetime) and start.tzinfo:
        return str(start.astimezone(UTC))
    return str(start)


def events_in(feed: bytes) -> list[tuple]:
    feed = feed.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return sorted(
        (
            in_utc(event["DTSTART"].dt),
            str(event.get("SUMMARY", "")),
            str(event.get("DESCRIPTION", "")),
            str(event.get("LOCATION", "")),
        )
        for event in ICalendar.from_ical(feed).walk("VEVENT")
    )


@pytest.mark.parametrize(
    "filename",
    [
        "airbnb.ics",
        "basic.ics",
        "bookinghound.ics",
        "crlf.ics",
        "example.ics",
        "google.ics",
        "officeholidays.ics",
        "recurring.ics",
        "teamsnap.ics",
        "teamsnap_one.ics",
        "teamsnap_x_wr_timezone.ics",
        "vrbo.ics",
        "with_location.ics",
    ],
)
def test_events_from_an_added_source_reach_the_merged_calendar(
    authenticated_client: Client,
    http: responses.RequestsMock,
    test_calendars_dir: Path,
    filename: str,
) -> None:
    feed = (test_calendars_dir / filename).read_bytes()
    http.get(FEED_URL, body=feed)
    calendar = create_calendar(authenticated_client)

    save_source(
        authenticated_client,
        reverse("calendars:source_add", args=[calendar.uuid]),
    )

    events = merged_events(authenticated_client, calendar)
    assert events
    assert events == events_in(feed)


LUNCH = ("2024-01-02 12:00:00+00:00", "Team lunch", "Bring a friend", "Cafe")
REVIEW = ("2024-01-03 12:00:00+00:00", "Design review", "Bring notes", "Room 4")


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        (
            {"custom_prefix": "Office"},
            [
                (LUNCH[0], "Office: Team lunch", *LUNCH[2:]),
                (REVIEW[0], "Office: Design review", *REVIEW[2:]),
            ],
        ),
        (
            {"include_title": ""},
            [(LUNCH[0], "Work", *LUNCH[2:]), (REVIEW[0], "Work", *REVIEW[2:])],
        ),
        (
            {"include_title": "", "custom_prefix": "Office"},
            [(LUNCH[0], "Office", *LUNCH[2:]), (REVIEW[0], "Office", *REVIEW[2:])],
        ),
        (
            {"include_description": ""},
            [(*LUNCH[:2], "", LUNCH[3]), (*REVIEW[:2], "", REVIEW[3])],
        ),
        (
            {"include_location": ""},
            [(*LUNCH[:3], ""), (*REVIEW[:3], "")],
        ),
        ({"exclude_keywords": "LUNCH, standup"}, [REVIEW]),
    ],
    ids=["label", "no-title", "no-title-label", "no-desc", "no-location", "skip"],
)
def test_customizing_a_source_changes_the_merged_calendar(
    authenticated_client: Client,
    business_user: User,
    http: responses.RequestsMock,
    changes: dict[str, str],
    expected: list[tuple],
) -> None:
    http.get(FEED_URL, body=TWO_EVENTS)
    calendar = create_calendar(authenticated_client)
    save_source(
        authenticated_client,
        reverse("calendars:source_add", args=[calendar.uuid]),
    )
    assert merged_events(authenticated_client, calendar) == [LUNCH, REVIEW]

    authenticated_client.force_login(business_user)
    save_source(
        authenticated_client,
        reverse("calendars:source_edit", args=[Source.objects.get().pk]),
        **changes,
    )

    assert merged_events(authenticated_client, calendar) == expected
