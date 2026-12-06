from datetime import UTC, datetime
from uuid import uuid4

from client_document_search import schemas
from client_document_search.services.search import merge

NOW = datetime(2026, 12, 2, tzinfo=UTC)


def client_result(name: str) -> schemas.ClientResult:
    client = schemas.Client(
        id=uuid4(),
        first_name=name,
        last_name="Doe",
        email=f"{name.lower()}@example.com",
        description=None,
        social_links=[],
        created_at=NOW,
    )
    return schemas.ClientResult(client=client, matched_on=["first_name"])


def document_result(title: str) -> schemas.DocumentResult:
    owner = schemas.ClientSummary(id=uuid4(), first_name="John", last_name="Doe")
    document = schemas.Document(
        id=uuid4(), client_id=owner.id, title=title, content="…", created_at=NOW
    )
    return schemas.DocumentResult(
        document=document,
        client=owner,
        snippet="…",
        matched_on=["title"],
        expanded_from=[],
        expanded_by=None,
    )


def labels(results: list[schemas.SearchResult]) -> list[str]:
    return [
        r.client.first_name if isinstance(r, schemas.ClientResult) else r.document.title
        for r in results
    ]


def test_merge_puts_clients_before_documents_in_retriever_order() -> None:
    clients = [client_result("Ann"), client_result("Bob")]
    documents = [document_result("Utility bill"), document_result("Passport")]

    merged = merge(clients, documents)

    assert labels(merged) == ["Ann", "Bob", "Utility bill", "Passport"]


def test_merge_caps_each_type_separately() -> None:
    clients = [client_result(f"C{i}") for i in range(5)]
    documents = [document_result(f"D{i}") for i in range(5)]

    merged = merge(clients, documents, max_clients=2, max_documents=3)

    assert labels(merged) == ["C0", "C1", "D0", "D1", "D2"]


def test_merge_many_clients_do_not_crowd_out_documents() -> None:
    clients = [client_result(f"C{i}") for i in range(50)]
    documents = [document_result("Utility bill")]

    merged = merge(clients, documents)

    assert labels(merged)[-1] == "Utility bill"


def test_merge_with_no_results_returns_empty_list() -> None:
    assert merge([], []) == []
