---
name: run-app
description: Use in a cloud session to run the app and check a change in a browser, with or without Stripe.
---

Run `.claude/skills/run-app/start.sh`, then log in at http://localhost:8000 as `dev` /
`mergecal-dev` (superuser, Business tier). Emails are printed to `/tmp/django.log`. Hide the
debug toolbar by setting the cookie `djdt=hide`.

For billing or sign-up work, add `--stripe`:

- Sign up a new user in the browser to get a real sandbox customer and trial. `dev` has a
  fake customer, so the pricing and billing pages fail for it.
- `stripe` commands need `export STRIPE_API_KEY="$STRIPE_TEST_SECRET_KEY"`.
- The sandbox is shared, so ignore events for customers that aren't in this database.
- When you finish, run `stripe customers delete <id> --confirm` for each customer you created.
