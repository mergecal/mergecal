from __future__ import annotations

import base64
import binascii
from urllib.parse import parse_qs
from urllib.parse import quote
from urllib.parse import urlparse

import attrs

GOOGLE_CALENDAR_HOST = "calendar.google.com"
FEED_URL_PREFIXES = ("http://", "https://", "webcal://")


class GoogleCalendarIdNotFoundError(Exception):
    pass


@attrs.define
class UnreadableGoogleCalendarIdError(Exception):
    id_source: str
    value_length: int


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
            return _public_feed_url(_decode_calendar_id(encoded_id, "settings"))

    match parse_qs(parsed.query):
        case {"cid": [cid]} if cid.startswith(FEED_URL_PREFIXES):
            return cid
        case {"src": [calendar_id, *_]}:
            return _public_feed_url(_decode_calendar_id(calendar_id, "src"))
        case {"cid": [cid]}:
            cid = cid.replace(" ", "+")
            return _public_feed_url(_decode_calendar_id(cid, "cid"))

    raise GoogleCalendarIdNotFoundError


def _decode_calendar_id(value: str, id_source: str) -> str:
    if "@" in value:
        return value
    padded = value + "=" * (-len(value) % 4)
    try:
        decoded = base64.urlsafe_b64decode(padded).decode()
    except (binascii.Error, UnicodeDecodeError) as err:
        raise UnreadableGoogleCalendarIdError(id_source, len(value)) from err
    if "@" not in decoded:
        raise UnreadableGoogleCalendarIdError(id_source, len(value))
    return decoded


def _public_feed_url(calendar_id: str) -> str:
    calendar_path = quote(calendar_id, safe="")
    return (
        f"https://{GOOGLE_CALENDAR_HOST}/calendar/ical/{calendar_path}/public/basic.ics"
    )
