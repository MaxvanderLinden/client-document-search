# Deploying to Lightsail

How the live server is set up and updated. Why it is built this way:
[decision 7](../docs/decisions.md#7-deployment-one-lightsail-server-a-key-per-reviewer).

You need the AWS CLI signed in to your account. No domain is needed. Run the commands
from the repository root.

```bash
# 1. The server, its firewall and a static IP. SSH is open to your address only.
aws cloudformation deploy --region eu-central-1 --stack-name client-document-search \
  --template-file deploy/lightsail.yaml \
  --parameter-overrides SshCidr="$(curl -s https://checkip.amazonaws.com)/32"
aws cloudformation describe-stacks --region eu-central-1 \
  --stack-name client-document-search --query "Stacks[0].Outputs"   # PublicIp

# 2. Make a key for each reviewer:
uv run python scripts/new_api_key.py reviewer1
```

3. On the server (`ssh ubuntu@<PublicIp>`, with the Region's default key pair from the
   Lightsail console), create `~/app/.env`, readable only by you (`chmod 600`):

   ```bash
   POSTGRES_PASSWORD=<openssl rand -hex 32>
   SITE_ADDRESS=<PublicIp>
   API_KEY_HASHES='{"reviewer1": "<hash from step 2>"}'
   ANTHROPIC_API_KEY=<optional: a key from a workspace with a spend limit>
   QUERY_EXPANSION=true   # optional, needs ANTHROPIC_API_KEY: widens queries the concept list doesn't know
   ```

   To use your own SSH key instead, import it with `aws lightsail import-key-pair` and
   pass `KeyPairName=<its name>` in step 1. Lightsail names must be unique across
   resource types, so don't give it the stack's name.

4. Ship a commit, build, start and load the sample data. Run it again for every later
   deploy. The commit must be on `origin/main` and your working tree clean:

   ```bash
   deploy/deploy.sh ubuntu@<PublicIp>            # HEAD
   deploy/deploy.sh ubuntu@<PublicIp> <commit>   # roll back to an earlier commit
   ```

   A rollback doesn't undo migrations, so keep each one compatible with the release
   before it.

## Changing settings

`deploy/deploy.sh` keeps the server's `.env`, so a change to it (turning expansion on
or off, rotating a key) doesn't ship with a deploy. Edit it on the server, then
recreate the container, because a plain restart doesn't re-read it:

```bash
docker compose -f docker-compose.yml -f compose.prod.yml up -d api
```

To revoke a key, delete its entry from `.env` and run `deploy/deploy.sh` again.

## Certificate

Caddy gets the certificate on its first start; `docker compose logs caddy` on the server
shows `certificate obtained successfully`. To try it without Let's Encrypt's rate
limits, first add `ACME_CA=https://acme-staging-v02.api.letsencrypt.org/directory` to
`.env` (its certificates aren't trusted, so use `curl -k`), then remove it and redeploy.

Let's Encrypt issues IP certificates for about six days only, and Caddy renews them
halfway through. A renewal that keeps failing takes HTTPS down within three days.

## Taking it down

To delete everything and stop the charges:

```bash
aws cloudformation delete-stack --region eu-central-1 --stack-name client-document-search
```
