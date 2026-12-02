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

**Open.** The shape of a search result item beyond the spec's `object`, whether
client and document results share one list and how it is ordered, and how results
are bounded (fixed cap or `limit` parameter).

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
