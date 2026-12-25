from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING
from urllib.parse import parse_qs

import pytest
from django.urls import reverse
from djstripe.models import Price
from djstripe.models import Product

from mergecalweb.calendars.tests.factories import CalendarFactory
from mergecalweb.calendars.tests.factories import SourceFactory
from mergecalweb.users.models import User

if TYPE_CHECKING:
    from collections.abc import Callable

    import responses
    from django.test import Client
    from djstripe.models import Subscription

pytestmark = pytest.mark.django_db

Tier = User.SubscriptionTier
PORTAL_URL = "https://billing.stripe.com/p/session/test_portal"
CHECKOUT_URL = "https://checkout.stripe.com/c/pay/test_checkout"
HIDDEN_EVENTS_WARNING = "anything you've hidden will show again"
OVER_LIMIT_WARNING = "more calendars than this plan includes"


@pytest.fixture(autouse=True)
def prices() -> None:
    for tier, monthly in (
        (Tier.PERSONAL, 200),
        (Tier.BUSINESS, 1000),
        (Tier.SUPPORTER, 2000),
    ):
        product = Product.objects.create(
            id=f"prod_{tier.value}",
            name=tier.label,
            active=True,
        )
        for price_id, amount, interval in (
            (f"price_{tier.value}", monthly, "month"),
            (f"price_{tier.value}_year", monthly * 10, "year"),
        ):
            Price.objects.create(
                id=price_id,
                product=product,
                active=True,
                currency="usd",
                type="recurring",
                unit_amount=amount,
                recurring={"interval": interval, "interval_count": 1},
            )


def pricing_html(client: Client, query: str = "") -> str:
    response = client.get(reverse("pricing") + query)
    assert response.status_code == HTTPStatus.OK
    return " ".join(response.content.decode().split())


def test_visitor_is_sent_to_sign_up_before_paying(client: Client) -> None:
    html = pricing_html(client)

    for text in ("$2", "$10", "$20", "Start free trial"):
        assert text in html
    assert reverse("account_signup") in html
    assert reverse("billing:choose_plan") not in html


def test_yearly_prices(client: Client) -> None:
    html = pricing_html(client, "?billing=year")

    for text in ("$20", "$100", "$200"):
        assert text in html


def test_retired_price_is_not_offered(client: Client) -> None:
    Price.objects.create(
        id="price_retired",
        product_id=f"prod_{Tier.PERSONAL.value}",
        active=False,
        currency="usd",
        type="recurring",
        unit_amount=7700,
        recurring={"interval": "month", "interval_count": 1},
    )

    assert "$77" not in pricing_html(client)


def test_trial_user_is_asked_for_a_card_or_offered_a_paid_switch(
    client: Client,
    stored_subscription: Callable[..., Subscription],
    user: User,
) -> None:
    stored_subscription(user, Tier.BUSINESS)
    client.force_login(user)

    html = pricing_html(client)

    assert "Start free trial" not in html
    assert "Add a card to keep Business" in html
    assert html.count("Switch and pay today") == len([Tier.PERSONAL, Tier.SUPPORTER])


def test_trial_end_date_matches_the_english_page(
    client: Client,
    stored_subscription: Callable[..., Subscription],
    user: User,
) -> None:
    stored_subscription(user, Tier.BUSINESS, trial_end=1799323200)
    client.force_login(user)
    client.defaults["HTTP_ACCEPT_LANGUAGE"] = "he"

    assert "until January 7." in pricing_html(client)


def test_paying_user_sees_their_plan_and_can_switch(
    client: Client,
    stored_subscription: Callable[..., Subscription],
    user: User,
) -> None:
    stored_subscription(user, Tier.PERSONAL, status="active")
    client.force_login(user)

    html = pricing_html(client)

    assert "Your current plan" in html
    assert "Switch to Business" in html
    assert "Switch to Supporter" in html


def test_paying_user_can_move_to_yearly_on_the_same_plan(
    client: Client,
    stored_subscription: Callable[..., Subscription],
    user: User,
) -> None:
    stored_subscription(user, Tier.PERSONAL, status="active")
    client.force_login(user)

    html = pricing_html(client, "?billing=year")

    assert "Your current plan" not in html
    assert "Switch to yearly" in html


def test_user_who_cancelled_can_keep_their_plan(
    client: Client,
    stored_subscription: Callable[..., Subscription],
    user: User,
) -> None:
    stored_subscription(
        user,
        Tier.PERSONAL,
        status="active",
        cancel_at_period_end=True,
    )
    client.force_login(user)

    assert "Keep Personal" in pricing_html(client)


