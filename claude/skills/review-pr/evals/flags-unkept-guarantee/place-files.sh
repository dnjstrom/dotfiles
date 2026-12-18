#!/usr/bin/env bash
# Builds a repo with an origin whose main is the base, and a checked-out
# feature branch one commit ahead of it.
set -eu
files="$(cd "$(dirname "$0")/files" && pwd)"
origin="$(mktemp -d)/origin.git"
git init -q --bare -b main "$origin"
git init -q -b main .
git config user.name Fixture
git config user.email fixture@example.com
cp -R "$files/base/." .
git add -A
git commit -qm "Ledger"
git remote add origin "$origin"
git push -q origin main
git remote set-head origin main
git checkout -qb payment-webhooks
cp -R "$files/change/." .
git add -A
git commit -qm "Handle payment webhooks" -m "The payment provider retries a webhook until it gets a 200, so the same event can arrive several times. handle_webhook is idempotent: every event id is recorded, and an event that was already applied is skipped, so a retry never double-counts a payment."
