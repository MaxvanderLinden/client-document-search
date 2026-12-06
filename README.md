# Client Document Search API

A search API over wealth-advisor clients and their documents. Clients are found by
fragments of their name, email or description, so `NevisWealth` finds
`john.doe@neviswealth.com`. Documents are found by their words, by the KYC concept they
satisfy (`address proof` finds a utility bill) and by meaning, using a local embedding
model, so no API key or external service is needed. With an Anthropic API key, it also
lists the facts a document states (type, issuer, dates, person, amounts) for filling in
forms.

The brief's `address proof` example works because a short, reviewed list of KYC
concepts widens it, and that list only knows the phrases it holds. What reaches beyond it
is meaning (the embedding model) and, optionally, Claude expansion; the measured gain
of each is under [Search quality](#search-quality).

Why it is built this way, and what each choice gives up:
[docs/decisions.md](docs/decisions.md).

## In short

- **What it does:** creates clients and their documents, and searches both with
  `GET /search`. With an Anthropic key it also lists a document's key facts. It is live
  at the server under [Deployment](#deployment).
- **How to run it:** `docker compose up --build --detach --wait` needs no keys, then
  open <http://localhost:8000/docs>. Details are under [Quick start](#quick-start).
- **What I'd cut for a simpler version:** LLM query expansion. It is off by default, and
  the concept list plus meaning search work without it. It is also the one part that
  sends queries to a third party.
- **What I'd do next:** a stored `tsvector` column for word search at larger sizes, search
  scoped to each advisor's clients, and a relevance set built from real advisor queries.
  Each is in [Design decisions and tradeoffs](#design-decisions-and-tradeoffs).

## Quick start

You need Docker with Compose. No `.env` file and no API keys are needed. This builds
and starts the stack, waits until it is healthy, then loads the sample data used below
(five fictional clients and ten KYC documents):

```bash
docker compose up --build --detach --wait \
  && docker compose exec api python -m client_document_search.seed
# Added 5 clients and 10 documents.
# API: http://localhost:8000 · Swagger: http://localhost:8000/docs
```

Migrations run when the API container starts. `docker compose logs -f api` follows the
logs, and `docker compose down` stops the stack (add `-v` to delete its data too).

Running the seed again adds only what is missing. Each sample document is annotated with the
search it demonstrates in [seed.py](src/client_document_search/seed.py). To change a
setting such as a relevance threshold, copy `.env.example` to `.env` and edit it.

## Assumptions

The brief leaves these open. Each one shapes the design, and changing it would change
the decision linked.

- **It runs with no API keys.** Search uses a local model, so no external service is
  needed and client documents never leave the deployment. Two optional features need
  an Anthropic key, and each is turned on separately: document summaries send each
  summarised document to Anthropic ([decision 6](docs/decisions.md#6-document-summaries)),
  and query expansion sends queries the KYC concept list doesn't know and that match
  no client by name or email ([decision 2](docs/decisions.md#2-document-matching)).
- **One advisor's book, with no user accounts.** Every search sees every client.
  Scoping search to each advisor's own clients is the first thing to add for real use.
- **Thousands of documents, not millions.** An exact vector scan is fast enough at
  this size, so there is no vector index yet. A statement still running after 5 s is
  cancelled and the search returns `503`, so a slow one can't hold a database connection.
  ([decision 2](docs/decisions.md#2-document-matching),
  [decision 3](docs/decisions.md#3-search-results-shape-merging-and-limits))
- **A client's `social_links` are `http` or `https` URLs.** They are checked, not
  parsed, so a link comes back exactly as it was sent.
- **Documents are English plain text, sent as JSON.** Full-text search stems English
  words and ignores accents. There is no file upload or OCR, and content is capped
  at 100,000 characters. ([decision 4](docs/decisions.md#4-relevance-cutoffs-and-long-documents))
- **Queries are matched as English.** A query in another language or script finds
  only documents that contain its words: the embeddings don't bridge languages, so
  `Erbschein` is as far from a certificate of inheritance as `pizza` is. With query
  expansion on, the model turns it into English phrases, and it finds that certificate.
  ([decision 2](docs/decisions.md#2-document-matching))
- **The spec is the contract.** Its paths and field names are kept as written.
  Responses only add fields, such as `created_at` on clients and the search result
  details. ([decision 3](docs/decisions.md#3-search-results-shape-merging-and-limits))

## Example queries

Every response below was copied from a run against the compose stack, after seeding.
The sample clients and documents have fixed ids; the ids of what you create, and the
timestamps, will differ on your machine. The searches in example 4 pipe through [jq](https://jqlang.org/) to keep them
short.

### 1. Create a client: `201 Created`

```bash
curl -s -X POST localhost:8000/clients -H 'Content-Type: application/json' -d '{
  "first_name": "Emma", "last_name": "Keller", "email": "Emma.Keller@example.ch",
  "description": "Retired surgeon in Basel; planning a family foundation.",
  "social_links": ["https://www.linkedin.com/in/emma-keller-example"]}'
```

```json
{
  "id": "088c7a3b-6a64-49bd-ac7b-ca0680999171",
  "first_name": "Emma",
  "last_name": "Keller",
  "email": "emma.keller@example.ch",
  "description": "Retired surgeon in Basel; planning a family foundation.",
  "social_links": ["https://www.linkedin.com/in/emma-keller-example"],
  "created_at": "2026-12-03T20:12:39.659695Z"
}
```

Emails are stored lower-cased, so the same address in any case is a duplicate.

### 2. Add a document: `201 Created`

```bash
CLIENT_ID=088c7a3b-6a64-49bd-ac7b-ca0680999171   # the id returned above
curl -s -X POST "localhost:8000/clients/$CLIENT_ID/documents" \
  -H 'Content-Type: application/json' -d '{
  "title": "Water bill Q3 2026",
  "content": "Water and wastewater charges for Rheinweg 8, 4058 Basel, July to September 2026. Customer: Emma Keller. Amount due: CHF 212.40."}'
```

```json
{
  "id": "d1610bc8-29a8-4bdc-92ce-41308b79b47b",
  "client_id": "088c7a3b-6a64-49bd-ac7b-ca0680999171",
  "title": "Water bill Q3 2026",
  "content": "Water and wastewater charges for Rheinweg 8, 4058 Basel, July to September 2026. Customer: Emma Keller. Amount due: CHF 212.40.",
  "created_at": "2026-12-03T20:12:39.831539Z"
}
```

The document is searchable as soon as the `201` returns. It shows up in example 4.

Both `201`s carry a `Location` header with the new resource's path, and a `GET` on it
returns the same body: `GET /clients/{client_id}` and
`GET /clients/{client_id}/documents/{document_id}`.

### 3. `NevisWealth` finds the client by email domain

```bash
curl -s 'localhost:8000/search?q=NevisWealth'
```

```json
[
  {
    "type": "client",
    "client": {
      "id": "65f8713f-5f09-4d79-9a41-a65c5719ea6a",
      "first_name": "John",
      "last_name": "Doe",
      "email": "john.doe@neviswealth.com",
      "description": "Long-standing private banking client; prefers quarterly reviews in person.",
      "social_links": ["https://www.linkedin.com/in/john-doe-example"],
      "created_at": "2026-12-03T20:12:12.873271Z"
    },
    "matched_on": ["email"]
  }
]
```

`nevis wealth` and `NEVISWEALTH` return the same result.

### 4. `address proof` finds documents that prove an address

```bash
curl -s 'localhost:8000/search?q=address%20proof' \
  | jq '[.[] | {title: .document.title, client: .client.last_name, matched_on, expanded_from}]'
```

```json
[
  { "title": "Council tax bill 2026/27",          "client": "Shah",    "matched_on": ["title", "content"], "expanded_from": ["proof of address"] },
  { "title": "Tenancy agreement Lausanne",        "client": "Laurent", "matched_on": ["title", "content"], "expanded_from": ["proof of address"] },
  { "title": "Bank statement Q1 2026",            "client": "Müller",  "matched_on": ["title", "content"], "expanded_from": ["proof of address"] },
  { "title": "Water bill Q3 2026",                "client": "Keller",  "matched_on": ["title"],            "expanded_from": ["proof of address"] },
  { "title": "Limmat Energie invoice March 2026", "client": "Doe",     "matched_on": ["content"],          "expanded_from": ["proof of address"] }
]
```

None of these documents contains the words `address proof`. The query names the KYC
concept *proof of address*, which is widened to the document types that satisfy it. The
utility bill ranks last because the phrase appears only in its content, and title
matches weigh more. A full document result, `jq '.[-1]'`:

```json
{
  "type": "document",
  "document": {
    "id": "667c826d-a885-45b4-abfc-12e9e04b1ff8",
    "client_id": "65f8713f-5f09-4d79-9a41-a65c5719ea6a",
    "title": "Limmat Energie invoice March 2026",
    "content": "Utility bill for electricity supplied to Seestrasse 12, 8002 Zurich, for 1 to 31 March 2026. Account holder: John Doe. Amount due: CHF 84.20, payable by 30 April 2026.",
    "created_at": "2026-12-05T10:54:28.126572Z"
  },
  "client": {
    "id": "65f8713f-5f09-4d79-9a41-a65c5719ea6a",
    "first_name": "John",
    "last_name": "Doe"
  },
  "snippet": "**Utility** **bill** for **electricity** supplied to Seestrasse 12, 8002 Zurich, for 1 to 31 March 2026. Account holder: John Doe. Amount due: CHF 84.20, payable by 30 April",
  "matched_on": ["content"],
  "expanded_from": ["proof of address"],
  "expanded_by": "concept list"
}
```

A query can also match by meaning alone. `home appraisal` shares no word with the
*Property valuation report* and is not a listed concept, but it finds that report with
`"matched_on": ["meaning"]`.

To search one client's documents only, find the client, then pass their `id` as
`client_id`. Here, Müller's documents that prove an address:

```bash
MULLER_ID=$(curl -s -G localhost:8000/search --data-urlencode 'q=Müller' \
  | jq -r '.[] | select(.type == "client") | .client.id')
curl -s -G localhost:8000/search --data-urlencode 'q=address proof' \
  --data-urlencode "client_id=$MULLER_ID" \
  | jq '[.[] | {title: .document.title, client: .client.last_name}]'
```

```json
[
  { "title": "Bank statement Q1 2026", "client": "Müller" }
]
```

An unknown `client_id` returns `404 {"detail":"Client not found"}`, not `[]`.

With `QUERY_EXPANSION=true` and `ANTHROPIC_API_KEY` in `.env`, a query the concept list
doesn't know, and that names no client, is widened by Claude Haiku 5.5. Without it,
both of these return `[]`:

```bash
for q in landlord Erbschein; do
  curl -s -G localhost:8000/search --data-urlencode "q=$q" \
    | jq -c '.[] | {title: .document.title, expanded_from, expanded_by}'
done
```

```json
{"title":"Tenancy agreement Lausanne","expanded_from":["proof of rental or landlord details"],"expanded_by":"claude-haiku-5-5"}
{"title":"Certificate of inheritance","expanded_from":["German certificate of inheritance"],"expanded_by":"claude-haiku-5-5"}
```

The first search for a query waits for the model, about a second; repeats are cached.
The model's wording varies from run to run.

### 5. No match returns an empty list

```bash
curl -s 'localhost:8000/search?q=pizza'   # 200 []
curl -s 'localhost:8000/search?q=%25'     # 200 [] (a literal "%", not a wildcard)
```

### 6. Errors

```bash
# 409: the email from example 1, in a different case
curl -s -X POST localhost:8000/clients -H 'Content-Type: application/json' \
  -d '{"first_name": "Emma", "last_name": "Keller", "email": "emma.keller@EXAMPLE.ch"}'
{"detail":"A client with this email already exists"}

# 404: unknown client
curl -s -X POST localhost:8000/clients/00000000-0000-0000-0000-000000000000/documents \
  -H 'Content-Type: application/json' -d '{"title": "x", "content": "y"}'
{"detail":"Client not found"}

# 422: a blank query (also an invalid email, a missing field, or a query over 500 characters)
curl -s 'localhost:8000/search?q=%20%20'
{"detail":[{"type":"string_too_short","loc":["query","q"],"msg":"String should have at least 1 character","input":"  ","ctx":{"min_length":1}}]}
```

### 7. A document's key facts: needs an API key

`GET /clients/{client_id}/documents/{document_id}/summary` returns the facts a document
states and a one-line description. Claude Haiku 5.5 writes them on the first request,
and they are stored for later ones. Without a key it returns 503, and nothing else
changes:

```bash
# John Doe's electricity bill, from the sample data. For another document, use
# client.id and document.id from a search result.
curl -s localhost:8000/clients/65f8713f-5f09-4d79-9a41-a65c5719ea6a/documents/667c826d-a885-45b4-abfc-12e9e04b1ff8/summary
{"detail":"Summaries are not configured: set ANTHROPIC_API_KEY"}
```

To turn summaries on, add `ANTHROPIC_API_KEY=...` to `.env` and run `docker compose up -d`.
Each document you summarise is then sent to Anthropic and billed to that key, about
$0.0003 per document, once. Swagger shows the response shape with an example. Generated
facts can be wrong, so each response names the model that wrote them.

Every route lists its status codes, limits and result shapes in
[Swagger](http://localhost:8000/docs). Its "Try it out" offers the searches above, John
Doe's id for adding a document, and his record and electricity bill to read back or
summarise, ready to run against the sample data.

## How search works

```
                ┌─ clients ── every query word in name, email or description,
                │             or a close typo of the name or email ────────────── ranked by tier ─┐
GET /search?q= ─┤                                                                                 ├─ clients, then documents
                └─ documents ─┬─ words: full-text search + KYC concept terms ─┐                   │  (at most 10 of each)
                              │  (opt-in: a model's terms, for other queries)  │                   │
                              └─ meaning: embedding similarity ≥ 0.25 ────────┴─ rank fusion ─────┘
```

- **Clients** match on substrings, so a brand hidden in an email domain is found. Case
  and accents are ignored, and trigram similarity catches typos. Exact matches rank
  above name and email matches, then description matches, then typos.
  ([decision 1](docs/decisions.md#1-client-matching-and-ranking))
- **Documents** are ranked twice and the two rankings are fused. Postgres full-text
  search finds the words, with title above content. A short, reviewed list of KYC
  concepts widens queries like `address proof`. Optionally, Claude Haiku 5.5 widens a
  query the list doesn't know, such as `landlord`, unless it names a client; if it
  fails or takes over 2 s, search goes on without it. A local model2vec model finds documents by meaning, with
  vectors stored in pgvector. ([decision 2](docs/decisions.md#2-document-matching))
- **Results** are one list: clients first, then documents. Each item says why it
  matched (`matched_on`, `expanded_from`, `expanded_by`, `snippet`), and document
  items name their client.
  ([decision 3](docs/decisions.md#3-search-results-shape-merging-and-limits))
- **Cutoffs**: a weak meaning-only match is dropped, so unrelated queries return `[]`.
  Whole documents are embedded, with no chunking.
  ([decision 4](docs/decisions.md#4-relevance-cutoffs-and-long-documents))
- **Ingestion**: a document is embedded before it is stored, so it is searchable when
  the `201` returns. The model is built into the image and needs no network.
  ([decision 5](docs/decisions.md#5-ingestion-timing))

## Search quality

Two examples can't show whether search is good, so [evaluation/](evaluation/) scores
document search on 29 labelled queries over 32 fictional KYC documents, separate from
the sample data. I wrote the labels before running search on them. Queries are of
four kinds: the document's own **words** (`trust deed`), a KYC **concept** on the list
(`address proof`), **other** wording that is on neither (`inheritance` for a grant of
probate), and **unrelated** queries (`pizza`), where the right answer is `[]`.

```bash
uv run python -m evaluation --misses    # needs the db; prints the table and every miss
```

The Claude row runs only when `ANTHROPIC_API_KEY` is set; it sends the 23 queries the
concept list doesn't know to Anthropic, for a fraction of a cent.

| Variant (threshold 0.25) | Recall | words | concept | other | MRR | Precision | Unrelated → [] |
| --- | --- | --- | --- | --- | --- | --- | --- |
| words | 0.40 | 1.00 | 0.00 | 0.00 | 0.40 | 1.00 | 4/4 |
| words + concepts | 0.55 | 1.00 | 0.63 | 0.00 | 0.64 | 0.94 | 4/4 |
| meaning | 0.57 | 1.00 | 0.13 | 0.39 | 0.64 | 0.54 | 4/4 |
| **all three (shipped)** | **0.69** | 1.00 | 0.63 | 0.39 | **0.80** | **0.64** | 4/4 |
| all three + Claude expansion (opt-in) | 0.85 | 1.00 | 0.63 | 0.83 | 0.96 | 0.65 | 4/4 |

Recall is the share of relevant documents returned, MRR rewards a relevant one near
the top, and precision is the share of returned documents that are relevant.

- **Each part earns its place.** The concept list lifts recall on concept queries
  such as `address proof` from 0.13 (meaning alone) to 0.63. Without Claude, only
  meaning finds anything for other wording, such as the marriage certificate for `wedding`.
- **The concept list only matches the phrases it holds.** It misses a lease, a
  German registration certificate and a probate grant. I left it as it is: adding
  those phrases would fit the list to this test set.
- **Claude expansion covers the other wording.** With `QUERY_EXPANSION=true`, recall
  on other wording rises from 0.39 to 0.83, and precision holds. It is off by default:
  it sends those queries to Anthropic and adds about a second to each new one.
- **Most of the noise comes from meaning.** The embedding model returns documents on
  related topics, such as tax returns for `council tax`.
- **The threshold stays at 0.25.** At 0.2, recall rises to 0.87 but half the results
  are wrong. At 0.15, an unrelated query starts returning documents.

A slow test fails if the shipped scores drop below these. 29 queries by one author
can catch a regression or compare variants, but tuning needs real advisor queries.
([decision 8](docs/decisions.md#8-measuring-search-quality))

## Design decisions and tradeoffs

[docs/decisions.md](docs/decisions.md) records each decision with the alternatives
considered and what the choice costs. The main tradeoffs:

- **The concept list over a smarter model.** Every embedding model tried ranked the
  utility bill 6th of 9 for `address proof`. A reviewed list passes the brief's example
  deterministically and offline. The cost: without a key only listed concepts expand, and
  a new one is a code change. With `QUERY_EXPANSION` on, Claude Haiku 5.5 widens the
  rest, but those queries go to Anthropic and a new one waits about a second.
- **A local model over a hosted one.** No key, about 1 ms per query, and client documents
  never leave the deployment. The cost: weaker at paraphrase than hosted embeddings.
- **Clients before documents** rather than one blended ranking: their scores come from
  different methods and aren't comparable. A weak client match can rank above a strong
  document match.
- **Key facts on request, not at upload.** Uploads never wait on, or fail because of, an
  external service. The cost: the first summary request waits a few seconds. Without a
  key there is no fallback: an extracted summary of a one-sentence document would only
  repeat it.

With more time, or at production scale: an evaluation set of real advisor queries to
tune the thresholds, chunking for long documents, an HNSW index once exact vector scans
are slow, and search scoped to each advisor's own clients.

One improvement I measured and left out: a stored `tsvector` column for word search.
Today the ranking recomputes each matching document's text vector, which took 15 to 39 s
on 40,000 synthetic documents, about half matching. Ranking from a stored vector took
0.3 to 2 s. I left it out because it adds a table-rewriting migration for a size this
README doesn't claim, and the 5 s statement timeout (above) bounds the damage until then.
([decision 3](docs/decisions.md#3-search-results-shape-merging-and-limits))

**One server running the same stack, over a managed AWS one.** The deployment is the
compose stack reviewers run locally, behind HTTPS and an API key, for $12 a month. The
cost: one server to keep updated, with no failover.
([decision 7](docs/decisions.md#7-deployment-and-credentials))

## Development

You need [Docker](https://docs.docker.com/get-docker/) with Compose, and
[uv](https://docs.astral.sh/uv/getting-started/installation/). uv installs the
pinned Python version and every dependency, including the Postgres client
library, so nothing else is needed on the host.

```bash
uv sync                                  # Python 3.14 + locked dependencies
docker compose up -d --wait db           # Postgres on localhost:5432
uv run pytest                            # unit + integration tests
uv run pytest -m "not integration"       # unit tests only, no database
uv run pytest -m slow                    # the real embedding model (downloads it once)
uv run python -m evaluation --misses     # search quality on a labelled set: evaluation/
uv run fastapi dev --entrypoint client_document_search.main:app   # API on the host
```

Each search logs one line (`docker compose logs api`): result counts and where the time
went, but never the query text. This is `address proof` on the sample data:

```
search query_words=2 scoped=false clients=0 documents=4 total_ms=44.4 clients_ms=17.4 words_ms=8.9 embedding_ms=0.5 meaning_ms=2.5 load_ms=12.8
```

Integration tests apply the migrations to the database themselves. Each test runs
inside a transaction that is rolled back afterwards, so nothing it writes is kept.
Tests run against a separate `app_test` database on the same server (created
automatically), never the dev database. To use another database, set `TEST_DATABASE_URL`.

Tests use a deterministic fake embedder, which checks the wiring but proves nothing
about relevance. The brief's `address proof` example passes through the concept list,
which needs no model. The real model has its own tests under `-m slow`: related queries
clear the similarity cutoff, while `pizza` and the closest wrong match measured stay
below it.

The full check that CI runs:

```bash
uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pytest
uv run python scripts/lint_migrations.py   # Squawk, on each migration's SQL
```

Type checking is pyright in strict mode. pyright is the engine behind VS Code's
Pylance and reads `[tool.pyright]` in `pyproject.toml`, so the editor shows the same
errors as CI.

To run the fast checks (everything except integration tests) before every commit:

```bash
git config core.hooksPath .githooks
```

## Project structure

```
src/client_document_search/
  main.py                    app factory; loads the embedding model once at startup,
                             and the Claude clients for summaries and query expansion
                             when they are turned on
  config.py                  settings, read from the environment
  auth.py                    API keys: checked on every route but /health and the docs
  models.py                  SQLAlchemy models: Client, Document, DocumentSummary
  schemas.py                 API request and response models, with length limits
  embeddings.py              Embedder protocol and the model2vec implementation
  summaries.py               Summariser protocol and the Claude implementation
  query_expander.py          QueryExpander protocol, the Claude implementation and its cache
  timing.py                  times each search stage, for its log line
  seed.py                    sample data
  api/                       routers: clients, summaries, search, health
  services/
    clients.py               create and read clients and their documents
    search.py                runs both searches and merges the results
    client_search.py         client matching and ranking
    document_search.py       full-text + embedding search, rank fusion, snippets
    query_expansion.py       the KYC concept list
    summaries.py             a document's key facts: stored, or generated and stored
migrations/                  Alembic; each migration is linted with Squawk
evaluation/                  labelled queries over 32 KYC documents; scores each search variant
tests/unit/, tests/integration/
scripts/new_api_key.py       makes an API key and the hash the server stores
compose.prod.yml             production overrides: Caddy for HTTPS, no other ports, keys required
deploy/                      the Lightsail server (CloudFormation) and its security rules
                             (cfn-guard), Caddyfile, deploy script
docs/decisions.md            design decisions and tradeoffs
```

## Deployment

Live at **<https://52.59.130.187>** ([Swagger](https://52.59.130.187/docs)): one
Lightsail server in Frankfurt running the stack above, behind HTTPS with a publicly
trusted certificate for its IP address
([decision 7](docs/decisions.md#7-deployment-and-credentials)). Reviewers get their own
API key privately: it is never in this repository. Send it on every request except
`/health` and the docs, or use **Authorize** in Swagger:

```bash
curl -H "Authorization: Bearer $API_KEY" "https://52.59.130.187/search?q=NevisWealth"
```

Two optional features call Anthropic, and both are on there, on a key with a spend limit.
Summaries send the text of each document you summarise
([decision 6](docs/decisions.md#6-document-summaries)). Query expansion sends a query
the KYC concept list doesn't know and no client matches, such as `Erbschein`
([decision 2](docs/decisions.md#2-document-matching)). Everything else runs on the
server alone.

Known limit: there is no rate limit per API key. A key holder can send as many summary
requests, and, with expansion on, as many unfamiliar queries, as they like, and each one
calls Anthropic. The spend limit on the Anthropic key is the only cap.

To deploy it yourself, you need the AWS CLI signed in to your account. No domain is
needed:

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

   `deploy/deploy.sh` keeps the server's `.env`, so a change to it (turning expansion on
   or off, rotating a key) doesn't ship with a deploy. Edit it on the server, then
   recreate the container, because a plain restart doesn't re-read it:

   ```bash
   docker compose -f docker-compose.yml -f compose.prod.yml up -d api
   ```

Caddy gets the certificate on its first start; `docker compose logs caddy` on the server
shows `certificate obtained successfully`. To try it without Let's Encrypt's rate
limits, first add `ACME_CA=https://acme-staging-v02.api.letsencrypt.org/directory` to
`.env` (its certificates aren't trusted, so use `curl -k`), then remove it and redeploy.

To revoke a key, delete its entry from `.env` and run `deploy/deploy.sh` again. To take
everything down and stop the charges:
`aws cloudformation delete-stack --region eu-central-1 --stack-name client-document-search`.
