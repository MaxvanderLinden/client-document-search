"""Load sample clients and documents, as used by the README examples.

    docker compose exec api python -m client_document_search.seed

Everything goes through the service layer, so the data is validated and embedded
exactly as the API would store it. Running it again adds only what is missing:
clients are matched by email, documents by client and title.

All people, companies and account details are fictional. Each document shows one
search behaviour, noted beside it.
"""

import asyncio
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from client_document_search import models, schemas
from client_document_search.config import Settings
from client_document_search.db import create_engine, create_sessionmaker
from client_document_search.embeddings import Embedder, Model2VecEmbedder
from client_document_search.services import clients

# Ids are fixed, so the README and Swagger examples can use real ones: John Doe's,
# and his electricity bill's for the summary example.


@dataclass(frozen=True)
class SampleDocument:
    id: UUID
    document: schemas.DocumentCreate


@dataclass(frozen=True)
class SampleClient:
    id: UUID
    client: schemas.ClientCreate
    documents: tuple[SampleDocument, ...]


def _client(
    first_name: str, last_name: str, email: str, description: str, *social_links: str
) -> schemas.ClientCreate:
    return schemas.ClientCreate(
        first_name=first_name,
        last_name=last_name,
        email=email,
        description=description,
        social_links=list(social_links),
    )


def _document(id_: UUID, title: str, content: str) -> SampleDocument:
    return SampleDocument(id_, schemas.DocumentCreate(title=title, content=content))


SAMPLE_CLIENTS = (
    SampleClient(
        schemas.EXAMPLE_CLIENT_ID,
        # The brief's example: "NevisWealth" finds this client by email domain.
        _client(
            "John",
            "Doe",
            "john.doe@neviswealth.com",
            "Long-standing private banking client; prefers quarterly reviews in person.",
            "https://www.linkedin.com/in/john-doe-example",
        ),
        (
            # The brief's example: "address proof" finds it, though it says neither word.
            _document(
                schemas.EXAMPLE_DOCUMENT_ID,
                "Limmat Energie invoice March 2026",
                "Utility bill for electricity supplied to Seestrasse 12, 8002 Zurich, for "
                "1 to 31 March 2026. Account holder: John Doe. Amount due: CHF 84.20, "
                "payable by 30 April 2026.",
            ),
            _document(
                UUID("91f6c7c2-65d0-4042-a77f-d1841606c53b"),
                "Passport copy",
                "Certified copy of the Swiss passport of John Doe, issued in 2021 and valid "
                "until 2031. Certified by the client adviser on 12 January 2026.",
            ),
        ),
    ),
    SampleClient(
        UUID("7d66c698-9bb6-4849-ba08-4022cecbc255"),
        # Accents: "muller" and "MÜLLER" find her.
        _client(
            "Anna",
            "Müller",
            "anna.mueller@example.ch",
            "Founder of a Zurich fintech; sold her stake in 2025 and now invests privately.",
        ),
        (
            # "source of wealth" finds it through the concept list ("sale of business").
            _document(
                UUID("872f3fd6-002a-4c9e-a159-9333525176c9"),
                "Sale of business: Müller Payments AG",
                "Summary of the share purchase agreement under which Anna Müller sold her "
                "62% stake in Müller Payments AG to a strategic buyer in June 2025. "
                "Proceeds to the client: CHF 18.4 million, paid in two tranches.",
            ),
            # Also a proof of address. It ranks above the utility bill for "address proof":
            # its title names the document type, and title words weigh more.
            _document(
                UUID("2c19064a-aa31-47cb-adb3-2a7f2399a467"),
                "Bank statement Q1 2026",
                "Quarterly bank statement for the account of Anna Müller, sent to "
                "Bahnhofstrasse 5, 8001 Zurich. Closing balance on 31 March 2026: "
                "CHF 2,145,300.",
            ),
        ),
    ),
    SampleClient(
        UUID("cc75ec91-900c-4dee-992c-d971631d1c0c"),
        _client(
            "Luca",
            "Bianchi",
            "luca.bianchi@example.it",
            "Architect in Lugano who inherited his family's property portfolio.",
        ),
        (
            # "source of wealth" finds it: "inherited" and "inheritance" share a stem.
            _document(
                UUID("63993ac4-1039-4cac-b998-2e27541623dd"),
                "Certificate of inheritance",
                "Certificate from a notary in Lugano confirming that Luca Bianchi inherited "
                "the estate of his late father, Marco Bianchi, including three apartments "
                "in Lugano and a securities account.",
            ),
            # "home appraisal" finds it by meaning alone: it shares no word with the query.
            _document(
                UUID("758a11be-d333-452f-9e75-e291eeddc78b"),
                "Property valuation report",
                "Independent valuation of the family house on Lake Lugano, prepared by a "
                "certified assessor. Market value estimated at CHF 3.2 million.",
            ),
        ),
    ),
    SampleClient(
        UUID("6542fdae-2b2b-4d72-b147-c48f50e1ce88"),
        _client(
            "Sophie",
            "Laurent",
            "sophie.laurent@example.fr",
            "Surgeon in Geneva, moving to Lausanne in September 2026.",
        ),
        (
            # "proof of identity" finds it through the concept list ("identity card").
            _document(
                UUID("de714787-c2e9-4ff0-94be-b2efe8fd1c21"),
                "Identity card",
                "Copy of the French national identity card of Sophie Laurent, valid until 2033.",
            ),
            _document(
                UUID("a1fb2ff2-03f7-446c-89c8-44f19aa70b25"),
                "Tenancy agreement Lausanne",
                "Tenancy agreement for an apartment at Avenue de Rumine 20, 1005 Lausanne, "
                "starting 1 September 2026. Monthly rent: CHF 3,400.",
            ),
        ),
    ),
    SampleClient(
        UUID("78547055-2ff5-4405-a4fd-5d836f547fa7"),
        _client(
            "Priya",
            "Shah",
            "priya.shah@example.co.uk",
            "Portfolio manager at a London hedge fund, relocating to Zurich.",
        ),
        (
            _document(
                UUID("ac46ad57-b4f3-49eb-b83e-fb4e6f92c6e9"),
                "Employment contract",
                "Employment contract with a London hedge fund as senior portfolio manager. "
                "Base salary GBP 350,000 a year plus a discretionary bonus.",
            ),
            _document(
                UUID("319062e4-bd13-4cc0-9932-67ecf9dfe6b2"),
                "Council tax bill 2026/27",
                "Council tax bill for Flat 3, 18 Elm Crescent, London NW1, for the year "
                "from April 2026. Annual amount: GBP 2,310.",
            ),
        ),
    ),
)


