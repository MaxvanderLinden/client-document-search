# Decisions

Design decisions and their tradeoffs, newest last. Each entry is a few short bullets:

- **Context**: the problem and the constraints that matter.
- **Decision**: what was chosen.
- **Not chosen**: the alternatives, and why not.
- **Consequences**: what this costs, and what would make us revisit it.
- **Later**, where it applies: what to add with more time or at scale. The README's
  [What I'd do next](../README.md#what-id-do-next) puts these in order.

## 1. Client matching and ranking

- **Context**: queries are fragments, such as part of an email (`NevisWealth` must
  find `john.doe@neviswealth.com`), names in any order, accents and typos.
- **Decision**: every query word is a substring of the name, email or description,
  or the whole query is a trigram match (`word_similarity` ≥ 0.5) for the full name
  or email. Text is lower-cased with accents removed. Words under 3 characters are
  left out of the substring match (see Consequences). Tiers: exact, name/email,
  description, typo-only. Results list the fields they `matched_on`.
- **Not chosen**: full-text search (an email is one word to it, so it fails the
  brief's example), trigrams alone (noisy), embeddings (no use for names or emails).
- **Consequences**: 0.5 was measured on 20 query pairs. It keeps `neviswelth` and
  `jon doe`, misses `nevis welth` (0.42), and word forms (`founders`) don't match.
  Short words are left out because one like `a` is inside nearly every client and a
  trigram index can't serve it (3.6 s on 200,000 clients). The typo match still sees
  them, so a two-letter surname such as `Li` is found with a first name (`wei li`).
- **Later**: full-text search on the description for word forms; embeddings on it
  for meaning (`wealthy founder` → `UHNW entrepreneur`), reusing decision 2's model.

## 2. Document matching

- **Context**: advisors search by what a document proves (`address proof`); documents
  name what they are (`utility bill`). For `address proof` on the 10 sample documents,
  four model2vec models (`potion-retrieval-32M`, `potion-base-8M`, `potion-base-32M`,
  `potion-multilingual-128M`) rank the utility bill 5th to 7th: the link is domain
  knowledge.
- **Decision**: two rankings fused by reciprocal rank fusion (k = 60, the RRF paper's
  usual constant, not tuned).
  - Words: Postgres full-text search (English stemming, accents ignored, title above
    content), plus three reviewed KYC concepts (proof of address, proof of identity,
    source of wealth) that widen `address proof` to `utility bill`,
    `bank statement`, ….
  - Meaning: local `potion-retrieval-32M` embeddings (model2vec, 512 dims) in pgvector.

  The reviewed concepts give a fixed answer, with no key, for KYC terms where
  compliance needs the same result every time. A model widens other wording
  (decision 9). Results carry a `snippet`, `matched_on` (`title`, `content`,
  `meaning`) and `expanded_from`. Documents and the concepts are English; a query in
  another language or script is searched as written.
- **Not chosen**: embeddings alone (miss the brief's example), hosted embeddings (a
  key, latency and client text leaving us on every call), transformer models through
  onnxruntime or torch (the slow tests and the evaluation run the real model on the
  host, and those packages have no Python 3.14 wheels for Intel Macs; revisit with
  `voyage-4-nano` or a hosted model, see Later), other model2vec models (measured on
  decision 8's set: `potion-base-32M` ranks as well, but separates unrelated queries
  less cleanly; `potion-base-8M` and `potion-multilingual-128M` rank worse; see
  Consequences), a separate vector database (a second store to keep consistent with
  Postgres; pgvector keeps a document and its vector in one transaction, and an exact
  scan is fast enough at this size), a reranker on the fused results (a second model
  or a call per query, before the evaluation showed where the errors were; see Later).
- **Consequences**: a new concept is a code change. The embeddings are weaker on
  paraphrase than hosted models, but take ~1 ms on CPU with no key. They don't bridge
  languages: `Erbschein` scores -0.01 against a certificate of inheritance, below
  `pizza` (0.15; threshold 0.25), so without decision 9 it finds only documents
  containing that word. `potion-multilingual-128M` doesn't fix that: it scores
  `Erbschein` 0.16, still below the cutoff.
  A new embedding model needs every document re-embedded; until then their old vectors
  are ignored.

  The model2vec models compared on decision 8's set, meaning alone. MRR is over the
  top 10 with no cutoff; recall and precision are at each model's own cutoff, just
  above the best score any unrelated query reaches, so all four return `[]`:

  | Model | MRR, no cutoff | Recall at that cutoff | Precision at that cutoff |
  | --- | --- | --- | --- |
  | `potion-retrieval-32M` (shipped) | 0.86 | 0.78 (cutoff 0.20) | 0.40 |
  | `potion-base-32M` | 0.86 | 0.75 (0.24) | 0.31 |
  | `potion-base-8M` | 0.82 | 0.66 (0.30) | 0.43 |
  | `potion-multilingual-128M` | 0.76 | 0.59 (0.30) | 0.50 |

  Search ships at 0.25, not 0.20: with words and concepts fused in, 0.20 raises recall
  from 0.69 to 0.87, but half the results are wrong (decision 8).
- **Later**: rerank the fused top 50 with a cross-encoder or Claude. Most wrong
  results come from meaning (decision 8, precision 0.64), and a reranker reads query
  and document together. Keep it only if the evaluation shows it helps. A stronger
  embedding model, chosen on the evaluation: Voyage (`voyage-4-lite`, or
  `voyage-finance-2`) recalls paraphrase better, but needs a key and a re-embed, and
  document text leaves us; `voyage-4-nano` has open weights to stay local. The
  `Embedder` protocol makes either one new class, and each vector stores its model's
  name, so vectors from two models are never compared. An HNSW index once exact
  vector scans are slow.

## 3. Search results: shape, merging and limits

- **Context**: the spec makes `/search` one JSON array of clients and documents.
  Their relevance scores come from different matching methods on different scales.
- **Decision**: each item has `type` (`client` | `document`) and nests the spec's
  `Client` or `Document` unchanged. Document items also name their client. Clients
  come first, then documents, each best-first and capped at 10 per type. Search is
  two retrievers plus a pure merge function.
  An optional `client_id` narrows both retrievers to one client: that client, if
  the query matches them, and only their documents. An unknown `client_id` is a 404.
  The database cancels any statement running past `STATEMENT_TIMEOUT_SECONDS` (5),
  and the search returns 503 with the slow stage logged.
- **Not chosen**: flat items (search fields would collide with spec fields), rank
  fusion across types (with two lists it mostly alternates, ignoring match
  quality), score normalisation (arbitrary until matching is decided), a `limit`
  parameter or pagination (can be added later without breaking callers),
  matching documents by their owner's name (`Müller` alone would then return every
  Müller document; for `Müller bank statement`, a caller finds the client, then
  searches `bank statement` with `client_id`), `[]` for an unknown `client_id` (it
  reads as "this client has no such document", and hides a wrong id).
- **Consequences**: a weak client match ranks above a strong document match, and
  documents are never crowded out. Revisit the ordering if evaluation shows topic
  queries dominate. Document items add a `snippet` but keep the full content (up to
  ~1 MB per response). The timeout stops one slow query holding a pooled connection
  for minutes, but bounds the damage, not the cost: the word ranking recomputes the
  text vector of every matching document. On 40,000 synthetic documents, about half
  matching, that took 15 to 39 s.
- **Later**: a stored `tsvector` column, so the word ranking reads each document's
  vector instead of recomputing it: 0.3 to 2 s on the same 40,000 documents. Not
  built yet, because its migration rewrites the documents table for a size the README
  doesn't claim. Even then, the cost grows with the number of matches. A `fields`
  parameter to leave out `content`.

## 4. Relevance cutoffs and long documents

- **Context**: weak matches are noise, and documents run to 100,000 characters, past
  the 512 tokens most embedding models read.
- **Decision**: a document matches by words when it has every query word (or a concept
  phrase), by meaning at cosine similarity ≥ 0.25. It was set on the 9-document KYC set
  and the sample data, where relevant documents scored ≥ 0.25 and unrelated ones ≤ 0.21
  (at 0.2, `address proof` matched an identity card). Whole documents are embedded
  untruncated: a static model averages token vectors (1.9 ms for 100,000 characters).
  Each ranking keeps 50 candidates before fusion.
- **Not chosen**: chunking (no evidence yet that it ranks better here), top-k with no
  cutoff (it always returns something, even for `pizza`).
- **Consequences**: on decision 8's larger set, 0.25 doesn't separate the two: nearly
  half of what meaning alone returns is unrelated (precision 0.54). It stays because
  lower thresholds add more noise than they find. One passage in a long document is
  found by its words, but its meaning is diluted by the rest.
- **Later**: chunking, once long documents are common, so a passage is found by its
  own meaning. The threshold tuned on real advisor queries (decision 8).

## 5. Ingestion timing

- **Context**: matching by meaning needs each document's embedding.
- **Decision**: `POST /clients/{id}/documents` embeds before the insert, in a worker
  thread, so the document is fully searchable when the 201 returns. The model loads once
  at startup and is baked into the Docker image.
- **Not chosen**: a background queue (a worker, retries and a pending state, to save
  ~2 ms per document).
- **Consequences**: no external service can fail a write. A hosted model (decision 2,
  Later) would change this: embed in the background and let full-text search cover
  the gap.

## 6. Document summaries

- **Context**: an advisor or agent filling in a custodian form needs a document's facts
  (type, issuer, dates, person, address, amounts), not its prose. The sample documents
  are one or two sentences, so a prose summary would only repeat them.
- **Decision**: `GET /clients/{id}/documents/{id}/summary` returns those facts and a
  one-line description, labelled with the model that generated them. Claude Haiku 5.5
  writes them on the first request, validated by Pydantic, and they are stored. The
  document is sent as data, never as instructions. Dates are ISO 8601 at the precision
  the document gives (`2031`, `2026-03` or `2026-03-31`), so "valid until 2031" never
  gains a made-up day. Without `ANTHROPIC_API_KEY`, or when the call fails or takes
  longer than 30 s in all, retries included, it returns 503 and stores nothing.
- **Not chosen**: summarising at upload (decision 5 keeps external calls out of writes),
  a small local model through Ollama (no key, but GBs more to download and weak on dates
  and amounts), an extractive fallback (on one-sentence documents it returns the document).
- **Consequences**: with a key set, each summarised document's text goes to Anthropic, an
  opt-in exception to decision 2. The first request waits seconds; later ones read the
  stored copy, at about $0.0003 per document, once. A new model needs them regenerated.
  A date is a string at one of three precisions, not a `date`: callers check its length.
- **Later**: Claude through Amazon Bedrock in eu-central-1, so client text stays in the
  region and inside our AWS account. The `Summariser` protocol makes that one new
  class; query expansion (decision 9) would move with it.

## 7. Deployment and credentials

- **Context**: the brief calls a deployment with credentials "a plus". Reviewers need a
  URL that is up whenever they look, answers the first request quickly, and asks for a
  credential. Postgres needs pgvector. Search queries can hold client names.
- **Decision**: one Amazon Lightsail server (2 GB, Frankfurt), defined in CloudFormation
  (`deploy/lightsail.yaml`), runs the same compose stack with `compose.prod.yml`
  on top. Caddy serves HTTPS on the server's static IP, with a Let's Encrypt certificate
  for the IP address itself, so no domain is needed. Caddy is the only way in: Postgres
  and the API publish no ports, and the Lightsail firewall opens 80 and 443 to everyone
  and SSH to one address.
  Each reviewer gets their own key, sent as `Authorization: Bearer`. The server keeps
  only its SHA-256, in `.env`, and needs it on every route except `/health` and the docs.
  The production override won't start without keys. Only the fictional sample data is
  loaded. Summaries and query expansion (decisions 6 and 9) are on, with an Anthropic
  key from a workspace with a spend limit. Queries aren't logged: uvicorn's access log
  is off, and Caddy's leaves out `q`. Each search logs one line with its result counts
  and the time spent in each stage; of the query, only its word count.
- **Not chosen**: ECS Express Mode with RDS and Secrets Manager (the AWS-native shape,
  but a registry, a VPC, security groups and IAM to set up, several times the cost,
  and a production stack that differs from compose), Lightsail's container service and
  managed Postgres (its docs don't list pgvector), Secrets Manager read from the server
  (Lightsail servers can't have IAM roles, so it would need a long-lived access key in
  a file on the server, which is no safer than `.env`), OAuth (there are no user
  accounts to sign in), Caddy's own certificate for the IP (self-signed, so every
  client would have to skip verification).
- **Consequences**: $12 a month (the attached static IP is free). One server: no
  failover, and a deploy restarts the API for a few seconds. The OS and Docker are ours
  to update; the server installs security updates automatically. Every key sees every
  client, nothing records who read which client's documents, and there is no rate
  limit per key: the Anthropic spend limit is the only cap on summaries and expansion.
  With no keys set, as locally, authentication is off, so the README examples need
  none. Rollbacks, revoking a key and the six-day IP certificates are in
  [deploy/README.md](../deploy/README.md).
- **Later**: tenant isolation: a firm id on every row, enforced by Postgres row-level
  security, then advisor accounts through OAuth with search scoped to each advisor's
  clients, and an audit log of who read which client's documents. A rate limit per
  key. ECS Express Mode, RDS for PostgreSQL (which supports pgvector) and Secrets
  Manager, with CI building and pushing the image.

## 8. Measuring search quality

- **Context**: the threshold and the concept list were set on a handful of queries, and
  two examples can't show whether search is good.
- **Decision**: 29 labelled queries over 32 fictional KYC documents (`evaluation/`),
  labelled before search ran on them. Each variant is scored on recall, MRR and
  precision. CI fails if the shipped search scores lower than it does now.
- **Consequences**: the threshold stays at 0.25: 0.2 raises recall from 0.69 to 0.87,
  but half its results are wrong. The concept list stays as it is: it misses documents
  phrased differently (a lease, a probate grant), and adding those phrases would fit
  it to this set. CI scores search without query expansion (decision 9), the default,
  so CI needs no key. 29 queries by one author catch regressions, but are too few to
  tune on.
- **Later**: a set built from real advisor queries, to tune the threshold and the
  concept list. Queries aren't logged today (decision 7), so this needs a source
  first: an opt-in query log kept for a short time, or advisors marking a result as
  right or wrong. Alongside it, traces per search stage and per model call (latency,
  cost, failures, cache hits) and the share of searches that return nothing, which
  points at the wording the concepts and the model miss.

## 9. Query expansion by a model

- **Context**: the concept list only knows the phrases it holds. On decision 8's set,
  only meaning finds documents for other wording (`inheritance` for a grant of
  probate), and recall there is 0.39. A query in another language (`Erbschein`) finds
  nothing by meaning at all (decision 2).
- **Decision**: opt-in (`QUERY_EXPANSION`, off by default, needs `ANTHROPIC_API_KEY`).
  For a query no listed concept matches, Claude Haiku 5.5 names a concept and up to 8
  English phrases, searched like a listed concept's. `expanded_by` says whether the
  list or the model expanded a result.
  - One attempt within 2 s; on any failure, search goes on without it.
  - Answers are cached in memory by the query's words, in any script. A query with no
    letters or digits isn't sent.
  - It isn't asked when a client matches the query by name or email (tiers 1 and 2 of
    decision 1): such a query names a person, and the call would only add a second and
    send that name to Anthropic. A description or typo match doesn't count, and
    `Müller bank statement` matches no client, so it is still expanded.
- **Not chosen**: the model on every query (listed concepts would then need a key and
  a network call too), expansion turned on by the summary key (adding a key for
  summaries would quietly start sending queries), caching answers in Postgres
  (survives restarts, but stores query fingerprints at rest), the model picking only
  from the listed concepts (it is asked only when none matched, so it couldn't help
  `inheritance` or `wedding`).
- **Consequences**: on decision 8's set, recall on other wording rises from 0.39 to
  0.83, overall recall from 0.69 to 0.85 and MRR from 0.80 to 0.96, at the same
  precision (0.65). Two runs agreed, and the prompt wasn't tuned on that set. A new
  query waits for the model (0.8 to 1.4 s measured) and its text goes to Anthropic,
  unless it names a client: an opt-in exception to decision 2, like summaries
  (decision 6). Answers vary between runs, and the cache empties on restart.
- **Later**: an optional `listed_concept` in the model's answer, chosen from the list's
  names, for a paraphrase the triggers miss (`where does she live`): search would then
  use the reviewed concept instead of the model's near-duplicate. Bedrock in
  eu-central-1, as for summaries (decision 6). A cache shared between API workers once
  there is more than one.
