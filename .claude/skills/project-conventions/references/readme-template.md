# README template

The README is read by a reviewer. Put conclusions first: the idea, how well it
works, and what it costs, then how to run it. Keep it to about two
screens of prose. Code blocks can be longer.

```markdown
# Client Document Search API

One paragraph: what it does and how clients and documents are searched, in one
sentence each (from docs/decisions.md).

## In short
Five bullets: where to try it (live URL, local run), the one idea that makes search
work, how well it works (the headline recall), the main thing it doesn't do yet, and a
link to docs/decisions.md.

## How search works
Open with the evidence for the idea in 3–4 sentences: the problem the brief's example
poses and why the design answers it. Then one small Mermaid diagram, and 3–6 bullets
summarising the recorded decisions, each linked to its entry in docs/decisions.md.

## Search quality
The evaluation's scores per variant, and what they show. This table is where
the figures live; apart from the headline in "In short", link to it rather than repeat
them.

## Assumptions and tradeoffs
In a collapsed <details>. Short bullets: what you assumed where the brief is open, and the main choices
with what they cost. Link each to docs/decisions.md.

## What I'd do next
One ordered list, one or two lines per item: what it fixes and when it becomes
necessary, taken from each decision's "Revisit when". The "Later" bullets in
docs/decisions.md hold the detail.

## How I worked
How the code was written: the AI tooling and the instructions it worked under,
linked, and how design decisions were kept with the author.

## Try it
### Live deployment
URL + how credentials are provided (never commit them), if deployed. How to
deploy your own goes in deploy/README.md, not here.

### Run it locally
One command chain a reviewer pastes once: start detached, wait for health,
then load the demo data the examples below use.

    docker compose up --build --detach --wait \
      && docker compose exec api python -m client_document_search.seed
    # API: http://localhost:8000  ·  Swagger: http://localhost:8000/docs

State up front any third-party key the stack needs, and how to follow the
logs and stop the stack.

## Example queries
Three groups, each item a heading naming the query or request, then the curl
command, the trimmed real JSON response, and a sentence on what it shows. Don't
number them: link to headings.
- Searching (open): "NevisWealth" → client matched via email domain; "address
  proof" → document containing "utility bill"; one client's documents; no match → []
- Writing data (one collapsed <details>, no repeated heading): create a client, add a
  document, the errors
- Optional features that need a key: each has a visible heading and one sentence, and
  a collapsed <details> that says what it sends where and what it costs, in a "What it
  costs" list, once

## Development
    uv sync
    uv run pytest -m "not integration"
    docker compose up -d db && uv run pytest
    uv run ruff check . && uv run pyright

## Project structure
In a collapsed <details>. Short tree with one-line descriptions (mirror the SKILL.md layout).
```

Rules:
- Every response shown must be copied from a real run.
- Avoid filler like "This project uses modern best practices". Show it, don't say it.
- Use relative links to `docs/decisions.md` and `/docs`.
- Say each fact once. Reasoning lives in docs/decisions.md and figures in the
  Search quality table; the README summarises and links.
