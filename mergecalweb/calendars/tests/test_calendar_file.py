from __future__ import annotations

import json
import logging
from datetime import UTC
from datetime import date
from datetime import datetime
from datetime import timedelta
from http import HTTPStatus
from typing import TYPE_CHECKING
from uuid import uuid4

import posthog
import pytest
import time_machine
from django.core.cache import cache
from django.urls import reverse
from icalendar import Calendar as ICalendar

from mergecalweb.calendars.cache import source_data_cache_key
from mergecalweb.calendars.models import Calendar
from mergecalweb.core.logging_events import LogEvent

from .factories import CalendarFactory
from .factories import SourceFactory

if TYPE_CHECKING:
    from pathlib import Path

    import responses
    from django.test import Client

    from mergecalweb.users.models import User


@pytest.mark.django_db
def test_calendar_file_serves_and_caches_merged_output(
    business_user: User,
    client: Client,
    http: responses.RequestsMock,
    test_calendars_dir: Path,
) -> None:
    calendar = CalendarFactory(
        owner=business_user,
        update_frequency_seconds=7200,
        remove_branding=True,
    )
    source_urls = []
    for filename in ("basic.ics", "recurring.ics", "with_location.ics"):
        source_url = f"https://feeds.example.test/{filename}"
        source_urls.append(source_url)
        SourceFactory(url=source_url, calendar=calendar)
        http.get(source_url, body=(test_calendars_dir / filename).read_bytes())

    url = reverse("calendars:calendar_file_ics", args=[calendar.uuid])
    response = client.get(url)

    assert response.status_code == HTTPStatus.OK
    assert response["Content-Type"] == "text/calendar"
    assert (
        response["Content-Disposition"] == f'attachment; filename="{calendar.uuid}.ics"'
    )
    assert response["Cache-Control"] == "public, max-age=7200"

    merged = ICalendar.from_ical(response.content)
    summaries = sorted(str(event["SUMMARY"]) for event in merged.walk("VEVENT"))
    assert summaries == ["Basic Test Event", "Event with Location", "Recurring Meeting"]
    assert merged["X-WR-CALNAME"] == calendar.name
    assert merged["X-PUBLISHED-TTL"] == "PT2H"
    assert merged.decoded("REFRESH-INTERVAL") == timedelta(hours=2)

    # Clear the source cache so only the merged-output cache can prevent refetching.
    cache.delete_many([source_data_cache_key(source_url) for source_url in source_urls])
    cached_response = client.get(url)

    assert cached_response.status_code == HTTPStatus.OK
    assert cached_response.content == response.content
    assert len(http.calls) == len(source_urls)


@pytest.mark.django_db
def test_adding_source_reuses_validation_fetch_for_merged_feed(
    business_user: User,
    client: Client,
    http: responses.RequestsMock,
    test_calendars_dir: Path,
) -> None:
    calendar = CalendarFactory(owner=business_user)
    source_url = "https://feeds.example.test/basic.ics"
    http.get(source_url, body=(test_calendars_dir / "basic.ics").read_bytes())
    client.force_login(business_user)

    response = client.post(
        reverse("calendars:source_add", args=[calendar.uuid]),
        {"name": "Basic", "url": source_url},
    )
    assert response.status_code == HTTPStatus.FOUND
    client.get(reverse("calendars:calendar_file_ics", args=[calendar.uuid]))

    assert len(http.calls) == 1


@pytest.mark.django_db
def test_editing_calendar_rebuilds_merged_feed_without_refetching_sources(
    business_user: User,
    client: Client,
    http: responses.RequestsMock,
    test_calendars_dir: Path,
) -> None:
    calendar = CalendarFactory(owner=business_user, name="Before")
    source_url = "https://feeds.example.test/basic.ics"
    SourceFactory(url=source_url, calendar=calendar)
    http.get(source_url, body=(test_calendars_dir / "basic.ics").read_bytes())
    url = reverse("calendars:calendar_file_ics", args=[calendar.uuid])
    client.get(url)

    calendar.name = "After"
    calendar.save()
    response = client.get(url)

    assert ICalendar.from_ical(response.content)["X-WR-CALNAME"] == "After"
    assert len(http.calls) == 1


