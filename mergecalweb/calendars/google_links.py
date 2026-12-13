from __future__ import annotations

import base64
import binascii
from urllib.parse import parse_qs
from urllib.parse import quote
from urllib.parse import urlparse

GOOGLE_CALENDAR_HOST = "calendar.google.com"
FEED_URL_PREFIXES = ("http://", "https://", "webcal://")


class GoogleCalendarIdNotFoundError(Exception):
    pass


def is_google_calendar_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.hostname == GOOGLE_CALENDAR_HOST:
        return True
    return parsed.hostname == "www.google.com" and parsed.path.startswith(
        "/calendar/",
    )


def google_calendar_feed_url(url: str) -> str:
    if not is_google_calendar_url(url):
        return url

    parsed = urlparse(url)
    match parsed.path.strip("/").split("/"):
        case ["calendar", "ical", *_]:
            return url
        case [*_, "settings", "calendar", encoded_id]:
            return _public_feed_url(_decode_calendar_id(encoded_id))

    match parse_qs(parsed.query):
        case {"cid": [cid]} if cid.startswith(FEED_URL_PREFIXES):
            return cid
        case {"src": [calendar_id, *_]}:
            return _public_feed_url(calendar_id)
        case {"cid": [cid]}:
            return _public_feed_url(_decode_calendar_id(cid.replace(" ", "+")))

    raise GoogleCalendarIdNotFoundError


def _decode_calendar_id(value: str) -> str:
    if "@" in value:
        return value
    padded = value + "=" * (-len(value) % 4)
    try:
        return base64.urlsafe_b64decode(padded).decode()
    except (binascii.Error, UnicodeDecodeError) as err:
        raise GoogleCalendarIdNotFoundError from err


def _public_feed_url(calendar_id: str) -> str:
    if "@" not in calendar_id:
        raise GoogleCalendarIdNotFoundError
    calendar_path = quote(calendar_id, safe="")
    return (
        f"https://{GOOGLE_CALENDAR_HOST}/calendar/ical/{calendar_path}/public/basic.ics"
    )