def test_user_whose_trial_ended_can_choose_any_plan(client: Client, user: User) -> None:
    client.force_login(user)

    html = pricing_html(client)

    for text in ("Choose Personal", "Choose Business", "Choose Supporter"):
        assert text in html
    assert "Start free trial" not in html


def test_personal_plan_warns_that_hidden_events_will_show(
    client: Client,
    stored_subscription: Callable[..., Subscription],
    user: User,
) -> None:
    stored_subscription(user, Tier.BUSINESS, status="active")
    source = SourceFactory(calendar=CalendarFactory(owner=user))
    client.force_login(user)
    assert HIDDEN_EVENTS_WARNING not in pricing_html(client)

    source.exclude_keywords = "private"
    source.save()

    assert pricing_html(client).count(HIDDEN_EVENTS_WARNING) == 1


def test_smaller_plan_warns_about_calendars_over_its_limit(
    client: Client,
    stored_subscription: Callable[..., Subscription],
    user: User,
) -> None:
    stored_subscription(user, Tier.SUPPORTER, status="active")
    CalendarFactory.create_batch(3, owner=user)
    client.force_login(user)

    assert pricing_html(client).count(OVER_LIMIT_WARNING) == 1


def test_switching_opens_the_confirm_page_for_that_plan(
    client: Client,
    http: responses.RequestsMock,
    stored_subscription: Callable[..., Subscription],
    stripe_state: Callable[..., None],
    user: User,
) -> None:
    subscription = stored_subscription(user, Tier.PERSONAL, status="active")
    stripe_state(subscription.customer_id, subscription.stripe_data)
    client.force_login(user)
    sessions = http.post(
        "https://api.stripe.com/v1/billing_portal/sessions",
        json={"object": "billing_portal.session", "url": PORTAL_URL},
    )

    response = client.post(
        reverse("billing:choose_plan"),
        {"price": f"price_{Tier.SUPPORTER.value}"},
    )

    assert response.url == PORTAL_URL
    sent = parse_qs(sessions.calls[0].request.body)
    flow = "flow_data[subscription_update_confirm]"
    assert sent["flow_data[type]"] == ["subscription_update_confirm"]
    assert sent[f"{flow}[subscription]"] == [subscription.id]
    assert sent[f"{flow}[items][0][id]"] == [f"si_{subscription.id}"]
    assert sent[f"{flow}[items][0][price]"] == [f"price_{Tier.SUPPORTER.value}"]


def test_switch_that_stripe_refuses_falls_back_to_the_billing_page(
    client: Client,
    http: responses.RequestsMock,
    stored_subscription: Callable[..., Subscription],
    stripe_state: Callable[..., None],
    user: User,
) -> None:
    subscription = stored_subscription(user, Tier.PERSONAL, status="active")
    stripe_state(subscription.customer_id, subscription.stripe_data)
    client.force_login(user)
    http.post(
        "https://api.stripe.com/v1/billing_portal/sessions",
        json={"error": {"type": "invalid_request_error", "message": "Not allowed"}},
        status=HTTPStatus.BAD_REQUEST,
    )

    response = client.post(
        reverse("billing:choose_plan"),
        {"price": f"price_{Tier.SUPPORTER.value}"},
    )

    assert response.url == reverse("billing:manage_billing")


def test_choosing_a_plan_after_the_trial_opens_checkout_without_a_new_trial(
    client: Client,
    http: responses.RequestsMock,
    stored_subscription: Callable[..., Subscription],
    stripe_state: Callable[..., None],
    user: User,
) -> None:
    ended = stored_subscription(user, Tier.BUSINESS, status="canceled")
    stripe_state(ended.customer_id, ended.stripe_data)
    client.force_login(user)
    sessions = http.post(
        "https://api.stripe.com/v1/checkout/sessions",
        json={"object": "checkout.session", "url": CHECKOUT_URL},
    )

    response = client.post(
        reverse("billing:choose_plan"),
        {"price": f"price_{Tier.PERSONAL.value}"},
    )

    assert response.url == CHECKOUT_URL
    sent = parse_qs(sessions.calls[0].request.body)
    assert sent["customer"] == [ended.customer_id]
    assert sent["mode"] == ["subscription"]
    assert sent["line_items[0][price]"] == [f"price_{Tier.PERSONAL.value}"]
    assert not [key for key in sent if "trial" in key]


@pytest.mark.parametrize("price", ["price_unknown", ""])
def test_unknown_price_is_refused(client: Client, user: User, price: str) -> None:
    client.force_login(user)

    response = client.post(reverse("billing:choose_plan"), {"price": price})

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_choosing_a_plan_needs_an_account(client: Client) -> None:
    response = client.post(
        reverse("billing:choose_plan"),
        {"price": f"price_{Tier.PERSONAL.value}"},
    )

    assert response.url.startswith(reverse("account_login"))
