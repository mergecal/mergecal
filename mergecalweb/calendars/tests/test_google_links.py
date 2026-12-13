import base64

import pytest

from mergecalweb.calendars.google_links import GoogleCalendarIdNotFoundError
from mergecalweb.calendars.google_links import google_calendar_feed_url
from mergecalweb.calendars.google_links import is_google_calendar_url

CALENDAR_ID = "example@group.calendar.google.com"
ENCODED_ID = base64.b64encode(CALENDAR_ID.encode()).decode()
PUBLIC_FEED_URL = (
    "https://calendar.google.com/calendar/ical/"
    "example%40group.calendar.google.com/public/basic.ics"
)


@pytest.mark.parametrize(
    "url",
    [
        (
            "https://calendar.google.com/calendar/embed"
            "?src=example%40group.calendar.google.com&ctz=America%2FNew_York"
        ),
        f"https://calendar.google.com/calendar/u/0?cid={CALENDAR_ID}",
        f"https://calendar.google.com/calendar/u/0?cid={ENCODED_ID}",
        f"https://calendar.google.com/calendar/r?cid={ENCODED_ID.rstrip('=')}",
        f"https://calendar.google.com/calendar/u/0/r/settings/calendar/{ENCODED_ID}",
        "https://www.google.com/calendar/embed?src=example%40group.calendar.google.com",
    ],
)
def test_page_links_point_to_the_public_feed(url):
    assert google_calendar_feed_url(url) == PUBLIC_FEED_URL


def test_add_to_calendar_link_points_to_the_feed_it_adds():
    url = "https://calendar.google.com/calendar/r?cid=webcal://feeds.example.org/a.ics"

    assert google_calendar_feed_url(url) == "webcal://feeds.example.org/a.ics"


@pytest.mark.parametrize(
    "url",
    [
        PUBLIC_FEED_URL,
        (
            "https://calendar.google.com/calendar/ical/"
            "example%40group.calendar.google.com/private-0123abcd/basic.ics"
        ),
        "https://feeds.example.org/basic.ics",
        "https://www.google.com/search?q=calendar",
    ],
)
def test_feed_and_other_urls_are_left_alone(url):
    assert google_calendar_feed_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "https://calendar.google.com/calendar/u/0",
        "https://calendar.google.com/calendar/u/0/r/week",
        "https://calendar.google.com/calendar/u/0?cid=bm90LWFuLWlk",
        "https://calendar.google.com/calendar/u/0/r/settings/calendar/bm90LWFuLWlk",
        "https://calendar.google.com/calendar/embed?src=not-an-id",
        "https://calendar.google.com/calendar/u/0?cid=a",
        "https://calendar.google.com/calendar/u/0?cid=abc",
    ],
)
def test_page_links_without_a_calendar_id_are_refused(url):
    with pytest.raises(GoogleCalendarIdNotFoundError):
        google_calendar_feed_url(url)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://calendar.google.com/calendar/u/0", True),
        ("https://www.google.com/calendar/embed?src=x", True),
        ("https://www.google.com/search?q=calendar", False),
        ("https://calendar.google.com.example.org/a.ics", False),
    ],
)
def test_google_calendar_urls_are_recognised(url, expected):
    assert is_google_calendar_url(url) is expected
