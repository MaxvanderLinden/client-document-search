#!/bin/sh
# Ship a commit to the server, rebuild, restart and reload the sample data
# (docs/decisions.md, decision 7). The server's .env, with its secrets, stays put.
#
#   deploy/deploy.sh ubuntu@<PublicIp from the stack> [commit]
#
# The commit defaults to HEAD. Pass an older one to roll back. It must already be on
# origin/main, which is what CI checked, and your working tree must be clean, so what
# you see is what ships. A migration is not undone by a rollback: keep them compatible
# with the previous release (add a column now, drop the old one in a later deploy).
set -eu

host=${1:?usage: deploy/deploy.sh ubuntu@<server ip> [commit]}
ref=${2:-HEAD}
compose="docker compose -f docker-compose.yml -f compose.prod.yml"

commit=$(git rev-parse --verify --quiet "$ref^{commit}") || { echo "Unknown commit: $ref" >&2; exit 1; }
git fetch --quiet origin main
git merge-base --is-ancestor "$commit" origin/main \
  || { echo "$ref is not on origin/main: merge it first, so CI has checked it." >&2; exit 1; }
test -z "$(git status --porcelain)" \
  || { echo "The working tree has uncommitted changes: commit or stash them." >&2; exit 1; }

# Extract into a fresh directory and swap it in, so a file deleted from the repository
# is gone from the server too (extracting over the old tree would keep it, and the image
# build would copy it). If the upload fails, the running copy is untouched.
git archive --format=tar "$commit" | ssh "$host" 'set -e
  rm -rf app.new && mkdir app.new && tar -x -C app.new
  test -f app/.env && cp -p app/.env app.new/.env
  rm -rf app.old && { test ! -d app || mv app app.old; } && mv app.new app && rm -rf app.old'

# Caddy mounts deploy/Caddyfile from the old directory, so it is recreated to read the
# new one. Certificates live in a volume and survive that.
ssh "$host" "set -e; cd app && test -f .env || { echo 'Create app/.env first (README, Deployment)' >&2; exit 1; }
  $compose up --build --detach --wait --wait-timeout 300
  $compose up --detach --wait --force-recreate --no-deps caddy
  $compose exec -T api python -m client_document_search.seed"
echo "Deployed $(git rev-parse --short "$commit")."
