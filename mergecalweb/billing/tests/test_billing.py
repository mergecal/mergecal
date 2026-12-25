from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING

import pytest
from django.core import mail
from django.template.loader import render_to_string
from django.urls import reverse
from djstripe.models import Customer
from djstripe.models import Event
from djstripe.models import PaymentMethod
from djstripe.models import Product

from mergecalweb.users.models import User

if TYPE_CHECKING:
    from collections.abc import Callable

    import responses
    from django.http import HttpResponse
    from django.test import Client


@pytest.mark.django_db
def test_subscription_update_webhook_grants_business_tier(
    http: responses.RequestsMock,
    send_stripe_webhook: Callable[[dict], HttpResponse],
    stripe_event: Callable[[str], dict],
    user: User,
) -> None:
    event = stripe_event("customer.subscription.updated")
    subscription = event["data"]["object"]
    # Objects this test doesn't need; dj-stripe would fetch each from the API.
    subscription["default_payment_method"] = None
    subscription["latest_invoice"] = None
    subscription["pending_setup_intent"] = None

    Customer.objects.create(id=subscription["customer"], subscriber=user)
    Product.objects.create(
        id=subscription["plan"]["product"],
        name=User.SubscriptionTier.BUSINESS.label,
        active=True,
    )
    # dj-stripe re-fetches the subscription before running MergeCal's handler.
    http.get(
        f"https://api.stripe.com/v1/subscriptions/{subscription['id']}",
        json=subscription,
    )
    assert user.subscription_tier == User.SubscriptionTier.FREE

    response = send_stripe_webhook(event)

    assert response.status_code == HTTPStatus.OK
    user.refresh_from_db()
    assert user.subscription_tier == User.SubscriptionTier.BUSINESS


@pytest.mark.parametrize(
    ("days_left", "expected"),
    [(1, "1 day left."), (13, "13 days left.")],
)
def test_trial_banner_pluralizes_days_left(days_left: int, expected: str) -> None:
    html = render_to_string(
        "trialing.html",
        {"is_trial": True, "trial_days_left": days_left},
    )

    assert expected in html


@pytest.mark.django_db
def test_first_login_starts_business_trial_tier_immediately(
    client: Client,
    user: User,
) -> None:
    assert user.subscription_tier == User.SubscriptionTier.FREE

    client.force_login(user)

    user.refresh_from_db()
    assert user.subscription_tier == User.SubscriptionTier.BUSINESS


@pytest.mark.django_db
def test_checkout_without_known_customer_is_acknowledged(
    http: responses.RequestsMock,
    send_stripe_webhook: Callable[[dict], HttpResponse],
    stripe_event: Callable[[str], dict],
) -> None:
    event = stripe_event("checkout.session.completed")
    session = event["data"]["object"]
    # Objects this test doesn't need; dj-stripe would fetch each from the API.
    session["payment_intent"] = None
    http.get(
        f"https://api.stripe.com/v1/checkout/sessions/{session['id']}",
        json=session,
    )

    response = send_stripe_webhook(event)

    assert response.status_code == HTTPStatus.OK
    assert Event.objects.filter(id=event["id"]).exists()


@pytest.mark.django_db
def test_payment_method_attached_to_known_user_is_stored(
    http: responses.RequestsMock,
    send_stripe_webhook: Callable[[dict], HttpResponse],
    stripe_event: Callable[[str], dict],
    user: User,
) -> None:
    event = stripe_event("payment_method.attached")
    payment_method = event["data"]["object"]
    customer = Customer.objects.create(id=payment_method["customer"], subscriber=user)
    http.get(
        f"https://api.stripe.com/v1/payment_methods/{payment_method['id']}",
        json=payment_method,
    )

    response = send_stripe_webhook(event)

    assert response.status_code == HTTPStatus.OK
    assert PaymentMethod.objects.get(id=payment_method["id"]).customer == customer


@pytest.mark.django_db
def test_payment_method_attached_to_customer_without_user_is_acknowledged(
    http: responses.RequestsMock,
    send_stripe_webhook: Callable[[dict], HttpResponse],
    stripe_event: Callable[[str], dict],
) -> None:
    event = stripe_event("payment_method.attached")
    payment_method = event["data"]["object"]
    customer = Customer.objects.create(id=payment_method["customer"])
    http.get(
        f"https://api.stripe.com/v1/payment_methods/{payment_method['id']}",
        json=payment_method,
    )

    response = send_stripe_webhook(event)

    assert response.status_code == HTTPStatus.OK
    assert PaymentMethod.objects.get(id=payment_method["id"]).customer == customer


