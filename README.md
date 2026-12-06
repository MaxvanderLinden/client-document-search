# Client Document Search API

A search API over wealth-advisor clients and their documents. Clients are found by
fragments of their name, email or description, so `NevisWealth` finds
`john.doe@neviswealth.com`. Documents are found by their words, by the KYC concept they
satisfy (`address proof` finds a utility bill) and by meaning, using a local embedding
model, so no API key or external service is needed. With an Anthropic API key, it also
lists the facts a document states (type, issuer, dates, person, amounts) for filling in
forms.

## In short

- **Try it:** live at <https://52.59.130.187/docs>, with an API key sent to you
  privately ([Deployment](#deployment)). Locally, `docker compose up --build --detach
  --wait` needs no keys ([Quick start](#quick-start)).
- **How it finds documents:** two rankings, fused: words (Postgres full-text search,
  widened by three reviewed KYC concepts such as *proof of address*) and meaning
  (local embeddings in pgvector). Claude widens other wording; it is on in the
  deployment, and off locally so no key is needed. [Search quality](#search-quality)
  measures what each adds.
- **What I'd do next:** tenant isolation with an audit log, a relevance feedback
  loop with tracing, and a reranker to cut the wrong results. The full, ordered list
  is under [What I'd do next](#what-id-do-next).
- **Why it is built this way:** [docs/decisions.md](docs/decisions.md) records each
  decision, the alternatives considered and what the choice gives up.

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

## Example queries

Every response below was copied from a run against the compose stack, after seeding.
The sample clients and documents have fixed ids; the ids of what you create, and the
timestamps, will differ on your machine. Some searches pipe through
[jq](https://jqlang.org/) to keep them short.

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

### 5. Search one client's documents

Find the client, then pass their `id` as `client_id`. Here, Müller's documents that
prove an address:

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

### 6. No match returns an empty list

```bash
curl -s 'localhost:8000/search?q=pizza'   # 200 []
curl -s 'localhost:8000/search?q=%25'     # 200 [] (a literal "%", not a wildcard)
```

### 7. Errors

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

### 8. Other wording: optional Claude expansion

Query expansion is off by default, so the stack runs with no key; it is on in the
[deployment](#deployment). With `QUERY_EXPANSION=true` and `ANTHROPIC_API_KEY` in
`.env`, Claude Haiku 5.5 turns a query that names none of the three reviewed concepts
into a concept of its own and up to 8 phrases, which are searched the same way.
Without it, both of these return `[]`:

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

What it costs:

- **The query goes to Anthropic.** A query that matches a client by name or email names
  a person, so it is not sent.
- **A new query waits about a second for the model.** Repeats are cached in memory. If
  the model fails or takes over 2 s, search goes on without it.
- **The model's wording varies from run to run.**

([decision 9](docs/decisions.md#9-query-expansion-by-a-model))

### 9. A document's key facts: needs an API key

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
([decision 6](docs/decisions.md#6-document-summaries))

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
- **Documents** are ranked twice and the two rankings are fused by reciprocal rank
  fusion. Postgres full-text search finds the words, with title above content, and
  three reviewed KYC concepts (proof of address, proof of identity, source of wealth)
  widen queries like `address proof`. A local model2vec model finds documents by
  meaning, with vectors stored in pgvector. Optionally, Claude widens other queries
  ([example 8](#8-other-wording-optional-claude-expansion)).
  ([decision 2](docs/decisions.md#2-document-matching), [decision 9](docs/decisions.md#9-query-expansion-by-a-model))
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
- **The three concepts miss documents phrased differently:** a lease, a
  German registration certificate and a probate grant. I left the list as it is: adding
  those phrases would fit the list to this test set.
- **Claude expansion covers the other wording.** Recall on other wording rises from
  0.39 to 0.83, and precision holds. It is off by default
  ([example 8](#8-other-wording-optional-claude-expansion) says why).
- **Most of the noise comes from meaning.** The embedding model returns documents on
  related topics, such as tax returns for `council tax`.
- **The threshold stays at 0.25.** At 0.2, recall rises to 0.87 but half the results
  are wrong. At 0.15, an unrelated query starts returning documents.

CI fails if the shipped scores drop below these. 29 queries by one author can catch a
regression or compare variants, but tuning needs real advisor queries.
([decision 8](docs/decisions.md#8-measuring-search-quality))

## Assumptions and tradeoffs

Where the brief leaves a question open, this is what I assumed, and these are the main
choices with what they cost. Each links to the decision that would change with it.

- **It runs with no API keys.** Search uses a local embedding model: about 1 ms per
  query, and client documents never leave the deployment. The cost: it is weaker at
  paraphrase than hosted embeddings. The two features that call Anthropic,
  [query expansion](#8-other-wording-optional-claude-expansion) and
  [summaries](#9-a-documents-key-facts-needs-an-api-key), are each turned on separately.
  ([decision 2](docs/decisions.md#2-document-matching))
- **Reviewed concepts for KYC terms, a model for other wording.** For `address proof`,
  each of four local embedding models compared ranks the utility bill 5th to 7th of
  10: the link is domain knowledge. Three reviewed concepts give the same answer every time, offline, for the
  terms compliance depends on; Claude covers the rest when it is on. The cost: without
  a key only those three expand, and a new one is a code change.
  ([decision 2](docs/decisions.md#2-document-matching),
  [decision 9](docs/decisions.md#9-query-expansion-by-a-model))
- **One advisor's book, with no user accounts.** Every search sees every client.
- **Thousands of documents, not millions.** An exact vector scan is fast enough at
  this size, so there is no vector index yet. A statement still running after 5 s is
  cancelled and the search returns `503`, so a slow one can't hold a database connection.
  ([decision 3](docs/decisions.md#3-search-results-shape-merging-and-limits))
- **English plain text, sent as JSON.** Full-text search stems English words and
  ignores accents. There is no file upload or OCR, and content is capped at 100,000
  characters. A query in another language finds only documents that contain its words:
  the embeddings don't bridge languages, so `Erbschein` is no closer to a certificate
  of inheritance than `pizza` is, unless query expansion is on.
  ([decision 2](docs/decisions.md#2-document-matching),
  [decision 4](docs/decisions.md#4-relevance-cutoffs-and-long-documents))
- **Clients before documents,** rather than one blended ranking: their scores come from
  different methods and aren't comparable. A weak client match can rank above a strong
  document match. ([decision 3](docs/decisions.md#3-search-results-shape-merging-and-limits))
- **Key facts on request, not at upload.** Uploads never wait on, or fail because of, an
  external service. The cost: the first summary request waits a few seconds. Without a
  key there is no fallback: an extracted summary of a one-sentence document would only
  repeat it. ([decision 6](docs/decisions.md#6-document-summaries))
- **The spec is the contract.** Its paths and field names are kept as written.
  Responses only add fields, such as `created_at` on clients and the search result
  details. A client's `social_links` must be `http` or `https` URLs; they are checked,
  not parsed, so a link comes back exactly as it was sent.
  ([decision 3](docs/decisions.md#3-search-results-shape-merging-and-limits))

## What I'd do next

In order:

1. **Tenant isolation and an audit log.** A firm id on every row, enforced by
   Postgres row-level security, then advisor accounts with search scoped to each
   advisor's clients, and a record of who read which client's documents. Today every
   API key sees every client.
   ([decision 7](docs/decisions.md#7-deployment-and-credentials))
2. **A relevance feedback loop, with tracing.** Tuning the 0.25 cutoff and the
   concepts needs real advisor queries, and today none are logged. An opt-in query
   log kept for a short time, or advisors marking results right or wrong, would supply
   them. Traces per search stage and per model call (latency, cost, failures, cache
   hits) and the share of searches that return nothing show where to look.
   ([decision 8](docs/decisions.md#8-measuring-search-quality))
3. **A reranker on the fused top 50,** a cross-encoder or Claude, to cut the wrong
   results: precision is 0.64, and most of the noise comes from meaning. Kept only if
   the evaluation shows it helps.
   ([decision 2](docs/decisions.md#2-document-matching))
4. **A rate limit per API key.** Each summary request, and each new query that expansion
   sends, calls Anthropic. Today the spend limit on the Anthropic key is the only cap.
   ([decision 7](docs/decisions.md#7-deployment-and-credentials))
5. **Models chosen for where the data may go.** Claude through Amazon Bedrock in
   eu-central-1 keeps client text in the region and inside our AWS account, and a
   stronger embedding model can be chosen on the evaluation. The embedder, summariser
   and query expander are each behind a protocol, so each swap is one new class.
   ([decision 2](docs/decisions.md#2-document-matching),
   [decision 6](docs/decisions.md#6-document-summaries))
6. **At larger scale:** a stored `tsvector` column, since the word ranking recomputes
   each matching document's vector (15 to 39 s on 40,000 synthetic documents, about
   half matching; 0.3 to 2 s from a stored one), an HNSW index once exact vector scans
   get slow, and chunking so a passage in a long document isn't diluted by the rest.
   Until then the 5 s statement timeout bounds a slow search.
   ([decision 3](docs/decisions.md#3-search-results-shape-merging-and-limits),
   [decision 4](docs/decisions.md#4-relevance-cutoffs-and-long-documents))
7. **Managed infrastructure:** ECS, RDS and Secrets Manager, with CI building the
   image, in place of one server.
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

Integration tests run against a separate `app_test` database (created automatically,
or set `TEST_DATABASE_URL`), each inside a transaction that is rolled back.

Tests use a deterministic fake embedder, which checks the wiring but proves nothing
about relevance. The brief's `address proof` example passes through the concept list,
which needs no model. The real model has its own tests under `-m slow`: related queries
clear the similarity cutoff, while `pizza` and the closest wrong match measured stay
below it.

The full check that CI runs, with pyright in strict mode:

```bash
uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pytest
uv run pytest -m slow
uv run python scripts/lint_migrations.py   # Squawk, on each migration's SQL
```

To run the fast checks (everything except integration tests) before every commit:
`git config core.hooksPath .githooks`.

Each search logs one line (`docker compose logs api`): result counts and where the time
went, but never the query text. This is `address proof` on the sample data:

```
search query_words=2 scoped=false clients=0 documents=4 total_ms=44.4 clients_ms=17.4 words_ms=8.9 embedding_ms=0.5 meaning_ms=2.5 load_ms=12.8
```

Built with [Claude Code](https://claude.com/claude-code). [CLAUDE.md](CLAUDE.md) and
the [project-conventions skill](.claude/skills/project-conventions/SKILL.md) are the
instructions it worked under. They have it stop and ask before any design decision,
and record each one in [docs/decisions.md](docs/decisions.md) with the code that
depends on it. FastAPI's own skill, shipped in the package, is linked from `.venv`
at `.claude/skills/fastapi` (after `uv sync`).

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
                             (cfn-guard), Caddyfile, deploy script, and how to deploy
docs/decisions.md            design decisions and tradeoffs
.claude/skills/              the conventions Claude Code worked under
```

## Deployment

Live at **<https://52.59.130.187>** ([Swagger](https://52.59.130.187/docs)): one
Lightsail server in Frankfurt running the stack above, behind HTTPS with a publicly
trusted certificate for its IP address. Reviewers get their own API key privately: it
is never in this repository. Send it on every request except `/health` and the docs, or
use **Authorize** in Swagger:

```bash
curl -H "Authorization: Bearer $API_KEY" "https://52.59.130.187/search?q=NevisWealth"
```

Both features that call Anthropic are on there,
[query expansion](#8-other-wording-optional-claude-expansion) and
[summaries](#9-a-documents-key-facts-needs-an-api-key), on a key with a spend limit.
Everything else runs on the server alone.

It is the same compose stack you run locally, for $12 a month, rather than a managed AWS
setup. The cost: one server to keep updated, with no failover.
([decision 7](docs/decisions.md#7-deployment-and-credentials)) To deploy your own, see
[deploy/README.md](deploy/README.md).