@pytest.mark.django_db
def test_calendar_file_can_be_fetched_from_any_browser_origin(client: Client) -> None:
    calendar = CalendarFactory()
    url = reverse("calendars:calendar_file_ics", args=[calendar.uuid])

    response = client.get(url, headers={"Origin": "https://signage.example.test"})

    assert response.status_code == HTTPStatus.OK
    assert response["Access-Control-Allow-Origin"] == "*"


@pytest.mark.django_db
@pytest.mark.parametrize("extension", ["ics", "ical"])
def test_deleted_calendar_feed_tells_subscribers_it_is_gone(
    client: Client,
    extension: str,
) -> None:
    calendar = CalendarFactory()
    url = f"/calendars/{calendar.uuid}.{extension}"
    Calendar.objects.all().delete()

    with time_machine.travel(datetime(2024, 3, 5, 12, tzinfo=UTC), tick=False):
        response = client.get(url)

    assert response.status_code == HTTPStatus.OK
    assert response["Content-Type"] == "text/calendar"
    assert response["Access-Control-Allow-Origin"] == "*"
    feed = ICalendar.from_ical(response.content)
    assert feed["VERSION"] == "2.0"
    assert feed["PRODID"]
    assert feed["X-WR-CALNAME"] == "Deleted calendar"
    [event] = feed.walk("VEVENT")
    assert event["SUMMARY"] == "This calendar was deleted"
    assert "remove this subscription from your calendar app" in str(
        event["DESCRIPTION"],
    )
    assert event.decoded("DTSTART") == date(2024, 3, 5)
    assert b"DTSTART;VALUE=DATE:20240305" in response.content
    assert event["DTSTAMP"]


@pytest.mark.django_db
def test_deleted_calendar_notice_moves_to_today_instead_of_piling_up(
    client: Client,
) -> None:
    url = reverse("calendars:calendar_file_ics", args=[uuid4()])

    events = []
    for day in (5, 6):
        with time_machine.travel(datetime(2024, 3, day, 12, tzinfo=UTC), tick=False):
            feed = ICalendar.from_ical(client.get(url).content)
        events.extend(feed.walk("VEVENT"))

    assert [event.decoded("DTSTART").day for event in events] == [5, 6]
    assert events[0]["UID"] == events[1]["UID"]


@pytest.mark.django_db
def test_deleted_calendar_feed_is_logged_without_an_error(
    client: Client,
    caplog: pytest.LogCaptureFixture,
) -> None:
    uuid = uuid4()

    with caplog.at_level(logging.INFO):
        client.get(reverse("calendars:calendar_file_ics", args=[uuid]))

    [record] = [
        record
        for record in caplog.records
        if getattr(record, "event", None) == LogEvent.CALENDAR_FILE_DELETED
    ]
    assert record.levelno == logging.INFO
    assert record.__dict__["calendar_uuid"] == uuid
    assert all(record.levelno <= logging.INFO for record in caplog.records)


@pytest.mark.django_db
def test_deleted_calendar_fetch_is_sent_to_posthog(
    client: Client,
    http: responses.RequestsMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        posthog,
        "default_client",
        posthog.Posthog(
            "phc_test",
            host="https://posthog.example.test",
            sync_mode=True,
        ),
    )
    http.post(
        "https://posthog.example.test/i/v1/analytics/events",
        json={"results": {}},
    )
    uuid = uuid4()

    client.get(
        reverse("calendars:calendar_file_ics", args=[uuid]),
        headers={"User-Agent": "ExampleCalendar/1.0"},
    )

    [call] = http.calls
    [event] = json.loads(str(call.request.body))["batch"]
    assert event["event"] == "deleted_calendar_fetched"
    assert event["properties"]["calendar_uuid"] == str(uuid)
    assert event["properties"]["user_agent"] == "ExampleCalendar/1.0"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "path",
    [
        "not-a-uuid.ics",
        "not-a-uuid.ical",
        "not-a-uuid/calendar/",
        "iframe/not-a-uuid/",
        "00000000-0000-4000-8000-000000000000/calendar/",
        "iframe/00000000-0000-4000-8000-000000000000/",
    ],
)
def test_malformed_ids_and_missing_pages_are_not_found(
    client: Client,
    path: str,
) -> None:
    response = client.get(f"/calendars/{path}")

    assert response.status_code == HTTPStatus.NOT_FOUND