@pytest.mark.django_db
def test_payment_method_attached_without_customer_is_acknowledged(
    http: responses.RequestsMock,
    send_stripe_webhook: Callable[[dict], HttpResponse],
    stripe_event: Callable[[str], dict],
) -> None:
    event = stripe_event("payment_method.attached")
    payment_method = event["data"]["object"]
    payment_method["customer"] = None
    http.get(
        f"https://api.stripe.com/v1/payment_methods/{payment_method['id']}",
        json=payment_method,
    )

    response = send_stripe_webhook(event)

    assert response.status_code == HTTPStatus.OK
    assert PaymentMethod.objects.get(id=payment_method["id"]).customer is None


def _trial_will_end_event(
    http: responses.RequestsMock,
    stripe_event: Callable[[str], dict],
    **changes: object,
) -> dict:
    event = stripe_event("customer.subscription.trial_will_end")
    subscription = event["data"]["object"]
    subscription |= changes
    # Objects this test doesn't need; dj-stripe would fetch each from the API.
    subscription["default_payment_method"] = None
    subscription["latest_invoice"] = None
    subscription["pending_setup_intent"] = None
    Product.objects.create(
        id=subscription["plan"]["product"],
        name=User.SubscriptionTier.BUSINESS.label,
        active=True,
    )
    # dj-stripe re-fetches the subscription before running MergeCal's handler.
    http.get(
        f"https://api.stripe.com/v1/subscriptions/{subscription['id']}",
        json=subscription,
    )
    return event


@pytest.mark.django_db
def test_trial_will_end_webhook_emails_subscriber(
    http: responses.RequestsMock,
    send_stripe_webhook: Callable[[dict], HttpResponse],
    stripe_event: Callable[[str], dict],
    user: User,
) -> None:
    event = _trial_will_end_event(http, stripe_event)
    Customer.objects.create(id=event["data"]["object"]["customer"], subscriber=user)

    response = send_stripe_webhook(event)

    assert response.status_code == HTTPStatus.OK
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == [user.email]
    assert mail.outbox[0].subject == "Your MergeCal trial ends on December 4"
    [(html, _)] = mail.outbox[0].alternatives
    for content in (mail.outbox[0].body, html):
        assert reverse("billing:add_card") in content


@pytest.mark.parametrize(
    "changes",
    [{"status": "active"}, {"cancel_at_period_end": True}],
    ids=["already paying", "cancelled"],
)
@pytest.mark.django_db
def test_trial_will_end_webhook_leaves_people_who_decided_alone(
    http: responses.RequestsMock,
    send_stripe_webhook: Callable[[dict], HttpResponse],
    stripe_event: Callable[[str], dict],
    user: User,
    changes: dict,
) -> None:
    event = _trial_will_end_event(http, stripe_event, **changes)
    Customer.objects.create(id=event["data"]["object"]["customer"], subscriber=user)

    send_stripe_webhook(event)

    assert mail.outbox == []


@pytest.mark.django_db
def test_trial_will_end_webhook_leaves_people_with_a_card_alone(
    http: responses.RequestsMock,
    send_stripe_webhook: Callable[[dict], HttpResponse],
    stripe_event: Callable[[str], dict],
    user: User,
) -> None:
    event = _trial_will_end_event(http, stripe_event)
    customer = Customer.objects.create(
        id=event["data"]["object"]["customer"],
        subscriber=user,
    )
    customer.default_payment_method = PaymentMethod.objects.create(
        id="pm_card",
        type="card",
        customer=customer,
        billing_details={},
    )
    customer.save()

    send_stripe_webhook(event)

    assert mail.outbox == []


def _subscription_deleted_event(
    http: responses.RequestsMock,
    stripe_event: Callable[[str], dict],
    **changes: object,
) -> dict:
    event = stripe_event("customer.subscription.deleted")
    subscription = event["data"]["object"]
    # Objects this test doesn't need; dj-stripe would fetch each from the API.
    subscription["latest_invoice"] = None
    subscription["trial_end"] = subscription["ended_at"]
    subscription |= changes
    Product.objects.create(id=subscription["plan"]["product"], active=True)
    # dj-stripe re-fetches the subscription before running MergeCal's handler.
    http.get(
        f"https://api.stripe.com/v1/subscriptions/{subscription['id']}",
        json=subscription,
    )
    return event


