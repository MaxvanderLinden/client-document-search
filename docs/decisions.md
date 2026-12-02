# Decisions

Design decisions and their tradeoffs, newest last. Each entry is at most 10 lines:

- **Context**: the problem and the constraints that matter.
- **Decision**: what was chosen, and the alternatives that weren't.
- **Consequences**: what this costs, and what would make us revisit it.

An entry marked **Open** has not been decided yet. Code that depends on it waits
until it is.

## 1. Client matching and ranking

**Open.** How clients are matched on first name, last name, email and
description, and how those matches are ranked. Example from the brief: `NevisWealth`
must find the client with email `john.doe@neviswealth.com`.

## 2. Document matching

**Open.** How documents are matched on similar terms: the approach, any model or
provider, and the storage and index it needs. Example from the brief: `address
proof` must find a document containing `utility bill`.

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
  documents are never crowded out. Full content is returned until snippets are
  decided. Revisit the ordering if evaluation shows topic queries dominate.

## 4. Relevance cutoffs and long documents

**Open.** When a weak match is left out, and how documents longer than the
matcher's input are handled.

## 5. Ingestion timing

**Open.** When a new document becomes searchable, and what `POST
/clients/{id}/documents` does if a dependency of the search is unavailable. Only
applies if decision 2 needs work beyond the insert.

## 6. Document summaries

**Open.** Whether to build them, when they are computed, and what happens without
external services.

## 7. Deployment and credentials

**Open.** The deployment target, how API credentials are issued, and how client
data is handled.