@dataclass(frozen=True)
class SeedResult:
    clients_created: int
    documents_created: int


async def seed(session: AsyncSession, embedder: Embedder) -> SeedResult:
    clients_created = documents_created = 0
    for sample in SAMPLE_CLIENTS:
        client_id = await session.scalar(
            select(models.Client.id).where(models.Client.email == sample.client.email)
        )
        if client_id is None:
            client_id = (
                await clients.create_client(session, sample.client, client_id=sample.id)
            ).id
            clients_created += 1
        existing_titles = set(
            await session.scalars(
                select(models.Document.title).where(models.Document.client_id == client_id)
            )
        )
        for sample_document in sample.documents:
            if sample_document.document.title not in existing_titles:
                await clients.add_document(
                    session,
                    client_id,
                    sample_document.document,
                    embedder,
                    document_id=sample_document.id,
                )
                documents_created += 1
    return SeedResult(clients_created, documents_created)


async def _seed_database(settings: Settings, embedder: Embedder) -> SeedResult:
    engine = create_engine(settings)
    try:
        async with create_sessionmaker(engine)() as session:
            return await seed(session, embedder)
    finally:
        await engine.dispose()


def main() -> None:
    settings = Settings()
    # Loaded before the event loop starts: reading the model from disk blocks.
    embedder = Model2VecEmbedder(settings.embedding_model)
    result = asyncio.run(_seed_database(settings, embedder))
    print(f"Added {result.clients_created} clients and {result.documents_created} documents.")


if __name__ == "__main__":
    main()
