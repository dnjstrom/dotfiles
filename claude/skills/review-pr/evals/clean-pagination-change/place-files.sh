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
git commit -qm "List orders"
git remote add origin "$origin"
git push -q origin main
git remote set-head origin main
git checkout -qb paginate-orders
cp -R "$files/change/." .
git add -A
git commit -qm "Paginate list_orders" -m "The orders endpoint returns every order at once, which times out for large merchants. list_orders now returns one page (1-based, 50 per page by default)."
