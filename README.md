# Client Document Search API

A search API over wealth-advisor clients and their documents (FastAPI, Postgres,
pgvector). Clients are found by fragments of their name, email or description;
documents by their words, by the KYC concept they satisfy and by meaning, with a local
embedding model, so no API key is needed. With an Anthropic API key, it also lists the
facts a document states, for filling in forms.

## In short

- **Try it:** live at <https://52.59.130.187/docs> with an API key sent to you
  privately, or [run it locally](#run-it-locally) with Docker and no keys.
  `NevisWealth` finds `john.doe@neviswealth.com`, and `address proof` finds a utility
  bill.
- **The idea:** advisors search by what a document *proves* (`address proof`), but
  documents say what they *are* (`utility bill`). A short, reviewed list of KYC
  concepts links the two, inside a hybrid of full-text search and local embeddings
  ([How search works](#how-search-works)).
- **How well it works:** on 29 labelled queries, recall is 0.40 with full-text search
  alone, 0.69 as shipped and 0.85 with the optional Claude query expansion. CI fails if
  the shipped scores drop ([Search quality](#search-quality)).
- **What it doesn't do yet:** every API key sees every client. Tenant isolation and an
  audit log come first in [What I'd do next](#what-id-do-next).
- **Why it is built this way:** [docs/decisions.md](docs/decisions.md) records each
  decision, the alternatives and what the choice gives up. Its summary table fits on
  one screen.

## How search works

The brief's own example is the hard part. For `address proof`, four local embedding
models rank the utility bill 5th to 7th of the 10 sample documents: the link is domain
knowledge, not similar wording. So document search is hybrid:

- **Lexical, on the document's own words:** Postgres full-text search (`trust deed`).
- **The concept list:** three reviewed KYC concepts (proof of address, proof of
  identity, source of wealth). A query that names one is expanded to the document
  types that satisfy it, the same way every time and offline, which is what
  compliance needs.
- **Semantic, on meaning:** a local embedding model, for wording neither of the others
  knows (`home appraisal` finds a property valuation report).

When it is turned on, Claude adds query expansion for wording the concept list doesn't
cover (`landlord`, `Erbschein`). It is on in the deployment, and off locally so no key
is needed.

```mermaid
flowchart LR
    Q["GET /search?q="] --> C["<b>Clients</b><br/>every query word in name, email or description,<br/>or a close typo of the name or email"]
    subgraph D["Documents: hybrid search"]
        L["<b>Lexical</b><br/>full-text search + concept list<br/>(opt-in: Claude query expansion)"]
        S["<b>Semantic</b><br/>embedding similarity ≥ 0.25"]
        F["reciprocal rank fusion"]
        L --> F
        S --> F
    end
    Q --> L
    Q --> S
    C -- "ranked by tier" --> R["clients, then documents<br/>(at most 10 of each)"]
    F --> R
```

- **Clients** match on substrings, ignoring case and accents, so a brand hidden in an
  email domain is found; trigram similarity catches typos. Exact matches rank above name
  and email matches, then description matches, then typos.
  ([decision 1](docs/decisions.md#1-clients-every-word-as-a-substring-or-a-close-typo))
- **Documents** get a lexical and a semantic ranking, fused by reciprocal rank fusion.
  Titles weigh more than content. The embeddings come from a model2vec static model and
  are stored in pgvector.
  ([decision 2](docs/decisions.md#2-documents-hybrid-search-and-a-reviewed-kyc-concept-list),
  [decision 9](docs/decisions.md#9-query-expansion-claude-opt-in-for-other-wording))
- **Results** are one list, clients first, and each item says why it matched
  (`matched_on`, `expanded_from`, `expanded_by`, `snippet`). An optional `client_id`
  narrows a search to one client.
  ([decision 3](docs/decisions.md#3-results-clients-then-documents-10-of-each),
  [decision 10](docs/decisions.md#10-one-clients-records-an-optional-client_id))
- **Cutoffs and ingestion:** a weak meaning-only match is dropped, whole documents are
  embedded with no chunking, and a document is searchable when its `201` returns. The
  model is built into the image and needs no network.
  ([decision 4](docs/decisions.md#4-cutoffs-similarity-025-whole-documents-embedded),
  [decision 5](docs/decisions.md#5-ingestion-embedded-before-the-201))

## Search quality

Two examples can't show whether search is good, so [evaluation/](evaluation/) scores
document search on 29 labelled queries over 32 fictional KYC documents, separate from
the sample data. I wrote the labels before running search on them. Queries are of
four kinds: the document's own **words** (`trust deed`), a KYC **concept** on the list
(`address proof`), **other** wording that is on neither (`inheritance` for a grant of
probate), and **unrelated** queries (`pizza`), where the right answer is `[]`.

| Variant (threshold 0.25) | Recall | words | concept | other | MRR | Precision | Unrelated → [] |
| --- | --- | --- | --- | --- | --- | --- | --- |
| words | 0.40 | 1.00 | 0.00 | 0.00 | 0.40 | 1.00 | 4/4 |
| words + concepts | 0.55 | 1.00 | 0.63 | 0.00 | 0.64 | 0.94 | 4/4 |
| meaning | 0.57 | 1.00 | 0.13 | 0.39 | 0.64 | 0.54 | 4/4 |
| words + meaning | 0.57 | 1.00 | 0.13 | 0.39 | 0.64 | 0.54 | 4/4 |
| **all three (shipped)** | **0.69** | 1.00 | 0.63 | 0.39 | **0.80** | **0.64** | 4/4 |
| all three + Claude expansion (opt-in) | 0.85 | 1.00 | 0.63 | 0.83 | 0.96 | 0.65 | 4/4 |

Recall is the share of relevant documents returned, MRR (mean reciprocal rank)
rewards a relevant one near the top, and precision is the share of returned documents
that are relevant.

- **The concept list and meaning each add what the other misses.** Concept queries
  such as `address proof` are found through the concept list; meaning alone finds few
  of them. Without Claude, only meaning finds anything for other wording, such as the
  marriage certificate for `wedding`.
- **Full-text search adds nothing over meaning on this set:** `words + meaning` scores
  the same as `meaning`. It stays because it carries the concept list's phrases, and
  because the set doesn't ask for what meaning often misses: a phrase buried in a
  longer document, or an exact amount.
- **Six documents are still missed on the concept queries,** each phrased another way.
  For `address proof`: a utility statement that never says "utility bill", a lease
  headed "rental contract" and a German registration certificate. For
  `source of wealth`: a company sale, a villa sale and a probate grant. I left the list
  as it is: adding those phrases would fit it to this test set.
- **Claude expansion finds most of the other wording,** and precision holds. It is off
  by default ([why](#other-wording-query-expansion)).
- **Most of the noise comes from meaning.** The embedding model returns documents on
  related topics, such as tax returns for `council tax`.
- **The threshold stays at 0.25.** At 0.2, recall rises to 0.87 but half the results
  are wrong. At 0.15, an unrelated query starts returning documents.

CI fails if the shipped scores drop below these. 29 queries by one author can catch a
regression or compare variants, but tuning needs real advisor queries. Every other
figure quoted in the decisions is listed under
[Evidence](docs/decisions.md#evidence), with how to re-run it or where it was first
stated.
([decision 8](docs/decisions.md#8-search-quality-a-labelled-set-checked-in-ci))

## Assumptions and tradeoffs

<details>
<summary>No keys needed, one advisor's book, thousands of documents, English text: the
choices and what they cost</summary>

Where the brief leaves a question open, this is what I assumed, and these are the main
choices with what they cost. Each links to the decision that would change with it.

- **It runs with no API keys.** Search uses a local embedding model: about 1 ms per
  query, and client documents never leave the deployment. The cost: it is weaker at
  paraphrase than hosted embeddings. The two features that call Anthropic,
  [query expansion](#other-wording-query-expansion) and
  [summaries](#a-documents-key-facts-summaries), are each turned on separately.
  ([decision 2](docs/decisions.md#2-documents-hybrid-search-and-a-reviewed-kyc-concept-list))
- **A reviewed concept list for KYC terms, a model for other wording**
  ([How search works](#how-search-works)). The cost: without a key only those three
  concepts expand, and a new one is a code change.
  ([decision 2](docs/decisions.md#2-documents-hybrid-search-and-a-reviewed-kyc-concept-list),
  [decision 9](docs/decisions.md#9-query-expansion-claude-opt-in-for-other-wording))
- **One advisor's book, with no user accounts.** Every search sees every client.
- **Thousands of documents, not millions.** An exact vector scan is fast enough at
  this size, so there is no vector index yet. A statement still running after 5 s is
  cancelled and the search returns `503`, so a slow one can't hold a database connection.
  ([decision 11](docs/decisions.md#11-slow-searches-a-5-s-statement-timeout))
- **English plain text, sent as JSON.** Full-text search stems English words and
  ignores accents. There is no file upload or OCR, and content is capped at 100,000
  characters. The embeddings don't bridge languages, so a query in another language
  finds only documents that contain its words, unless query expansion is on.
  ([decision 2](docs/decisions.md#2-documents-hybrid-search-and-a-reviewed-kyc-concept-list),
  [decision 4](docs/decisions.md#4-cutoffs-similarity-025-whole-documents-embedded))
- **Clients before documents,** rather than one blended ranking: their scores come from
  different methods and aren't comparable. A weak client match can rank above a strong
  document match. ([decision 3](docs/decisions.md#3-results-clients-then-documents-10-of-each))
- **Key facts on request, not at upload.** Uploads never wait on, or fail because of, an
  external service. The cost: the first summary request waits a few seconds. Without a
  key there is no fallback: an extracted summary of a one-sentence document would only
  repeat it. ([decision 6](docs/decisions.md#6-summaries-key-facts-from-claude-on-first-request))
- **The spec is the contract.** Its paths and field names are kept as written.
  Responses only add fields, such as `created_at` on clients and the search result
  details.
  ([decision 3](docs/decisions.md#3-results-clients-then-documents-10-of-each))

</details>

## What I'd do next

In order, each with what makes it necessary. Each decision's **Revisit when** and
**Later** have the detail.

1. **Tenant isolation and an audit log,** before any real client data: today every API
   key sees every client.
   ([decision 7](docs/decisions.md#7-deployment-one-lightsail-server-a-key-per-reviewer))
2. **A relevance feedback loop, with tracing,** to tune the cutoff and the concept list
   on real advisor queries. None are logged today.
   ([decision 8](docs/decisions.md#8-search-quality-a-labelled-set-checked-in-ci))
3. **A reranker on the fused top 50,** to cut the wrong results meaning lets in, kept
   only if it beats the shipped row of the evaluation.
   ([decision 2](docs/decisions.md#2-documents-hybrid-search-and-a-reviewed-kyc-concept-list))
4. **A rate limit per API key,** before a key goes beyond the reviewers. Today only the
   Anthropic spend limit caps summaries and expansion.
   ([decision 7](docs/decisions.md#7-deployment-one-lightsail-server-a-key-per-reviewer))
5. **Models chosen for where the data may go:** Claude through Amazon Bedrock in
   eu-central-1 before real client data, and a stronger embedding model once one beats
   the shipped row.
   ([decision 6](docs/decisions.md#6-summaries-key-facts-from-claude-on-first-request),
   [decision 2](docs/decisions.md#2-documents-hybrid-search-and-a-reviewed-kyc-concept-list))
6. **At larger scale,** when the search log shows it: a stored `tsvector` column
   (`words_ms` over 1 s), an HNSW index (`meaning_ms` over 100 ms) and chunking (most
   documents past about 2,000 characters).
   ([decision 11](docs/decisions.md#11-slow-searches-a-5-s-statement-timeout),
   [decision 4](docs/decisions.md#4-cutoffs-similarity-025-whole-documents-embedded))
7. **Managed infrastructure** (ECS, RDS, Secrets Manager, CI building the image), once
   a few seconds' downtime per deploy matters.
   ([decision 7](docs/decisions.md#7-deployment-one-lightsail-server-a-key-per-reviewer))

## How I worked

I built this with [Claude Code](https://claude.com/claude-code). [CLAUDE.md](CLAUDE.md)
and the [project-conventions skill](.claude/skills/project-conventions/SKILL.md) are the
instructions it worked under. They have it stop and ask before any design decision,
with the options and a recommendation, and record each one in
[docs/decisions.md](docs/decisions.md) in the same change as the code that depends on
it. Both files are in the repository so you can read them.

## Try it

### Live deployment

Live at **<https://52.59.130.187/docs>** (Swagger): one
Lightsail server in Frankfurt, behind HTTPS with a publicly trusted certificate for its
IP address. Reviewers get their own API key privately: it is never in this repository.
Send it on every request except `/health` and the docs, or use **Authorize** in Swagger:

```bash
curl -H "Authorization: Bearer $API_KEY" "https://52.59.130.187/search?q=NevisWealth"
```

Both features that call Anthropic are on there,
[query expansion](#other-wording-query-expansion) and
[summaries](#a-documents-key-facts-summaries), on a key with a spend limit.
Everything else runs on the server alone. It is the same compose stack you run
locally, on one server with no failover, for $12 a month.
([decision 7](docs/decisions.md#7-deployment-one-lightsail-server-a-key-per-reviewer))
To deploy your own, see [deploy/README.md](deploy/README.md).

### Run it locally

You need Docker with Compose. No `.env` file and no API keys are needed. This builds
and starts the stack, waits until it is healthy, then loads the sample data used below
(five fictional clients and ten KYC documents):

```bash
docker compose up --build --detach --wait \
  && docker compose exec api python -m client_document_search.seed
# Added 5 clients and 10 documents.
# API: http://localhost:8000 · Swagger: http://localhost:8000/docs
```

Both ports listen on this machine only. If 8000 or 5432 is already taken, set another
before the command, such as `API_PORT=8001 POSTGRES_PORT=5433 docker compose up ...`,
and use that API port in the examples.

Migrations run when the API container starts. `docker compose logs -f api` follows the
logs, and `docker compose down` stops the stack (add `-v` to delete its data too).

Running the seed again adds only what is missing. Each sample document is annotated with the
search it demonstrates in [seed.py](src/client_document_search/seed.py). To change a
setting such as a relevance threshold, copy `.env.example` to `.env` and edit it.

## Example queries

Every response below was copied from a run against the compose stack, after seeding.
The sample clients and documents have fixed ids; the ids of what you create, and the
timestamps, will differ on your machine. Some searches pipe through
[jq](https://jqlang.org/) to keep them short. Each example has the command, the
response, and what it shows.

### Searching

The searches the brief asks for, and what happens at their edges.

#### `NevisWealth` finds a client by email domain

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

A client matches on any part of its name, email or description. `nevis wealth` and
`NEVISWEALTH` return the same result.

#### `address proof` finds documents that prove an address

```bash
curl -s 'localhost:8000/search?q=address%20proof' \
  | jq '[.[] | {title: .document.title, client: .client.last_name, matched_on, expanded_from}]'
```

```json
[
  { "title": "Council tax bill 2026/27",          "client": "Shah",    "matched_on": ["title", "content"], "expanded_from": ["proof of address"] },
  { "title": "Tenancy agreement Lausanne",        "client": "Laurent", "matched_on": ["title", "content"], "expanded_from": ["proof of address"] },
  { "title": "Bank statement Q1 2026",            "client": "Müller",  "matched_on": ["title", "content"], "expanded_from": ["proof of address"] },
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
*Property valuation report* and is not on the concept list, but it finds that report with
`"matched_on": ["meaning"]`.

#### Search one client's documents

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

Find the client, then pass their `id` as `client_id`: only that client's documents are
searched. An unknown `client_id` returns `404 {"detail":"Client not found"}`, not `[]`.
([decision 10](docs/decisions.md#10-one-clients-records-an-optional-client_id))

#### `pizza` finds nothing

```bash
curl -s 'localhost:8000/search?q=pizza'
```

```json
[]
```

A query with no match is `200` with an empty list, not a `404`.

### Writing data

<details>
<summary>Create a client, add a document, and the errors (<code>201</code>, <code>409</code>, <code>404</code>, <code>422</code>)</summary>

#### Create a client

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

`201 Created`. Emails are stored lower-cased, so the same address in any case is a
duplicate.

#### Add a document

```bash
# Look up the id of the client created above.
CLIENT_ID=$(curl -s 'localhost:8000/search?q=emma.keller@example.ch' | jq -r '.[0].client.id')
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

`201 Created`, and the document is searchable as soon as it returns. Both `201`s carry
a `Location` header with the new resource's path, and a `GET` on it returns the same
body: `GET /clients/{client_id}` and
`GET /clients/{client_id}/documents/{document_id}`.

#### Errors

```bash
# 409: the email from the client above, in a different case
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

Errors use FastAPI's `{"detail": ...}` shape, except the `413` for a request body over
1 MiB, which is plain text.

</details>

### Optional features: need an Anthropic API key

Both call Anthropic, so each is turned on separately and costs something. Both are on
in the [deployment](#live-deployment).

#### Other wording: query expansion

Claude suggests what to search for when the concept list doesn't know a query, so
`landlord` finds the tenancy agreement.

<details>
<summary>Turn it on, an example, and what it costs</summary>

With `QUERY_EXPANSION=true` and `ANTHROPIC_API_KEY` in `.env`, Claude Haiku 5.5 turns a
query the concept list doesn't cover into a concept of its own and up to 8 phrases,
which are searched the same way. Without it, both of these return `[]`:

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

([decision 9](docs/decisions.md#9-query-expansion-claude-opt-in-for-other-wording))

</details>

#### A document's key facts: summaries

A document's type, issuer, dates, person, address and amounts, written by Claude on the
first request and then stored.

<details>
<summary>Turn it on, an example, and what it costs</summary>

`GET /clients/{client_id}/documents/{document_id}/summary` returns those facts and a
one-line description, from Claude Haiku 5.5. To turn it on, add `ANTHROPIC_API_KEY=...`
to `.env` and run `docker compose up -d`. Without a key it returns 503, and nothing
else changes:

```bash
# John Doe's electricity bill, from the sample data. For another document, use
# client.id and document.id from a search result.
curl -s localhost:8000/clients/65f8713f-5f09-4d79-9a41-a65c5719ea6a/documents/667c826d-a885-45b4-abfc-12e9e04b1ff8/summary
```

```json
{"detail":"Summaries are not configured: set ANTHROPIC_API_KEY"}
```

What it costs:

- **The document goes to Anthropic,** and is billed to that key, about $0.0003 per
  document, once.
- **The first request waits a few seconds.** Later ones read the stored copy.
- **Generated facts can be wrong,** so each response names the model that wrote them.
  Swagger shows the response shape with an example.

([decision 6](docs/decisions.md#6-summaries-key-facts-from-claude-on-first-request))

</details>

Every route lists its status codes, limits and result shapes in
[Swagger](http://localhost:8000/docs). Its "Try it out" offers the searches above, John
Doe's id for adding a document, and his record and electricity bill to read back or
summarise, ready to run against the sample data.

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

The evaluation needs the database. Its Claude row runs only when `ANTHROPIC_API_KEY` is
set, and sends the 23 queries the concept list doesn't know to Anthropic, for a
fraction of a cent.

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

FastAPI's own skill, shipped in the package, is linked from `.venv` at
`.claude/skills/fastapi` (after `uv sync`), for Claude Code (see
[How I worked](#how-i-worked)).

## Project structure

<details>
<summary>The tree, with a line on each module</summary>

```
src/client_document_search/
  main.py                    app factory; loads the embedding model once at startup,
                             and the Claude clients for summaries and query expansion
                             when they are turned on
  config.py                  settings, read from the environment
  db.py                      async engine, session factory and the statement timeout
  errors.py                  domain exceptions, mapped to HTTP status codes in the routers
  auth.py                    API keys: checked on every route but /health and the docs
  models.py                  SQLAlchemy models: Client, Document, DocumentSummary
  schemas.py                 API request and response models, with length limits
  embeddings.py              Embedder protocol and the model2vec implementation
  summaries.py               Summariser protocol and the Claude implementation
  query_expander.py          QueryExpander protocol, the Claude implementation and its cache
  timing.py                  times each search stage, for its log line
  seed.py                    sample data
  api/                       routers: clients, summaries, search, health; validation.py
                             holds the shared 422 example for Swagger, and
                             database_errors.py turns failures into 503 or 500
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

</details>
