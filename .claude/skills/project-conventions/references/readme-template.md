# README template

The README is read by a reviewer. Order the sections by what they need first:
does it run, does it work, and why it was built this way. Keep it to about two
screens of prose. Code blocks can be longer.

```markdown
# Client Document Search API

One paragraph: what it does and how clients and documents are searched, in one
sentence each (from docs/decisions.md).

## In short
Four bullets: where to try it (live URL, local command), the one idea that makes
search work, what you'd do next, and a link to docs/decisions.md.

## Quick start
One command chain a reviewer pastes once: start detached, wait for health,
then load the demo data the examples below use.

    docker compose up --build --detach --wait \
      && docker compose exec api python -m client_document_search.seed
    # API: http://localhost:8000  ·  Swagger: http://localhost:8000/docs

State up front any third-party key the stack needs, and how to follow the
logs and stop the stack.

## Example queries
For each: the curl command, then the trimmed real JSON response.
1. Create a client
2. Add a document
3. Search "NevisWealth" → client matched via email domain
4. Search "address proof" → document containing "utility bill"
5. Search with no matches → []
6. Errors, then each optional feature: what it sends where and what it costs,
   said once here and linked from elsewhere

## How search works
3–6 bullets summarising the recorded decisions, plus one small diagram if
helpful. Link each bullet to its entry in docs/decisions.md.

## Search quality
The evaluation's scores per variant, and what they show.

## Assumptions and tradeoffs
Short bullets: what you assumed where the brief is open, and the main choices
with what they cost. Link each to docs/decisions.md.

## What I'd do next
One ordered list: what each item fixes and when it becomes necessary. The
"Later" bullets in docs/decisions.md hold the detail.

## Development
    uv sync
    uv run pytest -m "not integration"
    docker compose up -d db && uv run pytest
    uv run ruff check . && uv run pyright

## Project structure
Short tree with one-line descriptions (mirror the SKILL.md layout).

## Deployment
URL + how credentials are provided (never commit them), if deployed. How to
deploy your own goes in deploy/README.md, not here.
```

Rules:
- Every response shown must be copied from a real run.
- Avoid filler like "This project uses modern best practices". Show it, don't say it.
- Use relative links to `docs/decisions.md` and `/docs`.
