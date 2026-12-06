from uuid import UUID


class ClientNotFoundError(Exception):
    def __init__(self, client_id: UUID) -> None:
        super().__init__(f"Client {client_id} not found")
        self.client_id = client_id


class DuplicateEmailError(Exception):
    def __init__(self, email: str) -> None:
        super().__init__(f"A client with email {email} already exists")
        self.email = email


class DocumentNotFoundError(Exception):
    """No document with this id belongs to this client."""

    def __init__(self, document_id: UUID) -> None:
        super().__init__(f"Document {document_id} not found")
        self.document_id = document_id


class SearchTimeoutError(Exception):
    """The database cancelled a search that ran past `statement_timeout_seconds`."""


class SummariesNotConfiguredError(Exception):
    def __init__(self) -> None:
        super().__init__("No summary model is configured: ANTHROPIC_API_KEY is not set")


class SummaryGenerationError(Exception):
    """The model gave no valid facts: an API error, a timeout, a refusal or invalid output."""
