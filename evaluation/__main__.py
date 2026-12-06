"""Print how well each variant of document search does on the labelled queries.

    docker compose up -d --wait db
    uv run python -m evaluation                   # each variant, at the configured threshold
    uv run python -m evaluation --sweep 0.2 0.25 0.3 --misses

With ANTHROPIC_API_KEY set, it also scores search with query expansion by the model
(QUERY_EXPANSION); each of the labelled queries the concept list doesn't know is sent
to Anthropic once per run, for a fraction of a cent in all.

Runs against its own database, `<dev database>_eval`, created and migrated if
missing. Everything it stores is rolled back, so each run starts empty.
"""

import argparse
import asyncio
from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from client_document_search.config import Settings
from client_document_search.db import create_engine
from client_document_search.embeddings import Embedder, Model2VecEmbedder
from client_document_search.query_expander import ClaudeQueryExpander
from evaluation.queries import KINDS, Kind
from evaluation.run import SHIPPED, VARIANTS, Score, Variant, evaluate, load_corpus

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


def main() -> None:
    settings = Settings()
    dev_url = make_url(settings.database_url)
    parser = argparse.ArgumentParser(prog="python -m evaluation", description=__doc__)
    parser.add_argument(
        "--database-url",
        default=dev_url.set(database=f"{dev_url.database}_eval").render_as_string(
            hide_password=False
        ),
    )
    parser.add_argument(
        "--sweep",
        type=float,
        nargs="+",
        default=[],
        metavar="THRESHOLD",
        help="also compare these similarity thresholds",
    )
    parser.add_argument(
        "--misses", action="store_true", help="list what the shipped search got wrong"
    )
    args = parser.parse_args()
    database_url: str = args.database_url

    _prepare_database(database_url)
    # Loaded before the event loop starts: reading the model from disk blocks.
    embedder = Model2VecEmbedder(settings.embedding_model)
    eval_settings = settings.model_copy(update={"database_url": database_url})
    asyncio.run(_run(eval_settings, embedder, args.sweep, show_misses=args.misses))


def _prepare_database(database_url: str) -> None:
    url = make_url(database_url)
    server_url = url.set(drivername="postgresql", database="postgres")
    with psycopg.connect(server_url.render_as_string(hide_password=False), autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (url.database,))
        if exists.fetchone() is None:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(str(url.database))))
    config = Config(str(ALEMBIC_INI))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "head")


async def _run(
    settings: Settings, embedder: Embedder, sweep: list[float], *, show_misses: bool
) -> None:
    engine = create_engine(settings)
    # Whatever QUERY_EXPANSION says: the evaluation compares search with and without it.
    with_expansion = settings.model_copy(update={"query_expansion": True})
    expander = ClaudeQueryExpander.from_settings(with_expansion)
    variants = [v for v in VARIANTS if expander or not v.expand_with_model]
    if expander is None:
        print("No ANTHROPIC_API_KEY: skipping the variant with query expansion by the model.\n")
    try:
        async with engine.connect() as conn:
            await conn.begin()
            # Services commit; inside this outer transaction those become savepoints.
            session = AsyncSession(
                bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False
            )
            try:
                keys = await load_corpus(session, embedder)

                async def score(variant: Variant, threshold: float) -> Score:
                    return await evaluate(session, embedder, keys, variant, threshold, expander)

                threshold = settings.document_similarity_threshold
                print(_variants_table([await score(v, threshold) for v in variants]))
                if sweep:
                    meaning = next(v for v in VARIANTS if v.name == "meaning")
                    rows = [(await score(meaning, t), await score(SHIPPED, t)) for t in sweep]
                    print(_thresholds_table(rows))
                if show_misses:
                    print(_misses(await score(SHIPPED, threshold)))
            finally:
                await session.close()
                await conn.rollback()
    finally:
        if expander is not None:
            await expander.close()
        await engine.dispose()


def _table(header: list[str], rows: list[list[str]]) -> str:
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(cells) + " |" for cells in lines) + "\n"


def _fraction(counts: tuple[int, int]) -> str:
    return f"{counts[0]}/{counts[1]}"


def _variants_table(scores: list[Score]) -> str:
    kinds: list[Kind] = [kind for kind in KINDS if kind != "unrelated"]
    header = [
        f"Variant (threshold {scores[0].threshold})",
        "Recall",
        *(f"Recall: {kind}" for kind in kinds),
        "MRR",
        "Precision",
        "Unrelated → []",
    ]
    rows = [
        [
            s.variant.name + (" (shipped)" if s.variant == SHIPPED else ""),
            f"{s.recall():.2f}",
            *(f"{s.recall(kind):.2f}" for kind in kinds),
            f"{s.mrr():.2f}",
            f"{s.precision():.2f}",
            _fraction(s.unrelated_empty()),
        ]
        for s in scores
    ]
    return _table(header, rows)


def _thresholds_table(rows: list[tuple[Score, Score]]) -> str:
    header = [
        "Threshold",
        "Meaning: recall",
        "Meaning: precision",
        "Shipped: recall",
        "Shipped: precision",
        "Shipped: unrelated → []",
    ]
    return _table(
        header,
        [
            [
                f"{shipped.threshold}",
                f"{meaning.recall():.2f}",
                f"{meaning.precision():.2f}",
                f"{shipped.recall():.2f}",
                f"{shipped.precision():.2f}",
                _fraction(shipped.unrelated_empty()),
            ]
            for meaning, shipped in rows
        ],
    )


def _misses(score: Score) -> str:
    lines = [f"What the shipped search got wrong (threshold {score.threshold}):"]
    for result in score.results:
        if result.missed or result.wrong:
            lines.append(f'- "{result.query.text}" ({result.query.kind})')
            if result.missed:
                lines.append(f"    missed: {', '.join(result.missed)}")
            if result.wrong:
                lines.append(f"    wrong:  {', '.join(result.wrong)}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
