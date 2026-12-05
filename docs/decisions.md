# Decisions

Design decisions and their tradeoffs, newest last. Each entry is a few short bullets:

- **Context**: the problem and the constraints that matter.
- **Decision**: what was chosen.
- **Not chosen**: the alternatives, and why not.
- **Consequences**: what this costs, and what would make us revisit it.
- **Later**, where it applies: what to add with more time or at scale.

An entry marked **Open** has not been decided yet. Code that depends on it waits
until it is.

## 1. Client matching and ranking

- **Context**: queries are fragments, such as part of an email (`NevisWealth` must
  find `john.doe@neviswealth.com`), names in any order, accents and typos.
- **Decision**: every query word is a substring of the name, email or description,
  or the whole query is a trigram match (`word_similarity` ≥ 0.5) for the full name
  or email. Text is lower-cased with accents removed. Tiers: exact, name/email,
  description, typo-only. Results list the fields they `matched_on`.
- **Not chosen**: full-text search (an email is one word to it, so it fails the
  brief's example), trigrams alone (noisy), embeddings (no use for names or emails).
- **Consequences**: 0.5 was measured on 20 query pairs. It keeps `neviswelth` and
  `jon doe`, misses `nevis welth` (0.42), and word forms (`founders`) don't match.
- **Later**: full-text search on the description for word forms; embeddings on it
  for meaning (`wealthy founder` → `UHNW entrepreneur`), reusing decision 2's model.

## 2. Document matching

- **Context**: advisors search by what a document proves (`address proof`); documents
  name what they are (`utility bill`). On 9 KYC documents, every embedding model tried
  ranked the utility bill 6th of 9 for `address proof`: the link is domain knowledge.
- **Decision**: two rankings fused by reciprocal rank fusion (k = 60). Words: Postgres
  full-text search (English stemming, accents ignored, title above content), plus a reviewed list of KYC
  concepts that widens `address proof` to `utility bill`, `bank statement`, …. Meaning:
  local `potion-retrieval-32M` embeddings (model2vec, 512 dims) in pgvector. Results
  carry a `snippet`, `matched_on` (`title`, `content`, `meaning`) and `expanded_from`.
- **Not chosen**: embeddings alone (miss the brief's example), an LLM or hosted
  embeddings (a key, latency and client text leaving us on every call), onnxruntime or
  torch models (no Python 3.14 wheels for Intel Macs).
- **Consequences**: only listed concepts expand; a new one is a code change. Weaker on
  paraphrase than hosted models, but ~1 ms on CPU with no key. A new model needs every
  document re-embedded; until then their old vectors are ignored.
- **Later**: (D) Claude Haiku 5.5 expands queries the list doesn't know, cached per
  query, the list as fallback: a model call per new query, and query text goes to
  Anthropic. (E) Voyage embeddings (`voyage-4-lite`, or `voyage-finance-2`): better
  paraphrase recall, but a key, a re-embed, and document text leaves us
  (`voyage-4-nano` has open weights to stay local). An HNSW index once exact scans are
  slow; chunking (decision 4); an evaluation set from real queries to tune both.

## 3. Search results: shape, merging and limits

- **Context**: the spec makes `/search` one JSON array of clients and documents.
  Their relevance scores come from different matching methods on different scales.
- **Decision**: each item has `type` (`client` | `document`) and nests the spec's
  `Client` or `Document` unchanged. Document items also name their client. Clients
  come first, then documents, each best-first and capped at 10 per type. Search is
  two retrievers plus a pure merge function.
- **Not chosen**: flat items (search fields would collide with spec fields), rank
  fusion across types (with two lists it mostly alternates, ignoring match
  quality), score normalisation (arbitrary until matching is decided), a `limit`
  parameter or pagination (can be added later without breaking callers).
- **Consequences**: a weak client match ranks above a strong document match, and
  documents are never crowded out. Document items add a `snippet` but keep the full
  content (up to ~1 MB per response); a `fields` parameter could drop it. Revisit the
  ordering if evaluation shows topic queries dominate.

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
  found by its words, but its meaning is diluted by the rest. Revisit with chunking
  when that matters.

## 5. Ingestion timing

- **Context**: matching by meaning needs each document's embedding.
- **Decision**: `POST /clients/{id}/documents` embeds before the insert, in a worker
  thread, so the document is fully searchable when the 201 returns. The model loads once
  at startup and is baked into the Docker image.
- **Not chosen**: a background queue (a worker, retries and a pending state, to save
  ~2 ms per document).
- **Consequences**: no external service can fail a write. A hosted model (decision 2,
  Later E) would change this: embed in the background and let full-text search cover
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
  gains a made-up day. Without `ANTHROPIC_API_KEY`, or when the call fails after a
  timeout and bounded retries, it returns 503 and stores nothing.
- **Not chosen**: summarising at upload (decision 5 keeps external calls out of writes),
  a small local model through Ollama (no key, but GBs more to download and weak on dates
  and amounts), an extractive fallback (on one-sentence documents it returns the document).
- **Consequences**: with a key set, each summarised document's text goes to Anthropic, an
  opt-in exception to decision 2. The first request waits seconds; later ones read the
  stored copy, at about $0.0003 per document, once. A new model needs them regenerated.
  A date is a string at one of three precisions, not a `date`: callers check its length.

## 7. Deployment and credentials

**Open.** The deployment target, how API credentials are issued, and how client
data is handled.

## 8. Measuring search quality

- **Context**: the threshold and the concept list were set on a handful of queries, and
  two examples can't show whether search is good.
- **Decision**: 28 labelled queries over 32 fictional KYC documents (`evaluation/`),
  labelled before search ran on them. Each variant is scored on recall, MRR and
  precision. CI fails if the shipped search scores lower than it does now.
- **Consequences**: the threshold stays at 0.25: 0.2 raises recall from 0.69 to 0.87,
  but half its results are wrong. The concept list stays as it is: it misses documents
  phrased differently (a lease, a probate grant), and adding those phrases would fit
  it to this set. 28 queries by one author catch regressions; tuning needs real ones.