@pytest.mark.django_db
def test_trial_that_runs_out_emails_a_way_back(
    http: responses.RequestsMock,
    send_stripe_webhook: Callable[[dict], HttpResponse],
    stripe_event: Callable[[str], dict],
    user: User,
) -> None:
    event = _subscription_deleted_event(http, stripe_event)
    Customer.objects.create(id=event["data"]["object"]["customer"], subscriber=user)

    send_stripe_webhook(event)

    [message] = mail.outbox
    assert message.to == [user.email]
    assert message.subject == "Your MergeCal trial has ended"
    [(html, _)] = message.alternatives
    for content in (message.body, html):
        assert reverse("pricing") in content


@pytest.mark.parametrize(
    "changes",
    [
        {"cancel_at_period_end": True},
        {"trial_end": 1793000000},
        {"trial_end": None},
        {"cancellation_details": {"reason": "payment_failed"}},
    ],
    ids=["cancelled it", "paid for a while", "never had a trial", "card failed"],
)
@pytest.mark.django_db
def test_other_endings_do_not_send_the_trial_ended_email(
    http: responses.RequestsMock,
    send_stripe_webhook: Callable[[dict], HttpResponse],
    stripe_event: Callable[[str], dict],
    user: User,
    changes: dict,
) -> None:
    event = _subscription_deleted_event(http, stripe_event, **changes)
    Customer.objects.create(id=event["data"]["object"]["customer"], subscriber=user)

    send_stripe_webhook(event)

    assert mail.outbox == []


@pytest.mark.django_db
def test_trial_will_end_webhook_for_customer_without_user_sends_nothing(
    http: responses.RequestsMock,
    send_stripe_webhook: Callable[[dict], HttpResponse],
    stripe_event: Callable[[str], dict],
) -> None:
    event = _trial_will_end_event(http, stripe_event)
    Customer.objects.create(id=event["data"]["object"]["customer"])

    response = send_stripe_webhook(event)

    assert response.status_code == HTTPStatus.OK
    assert mail.outbox == []


@pytest.mark.parametrize(
    "event_type",
    ["customer.subscription.deleted", "customer.subscription.paused"],
)
@pytest.mark.django_db
def test_subscription_end_webhook_drops_user_to_free_tier(
    event_type: str,
    http: responses.RequestsMock,
    send_stripe_webhook: Callable[[dict], HttpResponse],
    stripe_event: Callable[[str], dict],
    user: User,
) -> None:
    event = stripe_event(event_type)
    subscription = event["data"]["object"]
    # Objects this test doesn't need; dj-stripe would fetch each from the API.
    subscription["latest_invoice"] = None
    subscription["pending_setup_intent"] = None

    user.subscription_tier = User.SubscriptionTier.BUSINESS
    user.save()
    Customer.objects.create(id=subscription["customer"], subscriber=user)
    Product.objects.create(id=subscription["plan"]["product"], active=True)
    # dj-stripe re-fetches the subscription before running MergeCal's handler.
    http.get(
        f"https://api.stripe.com/v1/subscriptions/{subscription['id']}",
        json=subscription,
    )

    response = send_stripe_webhook(event)

    assert response.status_code == HTTPStatus.OK
    user.refresh_from_db()
    assert user.subscription_tier == User.SubscriptionTier.FREE


@pytest.mark.django_db
def test_subscription_end_webhook_without_user_is_acknowledged(
    http: responses.RequestsMock,
    send_stripe_webhook: Callable[[dict], HttpResponse],
    stripe_event: Callable[[str], dict],
) -> None:
    event = stripe_event("customer.subscription.deleted")
    subscription = event["data"]["object"]
    # Objects this test doesn't need; dj-stripe would fetch each from the API.
    subscription["latest_invoice"] = None

    Customer.objects.create(id=subscription["customer"])
    Product.objects.create(id=subscription["plan"]["product"], active=True)
    # dj-stripe re-fetches the subscription before running MergeCal's handler.
    http.get(
        f"https://api.stripe.com/v1/subscriptions/{subscription['id']}",
        json=subscription,
    )

    response = send_stripe_webhook(event)

    assert response.status_code == HTTPStatus.OK
