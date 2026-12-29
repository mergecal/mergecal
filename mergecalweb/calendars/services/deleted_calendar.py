from __future__ import annotations

from typing import TYPE_CHECKING

from django.utils import timezone
from icalendar import Calendar as ICalendar
from icalendar import Event

if TYPE_CHECKING:
    from uuid import UUID


def build_deleted_calendar_notice(calendar_uuid: UUID) -> bytes:
    event = Event()
    # A fixed UID makes calendar apps move the event to today on each refresh
    # instead of adding another one.
    event.add("uid", f"deleted-calendar-{calendar_uuid}")
    event.add("dtstamp", timezone.now())
    event.add("dtstart", timezone.localdate())
    event.add("summary", "This calendar was deleted")
    event.add(
        "description",
        "This calendar no longer exists on MergeCal. "
        "You can remove this subscription from your calendar app.",
    )
    event.add("transp", "TRANSPARENT")

    calendar = ICalendar()
    calendar.add("prodid", "-//Deleted calendar//mergecal.org//")
    calendar.add("version", "2.0")
    calendar.add("x-wr-calname", "Deleted calendar")
    calendar.add_component(event)
    return calendar.to_ical()
