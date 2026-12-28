import logging
from urllib.parse import parse_qs
from urllib.parse import urlparse

from crispy_forms.bootstrap import Div
from crispy_forms.helper import FormHelper
from crispy_forms.layout import HTML
from crispy_forms.layout import Field
from crispy_forms.layout import Layout
from crispy_forms.layout import Submit
from django import forms
from django.core.exceptions import ValidationError
from django.forms import ModelForm

from mergecalweb.calendars.google_links import GoogleCalendarIdNotFoundError
from mergecalweb.calendars.google_links import UnreadableGoogleCalendarIdError
from mergecalweb.calendars.google_links import google_calendar_feed_url
from mergecalweb.core.logging_events import LogEvent

from .models import GOOGLE_CALENDAR_LINK_MESSAGE
from .models import Calendar
from .models import Source
from .models import describe_frequency

logger = logging.getLogger(__name__)


class NewCalendarForm(ModelForm):
    class Meta:
        model = Calendar
        fields = ("name",)

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user")
        super().__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_tag = False

    def clean(self):
        self.instance.owner = self.user
        return super().clean()


UPDATE_FREQUENCIES = [300, 600, 900, 1800, 3600, 10800, 21600, 43200, 86400]


class CalendarForm(ModelForm):
    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_tag = False
        self.helper.layout = Layout(
            Div(
                Div(Field("name"), css_class="col-md-6"),
                Div(Field("timezone"), css_class="col-md-6"),
                css_class="row",
            ),
            Div(
                Div(
                    Field("update_frequency_seconds"),
                    HTML(
                        "{% if not user.can_set_update_frequency %}<small class='text-muted'>Upgrade to set update frequency</small>{% endif %}",  # noqa: E501
                    ),
                    css_class="col-md-6",
                ),
                Div(
                    Field("remove_branding"),
                    HTML(
                        "{% if not user.can_remove_branding %}<small class='text-muted'>Upgrade to remove branding</small>{% endif %}",  # noqa: E501
                    ),
                    css_class="col-md-6",
                ),
                css_class="row",
            ),
        )

        current = self.instance.update_frequency_seconds
        self.fields["update_frequency_seconds"] = forms.TypedChoiceField(
            label="Update frequency",
            choices=[
                (seconds, describe_frequency(seconds))
                for seconds in sorted({*UPDATE_FREQUENCIES, current})
            ],
            coerce=int,
            initial=current,
            help_text="How often to check your calendars for changes.",
        )
        if not self.user.can_set_update_frequency:
            self.fields["update_frequency_seconds"].disabled = True
        if not self.user.can_remove_branding:
            self.fields["remove_branding"].disabled = True

    class Meta:
        model = Calendar
        fields = (
            "name",
            "timezone",
            "update_frequency_seconds",
            "remove_branding",
        )

    def clean(self):
        self.instance.owner = self.user
        return super().clean()


class FeedURLField(forms.URLField):
    def to_python(self, value: str | None) -> str:
        url = super().to_python(value) or ""
        try:
            url = google_calendar_feed_url(url)
        except UnreadableGoogleCalendarIdError as err:
            logger.exception(
                "Google Calendar link has an id we can't read",
                extra={
                    "event": LogEvent.VALIDATION,
                    "validation_type": "ical-url",
                    "status": "failed",
                    "error_type": "google-calendar-unreadable-id",
                    "host": urlparse(url).hostname,
                    "id_source": err.id_source,
                    "value_length": err.value_length,
                    "query_keys": sorted(parse_qs(urlparse(url).query)),
                },
            )
            raise ValidationError(GOOGLE_CALENDAR_LINK_MESSAGE) from None
        except GoogleCalendarIdNotFoundError:
            logger.warning(
                "Source URL rejected (Google Calendar page link)",
                extra={
                    "event": LogEvent.VALIDATION,
                    "validation_type": "ical-url",
                    "status": "failed",
                    "error_type": "google-calendar-page",
                    "host": urlparse(url).hostname,
                },
            )
            raise ValidationError(GOOGLE_CALENDAR_LINK_MESSAGE) from None

        scheme, separator, rest = url.partition("://")
        if separator and scheme.lower() == "webcal":
            url = f"https://{rest}"
        return url


class SourceForm(ModelForm):
    class Meta:
        model = Source
        field_classes = {"url": FeedURLField}
        labels = {
            "name": "Name",
            "url": "Calendar link",
            "custom_prefix": "Label its events",
            "include_title": "Title",
            "include_description": "Description",
            "include_location": "Location",
            "exclude_keywords": "Skip events with these words",
        }
        help_texts = {
            "name": "What to call this calendar, such as Work or School.",
            "url": (
                "The link your calendar app gives you for sharing or subscribing. "
                '<a href="#find-your-link">Where do I find this?</a>'
            ),
            "custom_prefix": (
                'With the label Work, "Team lunch" shows as "Work: Team lunch".'
            ),
            "include_title": "",
            "include_description": "",
            "include_location": "",
            "exclude_keywords": (
                "Separate words with commas. Events with any of them in the title "
                "are left out."
            ),
        }
        fields = (
            "name",
            "url",
            "include_title",
            "include_description",
            "include_location",
            "custom_prefix",
            "exclude_keywords",
        )

    def __init__(self, *args, **kwargs):
        self.calendar = kwargs.pop("calendar", None)
        super().__init__(*args, **kwargs)
        self.helper = FormHelper()
        premium_fields = [
            "include_title",
            "include_description",
            "include_location",
            "custom_prefix",
            "exclude_keywords",
        ]

        for field in premium_fields:
            if not self.calendar.owner.can_customize_sources:
                self.fields[field].disabled = True

        self.helper.layout = Layout(
            Field("name", css_class="form-control"),
            Field("url", css_class="form-control"),
            HTML("{% include 'calendars/_customize_heading.html' %}"),
            Field("custom_prefix", css_class="form-control"),
            HTML('<p class="mb-2">Show on each event</p>'),
            Div(
                Field("include_title"),
                Field("include_description"),
                Field("include_location"),
                css_class="d-flex flex-wrap column-gap-4",
            ),
            Field("exclude_keywords", css_class="form-control", rows=2),
            Submit(
                "submit",
                "Save" if self.instance.pk else "Add calendar",
                css_class="btn btn-primary",
            ),
        )

    def clean(self):
        self.instance.calendar = self.calendar
        return super().clean()
