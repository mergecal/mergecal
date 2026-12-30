#!/bin/bash
# Starts the app in a cloud session with one login. Pass --stripe to also load the Stripe
# sandbox's prices and forward its webhooks. Safe to re-run.
set -euo pipefail

[ "${CLAUDE_CODE_REMOTE:-}" = "true" ] || { echo "Cloud sessions only." >&2; exit 1; }
cd "$(dirname "$0")/../../.."
CLAUDE_PROJECT_DIR="$PWD" .claude/hooks/session-start.sh

export DJANGO_EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
uv run python manage.py migrate --verbosity 0
uv run python manage.py shell --verbosity 0 <<'PY'
import random

from allauth.account.models import EmailAddress
from django.db import connection
from djstripe.models import Customer

from mergecalweb.users.models import User

if not User.objects.exists():
    # dj-stripe matches a customer to the local user whose ID is in its metadata, and
    # every database on the sandbox sees every event, so IDs must not start at 1.
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT setval(pg_get_serial_sequence('users_user', 'id'), %s)",
            [random.randrange(10**6, 2 * 10**9)],
        )

    user = User.objects.create_superuser("dev", "dev@example.com", "mergecal-dev")
    user.subscription_tier = User.SubscriptionTier.BUSINESS
    user.save()
    EmailAddress.objects.create(
        user=user, email=user.email, verified=True, primary=True
    )
    # Login calls Stripe for any user without a customer.
    Customer.objects.create(
        id="cus_local_dev", email=user.email, subscriber=user, livemode=False
    )

PY

if ! curl -s -o /dev/null localhost:8000; then
  setsid nohup uv run python manage.py runserver 127.0.0.1:8000 </dev/null >/tmp/django.log 2>&1 &
  curl -s -o /dev/null --retry 30 --retry-delay 1 --retry-connrefused localhost:8000
fi
echo "App: http://localhost:8000 (log in as dev / mergecal-dev). Log and emails: /tmp/django.log"

[ "${1:-}" = "--stripe" ] || exit 0

[[ "${STRIPE_TEST_SECRET_KEY:-}" == ?k_test_* ]] || { echo "STRIPE_TEST_SECRET_KEY is not a test key." >&2; exit 1; }
export STRIPE_API_KEY="$STRIPE_TEST_SECRET_KEY"
command -v stripe >/dev/null || npm install --global --silent @stripe/cli@1.57.0

uv run python manage.py shell --verbosity 0 <<'PY'
from django.conf import settings
from django.core.management import call_command
from djstripe.models import Account
from djstripe.models import WebhookEndpoint

if not WebhookEndpoint.objects.filter(id="we_local").exists():
    account = Account.get_or_retrieve_for_api_key(settings.STRIPE_SECRET_KEY)
    # Without Plan, the first webhooks race to insert the same plan and deadlock.
    call_command("djstripe_sync_models", "Product", "Price", "Plan")
    WebhookEndpoint.objects.create(
        id="we_local",
        livemode=False,
        enabled_events=["*"],
        url="http://localhost:8000/djstripe/webhook/",
        djstripe_owner_account=account,
    )

PY

if ! pgrep -f "stripe listen" >/dev/null; then
  uuid="$(psql mergecalweb -tAc "SELECT djstripe_uuid FROM djstripe_webhookendpoint WHERE id = 'we_local'")"
  secret="$(stripe listen --print-secret)"
  setsid nohup stripe listen --all-snapshot \
    --forward-to "localhost:8000/djstripe/webhook/$uuid/" \
    --headers "x-djstripe-webhook-secret: $secret" </dev/null >/tmp/stripe.log 2>&1 &
  timeout 30 bash -c 'until grep -qs "Ready!" /tmp/stripe.log; do sleep 0.5; done' \
    || { echo "Webhook forwarding did not start. See /tmp/stripe.log." >&2; exit 1; }
fi
echo "Stripe webhooks are forwarding. Log: /tmp/stripe.log"
