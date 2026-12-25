import pytest
from django.test import Client
from django.urls import reverse

from mergecalweb.calendars.tests.factories import CalendarFactory
from mergecalweb.calendars.tests.factories import SourceFactory
from mergecalweb.core.constants import CalendarLimits
from mergecalweb.core.constants import SourceLimits
from mergecalweb.users.models import User


@pytest.mark.django_db
def test_upgrade_buttons_lead_to_pricing_and_promise_no_second_trial(
    client: Client,
    user: User,
) -> None:
    user.subscription_tier = User.SubscriptionTier.PERSONAL
    user.save()
    calendars = CalendarFactory.create_batch(CalendarLimits.PERSONAL, owner=user)
    SourceFactory.create_batch(SourceLimits.PERSONAL - 1, calendar=calendars[0])
    add_source = reverse("calendars:source_add", args=[calendars[0].uuid])
    client.force_login(user)
    User.objects.filter(pk=user.pk).update(
        subscription_tier=User.SubscriptionTier.PERSONAL,
    )
    pages = [client.get(add_source).content.decode()]
    SourceFactory(calendar=calendars[0])
    pages += [
        client.get(reverse("calendars:calendar_list")).content.decode(),
        client.get(calendars[0].get_absolute_url()).content.decode(),
    ]

    for html in pages:
        main = html.split("</nav>", 1)[1].split("<footer", 1)[0]
        assert f'href="{reverse("pricing")}"' in main
        assert reverse("billing:manage_billing") not in main
        assert "trial" not in main.lower()
        assert "No credit card" not in main
